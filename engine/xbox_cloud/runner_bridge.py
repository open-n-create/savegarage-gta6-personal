"""Restricted GitHub Actions dispatch for the no-data Windows runner preflight."""
from __future__ import annotations

import os
import re

import httpx

from .common import ToolError

REPOSITORY = "open-n-create/savegarage-gta6-personal"
REF = "task/github-runner-preflight"
WORKFLOW = "xbox-runner-preflight.yml"
WORKFLOW_URL = f"https://github.com/{REPOSITORY}/actions/workflows/{WORKFLOW}"
DISPATCH_URL = f"https://api.github.com/repos/{REPOSITORY}/actions/workflows/{WORKFLOW}/dispatches"


def dispatch_preflight(token: str | None = None, *, client=None) -> dict[str, str]:
    """Dispatch only the isolated inspection job; no Xbox identity or save is accepted here."""
    token = token if token is not None else os.environ.get("GITHUB_ACTIONS_TOKEN", "")
    if not isinstance(token, str) or not token.strip():
        raise ToolError("GitHub runner dispatch is not configured")

    own_client = client is None
    if own_client:
        client = httpx.Client(timeout=20.0, trust_env=False, follow_redirects=False)
    headers = {
        "Authorization": f"Bearer {token.strip()}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "SaveGarage-runner-preflight",
    }
    try:
        response = client.post(DISPATCH_URL, headers=headers, json={"ref": REF})
    except httpx.HTTPError as exc:
        raise ToolError("GitHub runner dispatch request failed (" + type(exc).__name__ + ")") from None
    finally:
        if own_client:
            client.close()

    if response.status_code not in (200, 201, 202, 204):
        # Never return GitHub's response body: it is untrusted and may contain sensitive details.
        raise ToolError(f"GitHub runner dispatch was rejected (HTTP {response.status_code})")

    run_url = WORKFLOW_URL
    if response.status_code != 204:
        try:
            payload = response.json()
            run_id = payload.get("workflow_run_id")
            if isinstance(run_id, int) and not isinstance(run_id, bool) and run_id > 0:
                run_url = f"https://github.com/{REPOSITORY}/actions/runs/{run_id}"
            else:
                html_url = payload.get("html_url")
                if (isinstance(html_url, str)
                        and re.fullmatch(r"https://github\.com/open-n-create/savegarage-gta6-personal/actions/runs/[0-9]+", html_url)):
                    run_url = html_url
        except (ValueError, AttributeError, TypeError):
            pass
    return {"workflow": WORKFLOW, "runUrl": run_url, "status": "dispatched"}
