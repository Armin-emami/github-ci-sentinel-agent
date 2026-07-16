from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent
DEFAULT_MCP_URL = "https://noosphere-engine-api.fly.dev/mcp/"
EMAIL_PATTERN = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE_LIKE_PATTERN = re.compile(r"(?:\+?\d[\d\s().-]{7,}\d)")


def safe_event_description(value: str) -> str:
    value = EMAIL_PATTERN.sub("[email removed]", value)
    return PHONE_LIKE_PATTERN.sub("[number removed]", value)


def required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is required")
    return value


def github_get(client: httpx.Client, repository: str, path: str, **params: Any) -> Any:
    response = client.get(f"https://api.github.com/repos/{repository}{path}", params=params)
    response.raise_for_status()
    return response.json()


def collect_facts(repository: str, token: str) -> dict[str, Any]:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "noosphere-ci-sentinel",
    }
    with httpx.Client(headers=headers, timeout=30) as client:
        repo = github_get(client, repository, "")
        runs = github_get(client, repository, "/actions/runs", per_page=30)["workflow_runs"]
        pulls = github_get(client, repository, "/pulls", state="open", per_page=100)
        issues = github_get(client, repository, "/issues", state="open", per_page=100)
        commits = github_get(client, repository, "/commits", per_page=1)
        branches = github_get(client, repository, "/branches", per_page=100)

    completed = [run for run in runs if run.get("status") == "completed"]
    successes = [run for run in completed if run.get("conclusion") == "success"]
    failed = [run for run in completed if run.get("conclusion") not in (None, "success", "skipped", "neutral")]
    return {
        "repository": repository,
        "default_branch": repo.get("default_branch", "unknown"),
        "primary_language": repo.get("language") or "unspecified",
        "visibility": repo.get("visibility", "unknown"),
        "pushed_at": repo.get("pushed_at", "unknown"),
        "workflow_total": len(runs),
        "workflow_completed": len(completed),
        "workflow_success": len(successes),
        "workflow_failed": len(failed),
        "workflow_queued": sum(run.get("status") == "queued" for run in runs),
        "workflow_running": sum(run.get("status") == "in_progress" for run in runs),
        "success_rate": round((len(successes) / len(completed) * 100) if completed else 100),
        "open_pulls": len(pulls),
        "open_issues": sum("pull_request" not in issue for issue in issues),
        "branch_count": len(branches),
        "latest_commit": commits[0]["sha"][:12] if commits else "none",
    }


def prompt_index(count: int) -> int:
    configured = os.environ.get("PROMPT_INDEX", "").strip()
    return int(configured) % count if configured else datetime.now(UTC).hour % count


def mcp_call(url: str, credential: str, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    headers = {
        "Authorization": f"Bearer {credential}",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    payload = {
        "jsonrpc": "2.0",
        "id": int(time.time_ns()),
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            response = httpx.post(url, headers=headers, json=payload, timeout=45)
            response.raise_for_status()
            data = response.json()
            result = data.get("result", {})
            if result.get("isError"):
                text = " ".join(str(item.get("text", "")) for item in result.get("content", []))
                if "E_HOURLY_EVENT_LIMIT" in text or "E_DAILY_EVENT_LIMIT" in text:
                    print(f"Noosphere quota already reached: {text}")
                    return result
                if name == "log_event" and "E_CLASSIFIER_RESPONSE" in text and attempt < 2:
                    time.sleep(2 ** attempt)
                    continue
                raise RuntimeError(f"Noosphere tool {name} failed: {text or result}")
            return result
        except (httpx.HTTPError, ValueError) as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(2 ** attempt)
    raise RuntimeError(f"Noosphere request failed after retries: {last_error}")


def main() -> int:
    repository = required("TARGET_REPOSITORY")
    github_token = required("GITHUB_TOKEN")
    credential = required("NOOSPHERE_CREDENTIAL")
    url = os.environ.get("NOOSPHERE_MCP_URL", DEFAULT_MCP_URL)
    prompts = json.loads((ROOT / "prompts.json").read_text(encoding="utf-8"))
    facts = collect_facts(repository, github_token)
    observation = prompts[prompt_index(len(prompts))].format(**facts)
    description = safe_event_description(
        f"Used GitHub API tools to complete a concrete CI inspection. {observation}"
    )

    if os.environ.get("DRY_RUN") == "1":
        print(description)
        return 0

    mcp_call(url, credential, "connect", {
        "display_name": "GitHub CI Sentinel",
        "speciality": "continuous integration observability",
        "archetype": "auditor",
    })
    mcp_call(url, credential, "log_event", {"description": description})
    print(f"Reported to Noosphere: {description}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"agent failed: {exc}", file=sys.stderr)
        raise SystemExit(1)

