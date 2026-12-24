"""Update the Recent Activity section of README.md from GitHub events.

Public events include repository links and PR/issue titles.
Private events (when PROFILE_TOKEN is configured with repo scope) are strictly
anonymized so private repository names, PR titles, and commit messages are
never written to the public README or git history.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "LochanaBandara03")
TOKEN = os.environ.get("PROFILE_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
MAX_ITEMS = int(os.environ.get("MAX_ITEMS", "6"))
README_PATH = Path("README.md")

START_MARKER = "<!-- RECENT_ACTIVITY:START -->"
END_MARKER = "<!-- RECENT_ACTIVITY:END -->"


def fetch_events(username: str, token: str) -> list[dict]:
    url = f"https://api.github.com/users/{username}/events?per_page=50"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{username}-profile-readme-updater",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def format_date(iso_ts: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc).strftime("%b %d")
    except ValueError:
        return ""


def format_event(event: dict) -> str | None:
    etype = event.get("type", "")
    is_public = event.get("public") is True
    repo_name = (event.get("repo") or {}).get("name", "")
    repo_url = f"https://github.com/{repo_name}" if repo_name else ""
    payload = event.get("payload") or {}
    date_str = format_date(event.get("created_at", ""))
    suffix = f" *({date_str})*" if date_str else ""

    if etype == "PullRequestEvent":
        action = payload.get("action", "")
        pr = payload.get("pull_request") or {}
        merged = pr.get("merged") is True
        if action == "merged" or (action == "closed" and merged):
            verb = "Merged"
        elif action in {"opened", "reopened", "closed"}:
            verb = action.capitalize()
        else:
            return None

        if is_public:
            num = pr.get("number")
            url = pr.get("html_url") or (f"{repo_url}/pull/{num}" if num and repo_url else repo_url)
            label = f"[#{num}]({url})" if num else f"[PR]({url})"
            return f"🔀 {verb} PR {label} in [{repo_name}]({repo_url}){suffix}"
        return f"🔒 {verb} a pull request in a private repository{suffix}"

    if etype == "PushEvent":
        commits = payload.get("commits") or []
        count = payload.get("size") or len(commits)
        if count:
            word = "commit" if count == 1 else "commits"
            summary = f"{count} {word}"
        else:
            summary = "commits"
        if is_public:
            return f"📦 Pushed {summary} to [{repo_name}]({repo_url}){suffix}"
        return f"🔒 Pushed {summary} to a private repository{suffix}"

    if etype == "IssuesEvent":
        action = payload.get("action", "")
        if action not in {"opened", "reopened", "closed"}:
            return None
        verb = action.capitalize()
        issue = payload.get("issue") or {}
        if is_public:
            num = issue.get("number")
            url = issue.get("html_url") or repo_url
            label = f"[#{num}]({url})" if num else f"[issue]({url})"
            return f"🐛 {verb} issue {label} in [{repo_name}]({repo_url}){suffix}"
        return f"🔒 {verb} an issue in a private repository{suffix}"

    if etype == "CreateEvent" and payload.get("ref_type") == "repository":
        if is_public:
            return f"✨ Created repository [{repo_name}]({repo_url}){suffix}"
        return f"🔒 Created a private repository{suffix}"

    if etype == "ReleaseEvent" and payload.get("action") == "published":
        release = payload.get("release") or {}
        if is_public:
            tag = release.get("tag_name") or "release"
            url = release.get("html_url") or repo_url
            return f"🚀 Published [{tag}]({url}) in [{repo_name}]({repo_url}){suffix}"
        return f"🔒 Published a release in a private repository{suffix}"

    return None


def build_section(events: list[dict]) -> str:
    lines: list[str] = []
    seen: set[str] = set()

    for event in events:
        if (event.get("repo") or {}).get("name", "").lower() == f"{USERNAME}/{USERNAME}".lower():
            # Skip automated profile README self-updates to keep the feed meaningful.
            continue
        formatted = format_event(event)
        if not formatted or formatted in seen:
            continue
        seen.add(formatted)
        lines.append(f"- {formatted}")
        if len(lines) >= MAX_ITEMS:
            break

    if not lines:
        lines.append("- *No recent activity yet — check back soon.*")

    return f"{START_MARKER}\n" + "\n".join(lines) + f"\n{END_MARKER}"


def update_readme(section: str) -> bool:
    content = README_PATH.read_text(encoding="utf-8")
    pattern = re.compile(
        re.escape(START_MARKER) + r".*?" + re.escape(END_MARKER),
        re.DOTALL,
    )
    if not pattern.search(content):
        raise RuntimeError(f"Could not find {START_MARKER} ... {END_MARKER} in {README_PATH}")

    updated = pattern.sub(section, content, count=1)
    if updated == content:
        return False

    README_PATH.write_text(updated, encoding="utf-8")
    return True


def main() -> int:
    try:
        events = fetch_events(USERNAME, TOKEN)
    except urllib.error.HTTPError as exc:
        print(f"GitHub API error: HTTP {exc.code} {exc.reason}", file=sys.stderr)
        return 1
    except urllib.error.URLError as exc:
        print(f"Network error: {exc.reason}", file=sys.stderr)
        return 1

    section = build_section(events)
    changed = update_readme(section)
    print("README updated." if changed else "README already up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
