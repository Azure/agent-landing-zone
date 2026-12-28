"""Publish a qualified merged release PR as a traceable pre-release."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import re
import subprocess
import tempfile

from release_evidence import (
    RELEASE, REPOSITORY, SHA, WORKFLOW, api, check_run, git, merged_release,
)


VERSION = re.compile(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\Z")
PRIVATE_NAME = re.compile(r"(?:rg-)?gptrag-\d{10}", re.IGNORECASE)
PR_SUBJECT = re.compile(r"(?:\(#(\d+)\)$|^Merge pull request #(\d+)\b)")
ISSUE_REF = re.compile(
    r"^\s*(?:[-*]\s*)?(?:refs?|fix(?:e[sd])?|clos(?:e[sd]|ing)|"
    r"resolv(?:e[sd]|ing))\s*:?\s+",
    re.IGNORECASE,
)
ISSUE_NUMBER = re.compile(r"(?:(Azure/[\w.-]+))?#(\d+)(?!\w)", re.IGNORECASE)
ISSUE_SEPARATOR = re.compile(r"\s*(?:,\s*(?:and\s+)?|\band\s+)", re.IGNORECASE)
COMPONENTS = {
    "agent-app-mcp", "agent-app-ui", "agent-app-orchestrator", "agent-app-ingestion",
}
ISSUE_REPOSITORIES = {
    REPOSITORY.lower(), "azure/ai-landing-zones",
    *(f"azure/{name}" for name in COMPONENTS),
}
PLANNING_PATHS = ("specs/", "docs/adr/")
# GitHub lists at most 3000 files for a pull request.
PR_FILE_LIMIT = 3000


def version(tag: str) -> tuple[int, int, int]:
    match = VERSION.fullmatch(tag)
    if not match:
        raise ValueError(f"Invalid release version: {tag}")
    return tuple(int(item) for item in match.groups())


def get_optional(path: str):
    result = subprocess.run(
        ["gh", "api", path], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    if result.returncode:
        if b"HTTP 404" in result.stderr:
            return None
        raise subprocess.CalledProcessError(
            result.returncode, result.args, result.stdout, result.stderr,
        )
    return json.loads(result.stdout)


def tag_commit(repo: str, tag: str) -> str | None:
    ref = get_optional(f"repos/{repo}/git/ref/tags/{tag}")
    if ref is None:
        return None
    obj = ref["object"]
    for _ in range(5):
        if obj["type"] == "commit" and SHA.fullmatch(obj["sha"]):
            return obj["sha"]
        if obj["type"] != "tag":
            break
        obj = api(f"repos/{repo}/git/tags/{obj['sha']}")["object"]
    raise ValueError(f"Cannot resolve {repo} tag {tag} to a commit")


def show(commit: str, name: str) -> str:
    return git("show", f"{commit}:{name}")


def release_input(commit: str, branch: str) -> tuple[str, dict, str]:
    match = RELEASE.fullmatch(branch)
    if not match:
        raise ValueError("Invalid release branch")
    tag = "v" + ".".join(match.groups())
    manifest = json.loads(show(commit, "manifest.json"))
    if manifest.get("tag") != tag or show(commit, "VERSION").strip() != tag:
        raise ValueError("Release branch, VERSION and manifest disagree")
    components = manifest["components"]
    if {item["name"] for item in components} != COMPONENTS or len(components) != len(COMPONENTS):
        raise ValueError("Unexpected component manifest")
    for item in components:
        if (
            item.get("repo") != f"https://github.com/Azure/{item['name']}.git"
            or not VERSION.fullmatch(item.get("tag", ""))
            or not SHA.fullmatch(item.get("commit", ""))
        ):
            raise ValueError(f"Invalid component pin: {item['name']}")
    changelog = show(commit, "CHANGELOG.md")
    if re.search(r"(?m)^## \[Unreleased\]", changelog):
        raise ValueError("Release changelog contains Unreleased")
    headings = re.findall(r"(?m)^## \[(v\d+\.\d+\.\d+)\] - \d{4}-\d{2}-\d{2}\s*$", changelog)
    if not headings or headings[0] != tag or headings.count(tag) != 1:
        raise ValueError("Release changelog must start with one matching version heading")
    return tag, manifest, changelog


def sections(changelog: str, new: str, previous: str) -> tuple[list[str], list[str], str]:
    entries = re.split(r"(?m)(?=^## \[v\d+\.\d+\.\d+\] - \d{4}-\d{2}-\d{2}\s*$)", changelog)
    changed: list[str] = []
    migration: list[str] = []
    current_table = ""
    previous_found = False
    for entry in entries:
        heading = re.match(r"## \[(v\d+\.\d+\.\d+)\] - \d{4}-\d{2}-\d{2}\s*\n", entry)
        if heading and heading[1] == previous:
            previous_found = True
        if not heading or not version(previous) < version(heading[1]) <= version(new):
            continue
        for part in re.split(r"(?m)(?=^### )", entry[heading.end():]):
            sub = re.match(r"### ([^\n]+)\n", part)
            if not sub:
                continue
            text = part[sub.end():].strip()
            if sub[1] in {"Added", "Changed", "Fixed", "Security", "Removed", "Deprecated"} and text:
                changed.append(text)
            elif heading[1] == new and sub[1] == "Migration" and text:
                migration.append(text)
            elif heading[1] == new and sub[1] == "Validation":
                current_table = text
    if not changed or not current_table or not previous_found:
        raise ValueError("Release changelog lacks changes, component table or previous release")
    return changed, migration, current_table


def verify_table(table: str, manifest: dict) -> None:
    rows = re.findall(r"(?m)^\|\s*(agent-app-[\w-]+)\s*\|\s*(v\d+\.\d+\.\d+)\s*\|\s*$", table)
    expected = {(item["name"], item["tag"]) for item in manifest["components"]}
    if len(rows) != len(expected) or set(rows) != expected or "infra / AI Landing Zone" in table:
        raise ValueError("Changelog component table does not match the manifest")


def previous_release(releases: list[dict], tag: str) -> dict:
    prior = [
        item for item in releases
        if not item["draft"] and VERSION.fullmatch(item["tag_name"])
        and version(item["tag_name"]) < version(tag)
    ]
    if not prior:
        raise ValueError("No previous published release to compare")
    return max(prior, key=lambda item: version(item["tag_name"]))


def previously_recorded(releases: list[dict], previous: str) -> dict[str, set[int]]:
    result: dict[str, set[int]] = {}
    for release in releases:
        if release["draft"] or not VERSION.fullmatch(release["tag_name"]):
            continue
        if version(release["tag_name"]) > version(previous):
            continue
        body = release.get("body") or ""
        match = re.search(
            r"(?ms)^## Included pull requests and issues\s*\n(.*?)(?=^## |\Z)", body,
        )
        if not match:
            continue
        for line in match[1].splitlines():
            if line.lower().startswith("- **issues:**"):
                continue
            for repo, number in re.findall(r"(Azure/[\w.-]+)#(\d+)", line):
                result.setdefault(repo.lower(), set()).add(int(number))
            local = re.sub(r"Azure/[\w.-]+#\d+", "", line)
            for number in re.findall(r"(?<![\w/])#(\d+)", local):
                result.setdefault(REPOSITORY.lower(), set()).add(int(number))
    return result


def number_from_subject(subject: str) -> int | None:
    match = PR_SUBJECT.search(subject)
    return int(match[1] or match[2]) if match else None


def commit_subjects(base: str, head: str) -> list[tuple[str, str]]:
    output = git("log", "--format=%H%x09%s", f"{base}..{head}")
    return [tuple(line.split("\t", 1)) for line in output.splitlines() if "\t" in line]


def component_subjects(repo: str, old: str, new: str) -> list[tuple[str, str]]:
    pages = api(f"repos/{repo}/compare/{old}...{new}?per_page=100", paginate=True)
    if not pages or pages[0]["status"] not in {"ahead", "identical"}:
        raise ValueError(f"Component tags are not in release order: {repo}")
    commits = [item for page in pages for item in page["commits"]]
    if len(commits) != pages[0]["total_commits"]:
        raise ValueError(f"Incomplete component comparison: {repo}")
    return [(item["sha"], item["commit"]["message"].splitlines()[0]) for item in commits]


def same_platform_patch(candidate: str, original: str) -> bool:
    if not SHA.fullmatch(candidate) or not SHA.fullmatch(original):
        return False
    available = subprocess.run(
        ["git", "cat-file", "-e", f"{original}^{{commit}}"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    if available.returncode:
        subprocess.run(["git", "fetch", "--no-tags", "origin", original], check=True)
    patches = []
    for commit in (candidate, original):
        parents = git("rev-list", "--parents", "-n", "1", commit).split()
        if len(parents) != 2:
            return False
        patch = subprocess.run(
            ["git", "diff-tree", "--no-commit-id", "--root", "-p", "--binary",
             "--full-index", commit],
            check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        ).stdout
        patches.append(patch)
    return bool(patches[0]) and patches[0] == patches[1]


def verified_prs(repo: str, commits: list[tuple[str, str]], merged_at: str,
                 already: set[int] | None = None) -> dict[int, dict]:
    found = {}
    for sha, subject in commits:
        number = number_from_subject(subject)
        if number is None or number in (already or set()) or number in found:
            continue
        pr = api(f"repos/{repo}/pulls/{number}")
        original = pr.get("merge_commit_sha") or ""
        if (not pr.get("merged_at") or pr["merged_at"] > merged_at
                or (original != sha and
                    (repo != REPOSITORY or not same_platform_patch(sha, original)))):
            raise ValueError(f"Cannot verify {repo}#{number} against its commit")
        found[number] = pr
    return found


def planning_only(repo: str, number: int) -> bool:
    """Spec-only and ADR-only PRs plan an issue but do not deliver it."""
    pages = api(f"repos/{repo}/pulls/{number}/files?per_page=100", paginate=True)
    files = [item for page in pages for item in page]
    if not files or len(files) >= PR_FILE_LIMIT:
        return False
    paths = [
        path for item in files
        for path in (item["filename"], item.get("previous_filename"))
        if path
    ]
    return all(path.startswith(PLANNING_PATHS) for path in paths)


def issue_references(repo: str, prs: dict[int, dict]) -> set[tuple[str, int]]:
    refs: set[tuple[str, int]] = set()
    for number, pr in prs.items():
        lines = (pr.get("body") or "").splitlines()
        if not any(ISSUE_REF.match(line) for line in lines):
            continue
        if planning_only(repo, number):
            logging.info("Skipping issue references of planning-only PR %s#%s", repo, number)
            continue
        for line in lines:
            match = ISSUE_REF.match(line)
            if not match:
                continue
            offset = match.end()
            while issue_match := ISSUE_NUMBER.match(line, offset):
                issue_repo, number = issue_match[1] or repo, int(issue_match[2])
                if issue_repo.lower() not in ISSUE_REPOSITORIES:
                    raise ValueError("Issue reference is outside the supported repositories")
                issue = api(f"repos/{issue_repo}/issues/{number}")
                if "pull_request" in issue:
                    raise ValueError(f"{issue_repo}#{number} is a PR, not an issue")
                refs.add((issue_repo, number))
                separator = ISSUE_SEPARATOR.match(line, issue_match.end())
                if not separator:
                    break
                offset = separator.end()
    return refs


def verify_required_checks(pr: dict) -> None:
    head, merged_at = pr["head"]["sha"], pr["merged_at"]
    check_run(REPOSITORY, head, merged_at, "quality-gate", WORKFLOW, "pull_request")
    check_run(REPOSITORY, head, merged_at, "release-branch-required",
              ".github/workflows/release-branch-guard.yml", "pull_request_target")
    rules = api(f"repos/{REPOSITORY}/rules/branches/main")
    required = [
        check for rule in rules if rule["type"] == "required_status_checks"
        for check in rule["parameters"]["required_status_checks"]
    ]
    contexts = {item["context"] for item in required}
    if not {"quality-gate", "release-branch-required"}.issubset(contexts):
        raise ValueError("Expected main branch protection checks are missing")
    pages = api(f"repos/{REPOSITORY}/commits/{head}/check-runs?per_page=100", paginate=True)
    checks = [item for page in pages for item in page["check_runs"]]
    required.append({"context": "CodeQL", "integration_id": 57789})
    for requirement in required:
        matching = [
            item for item in checks if item.get("name") == requirement["context"]
            and (not requirement.get("integration_id")
                 or item.get("app", {}).get("id") == requirement["integration_id"])
        ]
        if not matching:
            raise ValueError(f"Missing required PR check: {requirement['context']}")
        latest = max(matching, key=lambda item: (item.get("started_at") or "", item["id"]))
        if (latest["status"] != "completed" or latest["conclusion"] != "success"
                or not latest.get("completed_at") or latest["completed_at"] > merged_at):
            raise ValueError(f"Required PR check did not pass before merge: {requirement['context']}")


def component_release_prs(repo: str, old_tag: str, found: dict[int, dict]) -> dict[int, dict]:
    """Include source PRs only when their release head matches its merged tree."""
    expanded = dict(found)
    for pr in list(found.values()):
        if pr["base"]["ref"] != "main" or not RELEASE.fullmatch(pr["head"]["ref"]):
            continue
        head = pr["head"]["sha"]
        merge = pr["merge_commit_sha"]
        if not SHA.fullmatch(head) or not SHA.fullmatch(merge):
            raise ValueError(f"Invalid component release PR: {repo}#{pr['number']}")
        source_tree = api(f"repos/{repo}/commits/{head}")["commit"]["tree"]["sha"]
        merged_tree = api(f"repos/{repo}/commits/{merge}")["commit"]["tree"]["sha"]
        if source_tree != merged_tree:
            raise ValueError(f"Component release PR tree differs from merge: {repo}#{pr['number']}")
        expanded.update(verified_prs(
            repo, component_subjects(repo, old_tag, head), pr["merged_at"],
        ))
        for line in (pr.get("body") or "").splitlines():
            if not re.match(r"^\s*(?:[-*]\s*)?(?:includes?|carries)\b", line, re.I):
                continue
            if re.search(r"\b(?:not|exclude[ds]?|without)\b", line, re.I):
                continue
            for number in re.findall(r"(?<![\w/])#(\d+)", line):
                item = api(f"repos/{repo}/pulls/{number}")
                if not item.get("merged_at") or item["merged_at"] > pr["merged_at"]:
                    raise ValueError(f"Unverified included PR: {repo}#{number}")
                expanded[int(number)] = item
    return expanded


def notes(tag: str, previous: str, manifest: dict, changelog: str,
          prs: dict[str, dict[int, dict]], issues: set[tuple[str, int]]) -> str:
    changed, migration, table = sections(changelog, tag, previous)
    verify_table(table, manifest)
    rows = ["| Component | Version |", "| --- | --- |"]
    rows.extend(f"| {item['name']} | {item['tag']} |" for item in manifest["components"])
    result = ["## Changed", "", "\n\n".join(changed), "", "## Component versions", "", "\n".join(rows),
              "", "## Validation", "",
              "- The merged commit passed the Quality gate. Live Bicep and Terraform validation is pending.",
              ""]
    if migration:
        result.extend(["## Migration", "", "\n\n".join(migration), ""])
    result.extend(["## Included pull requests and issues", ""])
    for repo in sorted(prs):
        if prs[repo]:
            refs = ", ".join(
                f"#{number}" if repo == REPOSITORY else f"{repo}#{number}"
                for number in sorted(prs[repo])
            )
            result.append(f"- **{repo}:** {refs}.")
    if issues:
        refs = ", ".join(
            f"#{number}" if repo == REPOSITORY else f"{repo}#{number}"
            for repo, number in sorted(issues)
        )
        result.append(f"- **Issues:** {refs}.")
    body = "\n".join(result).strip() + "\n"
    if PRIVATE_NAME.search(body):
        raise ValueError("Release notes contain a private validation environment name")
    return body


def main() -> None:
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    payload = event["workflow_run"]
    if (event["repository"]["full_name"] != REPOSITORY or payload["event"] != "push"
            or payload["head_branch"] != "main" or payload["conclusion"] != "success"):
        raise ValueError("Not a successful main push quality run")
    run = api(f"repos/{REPOSITORY}/actions/runs/{payload['id']}")
    if (run["path"] != WORKFLOW or run["event"] != "push" or run["head_branch"] != "main"
            or run["status"] != "completed" or run["conclusion"] != "success"
            or run["head_sha"] != payload["head_sha"]):
        raise ValueError("Quality workflow run verification failed")
    commit = run["head_sha"]
    pages = api(f"repos/{REPOSITORY}/commits/{commit}/pulls?per_page=100", paginate=True)
    release_prs = [
        item for page in pages for item in page
        if item.get("merge_commit_sha") == commit and item.get("merged_at")
        and RELEASE.fullmatch(item["head"]["ref"])
        and item["base"]["ref"] == "main"
    ]
    if not release_prs:
        logging.info("Commit is not a merged release PR, skipping publication")
        return
    pr = merged_release(REPOSITORY, commit)
    verify_required_checks(pr)
    tag, manifest, changelog = release_input(commit, pr["head"]["ref"])
    existing_tag = tag_commit(REPOSITORY, tag)
    existing = get_optional(f"repos/{REPOSITORY}/releases/tags/{tag}")
    if existing_tag and existing_tag != commit:
        raise ValueError("Release tag already points to a different commit")
    if existing:
        if existing["draft"] or existing["name"] != tag or existing_tag != commit:
            raise ValueError("Existing release conflicts with this candidate")
        logging.info("Release %s already exists at the correct commit", tag)
        return
    for item in manifest["components"]:
        repo = "Azure/" + item["name"]
        release = api(f"repos/{repo}/releases/tags/{item['tag']}")
        if release["draft"] or tag_commit(repo, item["tag"]) != item["commit"]:
            raise ValueError(f"Component release is not published at its pin: {repo}")
    pages = api(f"repos/{REPOSITORY}/releases?per_page=100", paginate=True)
    releases = [item for page in pages for item in page]
    previous = previous_release(releases, tag)
    prev_tag = previous["tag_name"]
    prev_commit = tag_commit(REPOSITORY, prev_tag)
    if not prev_commit:
        raise ValueError("Previous release tag is missing")
    subprocess.run(["git", "merge-base", "--is-ancestor", prev_commit, commit], check=True)
    subprocess.run(
        ["git", "fetch", "--no-tags", "origin", f"refs/pull/{pr['number']}/head"],
        check=True,
    )
    head = pr["head"]["sha"]
    already = previously_recorded(releases, prev_tag)
    platform = verified_prs(
        REPOSITORY, commit_subjects(prev_commit, head) + commit_subjects(prev_commit, commit),
        pr["merged_at"], already.get(REPOSITORY.lower(), set()),
    )
    platform[pr["number"]] = pr
    prs = {REPOSITORY: {
        number: item for number, item in platform.items()
        if number not in already.get(REPOSITORY.lower(), set())
    }}
    old_manifest = json.loads(show(prev_commit, "manifest.json"))
    old_components = {item["name"]: item for item in old_manifest["components"]}
    if set(old_components) != COMPONENTS or len(old_manifest["components"]) != len(COMPONENTS):
        raise ValueError("Previous release has an unexpected component manifest")
    for item in manifest["components"]:
        old = old_components[item["name"]]
        if (old.get("repo") != item["repo"] or not VERSION.fullmatch(old.get("tag", ""))
                or not SHA.fullmatch(old.get("commit", ""))):
            raise ValueError(f"Previous release has an invalid component pin: {item['name']}")
        if old["tag"] == item["tag"]:
            if old["commit"] != item["commit"]:
                raise ValueError(f"Component tag has conflicting commits: {item['name']}")
            continue
        repo = "Azure/" + item["name"]
        if tag_commit(repo, old["tag"]) != old["commit"]:
            raise ValueError(f"Previous component tag no longer matches its pin: {repo}")
        found = verified_prs(repo, component_subjects(repo, old["tag"], item["tag"]), pr["merged_at"])
        found = component_release_prs(repo, old["tag"], found)
        prs[repo] = {
            number: entry for number, entry in found.items()
            if number not in already.get(repo.lower(), set())
        }
    issues = set().union(*(issue_references(repo, entries) for repo, entries in prs.items()))
    body = notes(tag, prev_tag, manifest, changelog, prs, issues)
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "notes.md"
        path.write_text(body, encoding="utf-8", newline="\n")
        command = ["gh", "release", "create", tag, "--repo", REPOSITORY, "--target", commit,
                   "--prerelease", "--title", tag, "--notes-file", str(path)]
        if existing_tag:
            command.append("--verify-tag")
        subprocess.run(command, check=True)
    if tag_commit(REPOSITORY, tag) != commit:
        raise ValueError("Published tag does not point to the merged commit")
    published = api(f"repos/{REPOSITORY}/releases/tags/{tag}")
    if published["draft"] or not published["prerelease"] or published["name"] != tag or published["body"] != body:
        raise ValueError("Published release did not match the verified pre-release")
    logging.info("Published %s as a pre-release", tag)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    main()
