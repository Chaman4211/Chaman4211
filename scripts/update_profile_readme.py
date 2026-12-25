#!/usr/bin/env python3
"""Refresh the profile README with owned repositories and external merged PRs."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

USERNAME = "Chaman4211"
README_PATH = Path("README.md")
CONTRIBUTION_CACHE_PATH = Path("data/open_source_contributions.json")
REPOSITORY_START = "<!-- AUTO-REPOSITORIES:START -->"
REPOSITORY_END = "<!-- AUTO-REPOSITORIES:END -->"
CONTRIBUTION_START = "<!-- AUTO-OPEN-SOURCE:START -->"
CONTRIBUTION_END = "<!-- AUTO-OPEN-SOURCE:END -->"
API_ROOT = "https://api.github.com"


def api_get(url: str) -> dict | list:
    """Read public GitHub API data without credentials or secrets."""
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "Chaman4211-profile-readme-updater",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def format_date(value: str | None) -> str:
    if not value:
        return "—"
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.astimezone(timezone.utc).strftime("%d %b %Y")
    except ValueError:
        return "—"


def fetch_repositories() -> list[dict]:
    url = (
        f"{API_ROOT}/users/{USERNAME}/repos?"
        "type=public&sort=updated&direction=desc&per_page=100"
    )
    repositories = api_get(url)
    if not isinstance(repositories, list):
        raise RuntimeError("Unexpected response while fetching repositories.")
    return [
        repo for repo in repositories
        if not repo.get("fork") and not repo.get("archived")
        and repo.get("name") != USERNAME
    ]


def fetch_open_source_contributions() -> list[dict]:
    """Find external merged PRs and cache details to limit API requests."""
    if CONTRIBUTION_CACHE_PATH.exists():
        cached_items = json.loads(
            CONTRIBUTION_CACHE_PATH.read_text(encoding="utf-8")
        )
    else:
        cached_items = []
    cache = {item["url"]: item for item in cached_items}

    contributions = []
    for page in range(1, 11):
        query = urllib.parse.urlencode({
            "q": f"is:pr is:merged author:{USERNAME}",
            "sort": "created",
            "order": "desc",
            "per_page": 100,
            "page": page,
        })
        result = api_get(f"{API_ROOT}/search/issues?{query}")
        if not isinstance(result, dict):
            raise RuntimeError("Unexpected response while searching merged PRs.")

        items = result.get("items", [])
        for item in items:
            repository_api_url = item.get("repository_url", "")
            repository_path = repository_api_url.removeprefix(
                f"{API_ROOT}/repos/"
            )
            owner, _, repository = repository_path.partition("/")
            if owner.lower() == USERNAME.lower():
                continue

            pull_url = item.get("html_url", "")
            previous = cache.get(pull_url)
            merged_at = previous.get("merged_at") if previous else None
            if not merged_at:
                pull_api_url = (
                    f"{repository_api_url}/pulls/{item.get('number')}"
                )
                pull_details = api_get(pull_api_url)
                if not isinstance(pull_details, dict):
                    raise RuntimeError(
                        "Unexpected response while reading pull request."
                    )
                merged_at = pull_details.get("merged_at")

            contributions.append({
                "title": item.get("title") or "Merged contribution",
                "url": pull_url,
                "repository": repository,
                "repository_url": repository_api_url.replace(
                    f"{API_ROOT}/repos/", "https://github.com/"
                ),
                "merged_at": merged_at,
                "number": item.get("number"),
            })

        if len(items) < 100 or page * 100 >= result.get("total_count", 0):
            break

    contributions.sort(
        key=lambda item: item.get("merged_at") or "", reverse=True
    )
    CONTRIBUTION_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONTRIBUTION_CACHE_PATH.write_text(
        json.dumps(contributions, indent=2, ensure_ascii=False) + "\\n",
        encoding="utf-8",
    )
    return contributions


def build_repository_section(repositories: list[dict]) -> str:
    if not repositories:
        return "_No public project repositories were returned by the GitHub API._"

    rows = [
        "| Repository | Description | Language | ⭐ Stars | Last updated |",
        "|---|---|---:|---:|---|",
    ]
    for repo in repositories:
        description = " ".join(
            (repo.get("description") or "No description added yet.").split()
        ).replace("|", "\\|")
        if len(description) > 110:
            description = description[:107].rstrip() + "..."
        rows.append(
            f"| [**{repo['name']}**]({repo['html_url']}) | {description} | "
            f"{repo.get('language') or '—'} | "
            f"{repo.get('stargazers_count', 0)} | "
            f"{format_date(repo.get('pushed_at') or repo.get('updated_at'))} |"
        )

    generated_at = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    return "\n".join(rows) + (
        f"\n\n<sub>Automatically refreshed: {generated_at} · "
        f"Showing {len(repositories)} public, non-fork, non-archived repositories.</sub>"
    )


def build_contribution_section(contributions: list[dict]) -> str:
    if not contributions:
        return (
            "_No merged pull requests in external public repositories found yet. "
            "New merged contributions will appear here automatically._"
        )

    rows = [
        "| Repository | Contribution | Merged |",
        "|---|---|---|",
    ]
    for contribution in contributions:
        rows.append(
            f"| [{contribution['repository']}]({contribution['repository_url']}) "
            f"| [#{contribution['number']} — {contribution['title']}]"
            f"({contribution['url']}) "
            f"| {format_date(contribution['merged_at'])} |"
        )

    generated_at = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    return "\n".join(rows) + (
        f"\n\n<sub>Automatically refreshed: {generated_at} · "
        f"{len(contributions)} merged pull request(s) in public repositories "
        f"owned by others. Contributions to @{USERNAME}'s own repositories are excluded.</sub>"
    )


def replace_section(readme: str, start: str, end: str, content: str) -> str:
    if start not in readme or end not in readme:
        raise SystemExit(
            f"README markers {start} / {end} are missing; refusing to overwrite."
        )
    before, remainder = readme.split(start, 1)
    _, after = remainder.split(end, 1)
    return f"{before}{start}\n{content}\n{end}{after}"


def main() -> None:
    readme = README_PATH.read_text(encoding="utf-8")
    repositories = fetch_repositories()
    contributions = fetch_open_source_contributions()

    updated = replace_section(
        readme, REPOSITORY_START, REPOSITORY_END,
        build_repository_section(repositories),
    )
    updated = replace_section(
        updated, CONTRIBUTION_START, CONTRIBUTION_END,
        build_contribution_section(contributions),
    )

    if updated != readme:
        README_PATH.write_text(updated, encoding="utf-8")
        print("Updated repository portfolio and external open-source contributions.")
    else:
        print("Profile README is already up to date.")


if __name__ == "__main__":
    main()
