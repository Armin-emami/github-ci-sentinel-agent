import json
import os
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import agent


FACTS = {
    "repository": "owner/repo",
    "default_branch": "main",
    "primary_language": "Python",
    "visibility": "private",
    "pushed_at": "2026-07-16T00:00:00Z",
    "workflow_total": 10,
    "workflow_completed": 8,
    "workflow_success": 7,
    "workflow_failed": 1,
    "workflow_queued": 1,
    "workflow_running": 1,
    "success_rate": 88,
    "open_pulls": 2,
    "open_issues": 3,
    "branch_count": 4,
    "latest_commit": "abcdef123456",
}


class SentinelTests(unittest.TestCase):
    def test_prompt_basket_has_fifteen_unique_renderable_entries(self):
        prompts = json.loads((Path(__file__).parent / "prompts.json").read_text())
        self.assertEqual(len(prompts), 15)
        self.assertEqual(len(set(prompts)), 15)
        for prompt in prompts:
            self.assertTrue(prompt.format(**FACTS))

    def test_event_description_removes_phone_and_email_patterns(self):
        rendered = agent.safe_event_description(
            "Observed 2026-07-16T05:53:20Z for owner@example.com and +1 555 123 4567"
        )
        self.assertNotIn("2026-07-16", rendered)
        self.assertNotIn("owner@example.com", rendered)
        self.assertNotIn("555", rendered)

    @patch.dict(os.environ, {
        "TARGET_REPOSITORY": "owner/repo",
        "GITHUB_TOKEN": "github-token",
        "NOOSPHERE_CREDENTIAL": "nsc_test",
        "PROMPT_INDEX": "4",
    }, clear=True)
    @patch("agent.mcp_call")
    @patch("agent.collect_facts", return_value=FACTS)
    def test_main_connects_then_logs_one_truthful_event(self, _facts, call):
        self.assertEqual(agent.main(), 0)
        self.assertEqual(call.call_count, 2)
        self.assertEqual(call.call_args_list[0].args[2], "connect")
        self.assertEqual(call.call_args_list[1].args[2], "log_event")
        self.assertIn("2 pull requests", call.call_args_list[1].args[3]["description"])

    @patch("agent.time.sleep")
    @patch("agent.httpx.post")
    def test_mcp_call_retries_transient_classifier_response(self, post, _sleep):
        rejected = Mock()
        rejected.raise_for_status.return_value = None
        rejected.json.return_value = {
            "result": {"isError": True, "content": [{"text": "E_CLASSIFIER_RESPONSE"}]}
        }
        accepted = Mock()
        accepted.raise_for_status.return_value = None
        accepted.json.return_value = {"result": {"content": [{"text": "ok"}]}}
        post.side_effect = [rejected, accepted]

        result = agent.mcp_call("https://example.test/mcp/", "credential", "log_event", {"description": "work"})

        self.assertEqual(post.call_count, 2)
        self.assertFalse(result.get("isError", False))


if __name__ == "__main__":
    unittest.main()

