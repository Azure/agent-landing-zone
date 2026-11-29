#!/usr/bin/env python3
"""Track Agent Landing Zone issues from merged pull request to validated release.

An issue in Azure/agent-landing-zone is resolved by a pull request to
`develop` in any Agent Landing Zone repository when the pull request links it
in Development or its description says `Fixes`, `Closes` or `Resolves` with the
issue reference. Component pull requests must use the full reference, for
example `Fixes Azure/agent-landing-zone#123`.

When such a pull request merges, the issue gets the `ready-for-release` label
and a comment. When the Latest Agent Landing Zone release contains every pull
request recorded on the issue, the issue is closed and the label is removed.
A component pull request counts as released when the component commit pinned
in the Latest release `manifest.json` contains it.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

HUB = "Azure/agent-landing-zone"
REPOSITORIES = (
    HUB,
    "Azure/agent-app-ui",
    "Azure/agent-app-orchestrator",
    "Azure/agent-app-ingestion",
    "Azure/agent-app-mcp",
)
BASE_BRANCH = "develop"
LABEL = "ready-for-release"
DEFAULT_LOOKBACK_DAYS = 90

_CLOSING = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b:?\s+"
    r"(?:(?:https://github\.com/)?(?P<repo>[\w.-]+/[\w.-]+)(?:#|/issues/)|#)(?P<number>\d+)\b",
    re.IGNORECASE,
)
_MARKER = re.compile(
    r"<!-- agent-lz-release-tracking: (?P<repo>[\w.-]+/[\w.-]+)#(?P<pr>\d+) (?P<sha>[0-9a-f]{40}) -->"
)

_MERGED_PRS = """
query($q: String!, $cursor: String) {
  search(query: $q, type: ISSUE, first: 50, after: $cursor) {
    pageInfo { hasNextPage endCursor }
    nodes {
      ... on PullRequest {
        number
        body
        mergeCommit { oid }
        closingIssuesReferences(first: 25) {
          nodes { number repository { nameWithOwner } }
        }
      }
    }
  }
}
"""


def linked_issues(pr_repo: str, body: str | None, closing_refs: list[dict]) -> list[int]:
    """Return the hub issue numbers that a pull request resolves."""
    found = set()
    for match in _CLOSING.finditer(body or ""):
        if (match["repo"] or pr_repo).lower() == HUB.lower():
            found.add(int(match["number"]))
    for ref in closing_refs:
        if ref["repository"]["nameWithOwner"].lower() == HUB.lower():
            found.add(int(ref["number"]))
    return sorted(found)


def marker(repo: str, pr: int, sha: str) -> str:
    return f"<!-- agent-lz-release-tracking: {repo}#{pr} {sha} -->"


def tracked_prs(comments: list[dict]) -> dict[tuple[str, int], str]:
    """Return the pull requests recorded on an issue, keyed by (repo, number)."""
    tracked = {}
    for comment in comments:
        for match in _MARKER.finditer(comment.get("body") or ""):
            tracked[(match["repo"], int(match["pr"]))] = match["sha"]
    return tracked


def released_refs(manifest: dict, hub_tag: str) -> dict[str, str]:
    """Return the ref that the Latest release delivers for each repository."""
    refs = {HUB.lower(): hub_tag}
    for component in manifest.get("components", []):
        repo = component["repo"].removeprefix("https://github.com/").removesuffix(".git")
        refs[repo.lower()] = component.get("commit") or component["tag"]
    return refs


class GitHub:
    def __init__(self, token: str, api: str = "https://api.github.com"):
        self.token = token
        self.api = api

    def request(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            self.api + path,
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "agent-lz-release-tracking",
            },
        )
        with urllib.request.urlopen(req, timeout=60) as response:
            payload = response.read()
        return json.loads(payload) if payload else None

    def paginate(self, path: str) -> list:
        items, page = [], 1
        separator = "&" if "?" in path else "?"
        while True:
            batch = self.request("GET", f"{path}{separator}per_page=100&page={page}")
            items.extend(batch)
            if len(batch) < 100:
                return items
            page += 1

    def graphql(self, query: str, variables: dict) -> dict:
        result = self.request("POST", "/graphql", {"query": query, "variables": variables})
        if result.get("errors"):
            raise RuntimeError(f"GraphQL error: {result['errors']}")
        return result["data"]

    def merged_prs(self, repo: str, since: datetime) -> list[dict]:
        query = f"repo:{repo} is:pr is:merged base:{BASE_BRANCH} merged:>={since:%Y-%m-%d}"
        prs, cursor = [], None
        while True:
            search = self.graphql(_MERGED_PRS, {"q": query, "cursor": cursor})["search"]
            prs.extend(node for node in search["nodes"] if node and node.get("mergeCommit"))
            if not search["pageInfo"]["hasNextPage"]:
                return prs
            cursor = search["pageInfo"]["endCursor"]

    def contains(self, repo: str, sha: str, ref: str) -> bool:
        path = f"/repos/{repo}/compare/{sha}...{urllib.parse.quote(ref, safe='')}"
        try:
            status = self.request("GET", path)["status"]
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return False
            raise
        return status in ("ahead", "identical")


def record_merges(gh: GitHub, since: datetime, dry_run: bool) -> None:
    for repo in REPOSITORIES:
        for pr in gh.merged_prs(repo, since):
            refs = pr["closingIssuesReferences"]["nodes"]
            for number in linked_issues(repo, pr["body"], refs):
                issue = gh.request("GET", f"/repos/{HUB}/issues/{number}")
                if issue.get("pull_request") or issue["state"] != "open":
                    continue
                comments = gh.paginate(f"/repos/{HUB}/issues/{number}/comments")
                if (repo, pr["number"]) in tracked_prs(comments):
                    continue
                sha = pr["mergeCommit"]["oid"]
                print(f"{HUB}#{number}: merged in {repo}#{pr['number']}")
                if dry_run:
                    continue
                gh.request("POST", f"/repos/{HUB}/issues/{number}/labels", {"labels": [LABEL]})
                gh.request(
                    "POST",
                    f"/repos/{HUB}/issues/{number}/comments",
                    {"body": f"{marker(repo, pr['number'], sha)}\nMerged to `{BASE_BRANCH}` in "
                             f"{repo}#{pr['number']}. This issue closes when a validated Latest "
                             "release includes it."},
                )


def close_released(gh: GitHub, dry_run: bool) -> None:
    latest = gh.request("GET", f"/repos/{HUB}/releases/latest")
    tag = latest["tag_name"]
    content = gh.request("GET", f"/repos/{HUB}/contents/manifest.json?ref={urllib.parse.quote(tag, safe='')}")
    refs = released_refs(json.loads(base64.b64decode(content["content"])), tag)
    for issue in gh.paginate(f"/repos/{HUB}/issues?state=open&labels={LABEL}"):
        if issue.get("pull_request"):
            continue
        number = issue["number"]
        tracked = tracked_prs(gh.paginate(f"/repos/{HUB}/issues/{number}/comments"))
        if not tracked or not all(
            repo.lower() in refs and gh.contains(repo, sha, refs[repo.lower()])
            for (repo, _), sha in tracked.items()
        ):
            continue
        print(f"{HUB}#{number}: released in {tag}")
        if dry_run:
            continue
        gh.request(
            "POST",
            f"/repos/{HUB}/issues/{number}/comments",
            {"body": f"Released and validated in [{tag}]({latest['html_url']})."},
        )
        gh.request("DELETE", f"/repos/{HUB}/issues/{number}/labels/{LABEL}")
        gh.request("PATCH", f"/repos/{HUB}/issues/{number}", {"state": "closed", "state_reason": "completed"})


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lookback-days", type=int, default=DEFAULT_LOOKBACK_DAYS)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if args.lookback_days < 1:
        parser.error("--lookback-days must be at least 1")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        print("GH_TOKEN or GITHUB_TOKEN is required.", file=sys.stderr)
        return 2
    gh = GitHub(token)
    record_merges(gh, datetime.now(timezone.utc) - timedelta(days=args.lookback_days), args.dry_run)
    close_released(gh, args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
