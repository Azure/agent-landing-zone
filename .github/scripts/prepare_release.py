"""Prepare a release branch without creating a PR or publishing a tag."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import publish_release as publication
from release_evidence import REPOSITORY, SHA


VERSION = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\Z")
HEADING = re.compile(r"(?m)^## \[([^\]]+)\](?: - \d{4}-\d{2}-\d{2})?[ \t]*$")


def command(*args: str, data: str | None = None) -> str:
    result = subprocess.run(
        list(args), input=data, text=True, encoding="utf-8", check=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    return result.stdout.strip()


def git(*args: str) -> str:
    return command("git", *args)


def api_write(path: str, data: dict) -> dict:
    return json.loads(command(
        "gh", "api", "--method", "POST", path, "--input", "-",
        data=json.dumps(data),
    ))


def check_version(value: str) -> str:
    if not VERSION.fullmatch(value):
        raise ValueError("Version must be X.Y.Z without a v prefix or leading zeroes")
    return f"v{value}"


def component_table(manifest: dict) -> str:
    components = manifest.get("components")
    if not isinstance(components, list) or len(components) != len(publication.COMPONENTS):
        raise ValueError("Unexpected component manifest")
    names = [item.get("name") for item in components]
    if set(names) != publication.COMPONENTS or len(names) != len(set(names)):
        raise ValueError("Unexpected or duplicate component names")
    rows = ["| Component | Version |", "| --- | --- |"]
    for item in components:
        name, tag, commit = item["name"], item.get("tag", ""), item.get("commit", "")
        if (
            item.get("repo") != f"https://github.com/Azure/{name}.git"
            or not publication.VERSION.fullmatch(tag)
            or not SHA.fullmatch(commit)
        ):
            raise ValueError(f"Invalid component pin: {name}")
        rows.append(f"| {name} | {tag} |")
    return "\n".join(rows)


def check_component_bindings(root: Path, manifest: dict) -> None:
    components = manifest["components"]
    definition = json.loads((root / "app-definition.json").read_text(encoding="utf-8"))
    expected = {item["name"].removeprefix("agent-app-"): item["commit"] for item in components}
    definitions = definition.get("components", [])
    actual = {item["name"]: item.get("source", {}).get("commit") for item in definitions}
    if len(actual) != len(definitions) or actual != expected:
        raise ValueError("Application definition component commits do not match the manifest")
    fixture = json.loads(
        (root / "infra/tests/contracts/fixtures/incorporated-foundation-normalization.json")
        .read_text(encoding="utf-8")
    )
    try:
        pinned = fixture["projection"]["changes"]["variables"]["changes"]["$fxv#0"]["changes"]["components"]["after"]
    except (KeyError, TypeError) as exc:
        raise ValueError("Component pin fixture has an unexpected shape") from exc
    if pinned != components:
        raise ValueError("Component pin fixture does not match the manifest")


def prepare_changelog(content: str, tag: str, date: str, table: str, previous: str) -> str:
    headings = list(HEADING.finditer(content))
    if not headings or headings[0].group(1) != "Unreleased":
        raise ValueError("Changelog must start with an Unreleased section")
    if sum(match.group(1) == "Unreleased" for match in headings) != 1:
        raise ValueError("Changelog must have exactly one Unreleased section")
    if not any(match.group(1) == previous for match in headings):
        raise ValueError(f"Changelog is missing the previous release {previous}; reconcile main and develop")
    if any(match.group(1) == tag for match in headings):
        raise ValueError(f"Changelog already contains {tag}")
    first = headings[0]
    end = headings[1].start() if len(headings) > 1 else len(content)
    section = content[first.end():end]
    changes = re.findall(
        r"(?ms)^### (?:Added|Changed|Fixed|Security|Removed|Deprecated)\s*\n"
        r"(.*?)(?=^### |\Z)",
        section,
    )
    if not any(re.search(r"(?m)^\s*[-*]\s+\S", change) for change in changes):
        raise ValueError("Unreleased must contain a meaningful release change")
    if publication.PRIVATE_NAME.search(section):
        raise ValueError("Unreleased contains a private validation environment name")
    validation = list(re.finditer(r"(?m)^### Validation[ \t]*$", section))
    if len(validation) > 1:
        raise ValueError("Unreleased contains multiple Validation sections")
    if validation:
        start = validation[0].end()
        next_heading = re.search(r"(?m)^### ", section[start:])
        finish = start + next_heading.start() if next_heading else len(section)
        existing = section[start:finish].strip()
        if existing:
            publication.verify_table(existing, {"components": [
                {"name": name, "tag": version}
                for name, version in re.findall(
                    r"(?m)^\|\s*(agent-app-[\w-]+)\s*\|\s*(v\d+\.\d+\.\d+)\s*\|\s*$",
                    table,
                )
            ]})
        else:
            section = section[:start] + "\n\n" + table + "\n\n" + section[finish:]
    else:
        migration = re.search(r"(?m)^### Migration[ \t]*$", section)
        index = migration.start() if migration else len(section)
        section = section[:index].rstrip() + "\n\n### Validation\n\n" + table + "\n\n" + section[index:]
    return content[:first.start()] + f"## [{tag}] - {date}" + section + content[end:]


def verify_component_releases(manifest: dict) -> None:
    for item in manifest["components"]:
        repo = "Azure/" + item["name"]
        release = publication.api(f"repos/{repo}/releases/tags/{item['tag']}")
        if release.get("draft") or release.get("prerelease"):
            raise ValueError(f"Component release is not stable and published: {repo}@{item['tag']}")
        if publication.tag_commit(repo, item["tag"]) != item["commit"]:
            raise ValueError(f"Component tag does not match the manifest commit: {repo}@{item['tag']}")


def assert_refs(main: str, develop: str) -> None:
    for branch, expected in (("main", main), ("develop", develop)):
        observed = publication.api(f"repos/{REPOSITORY}/branches/{branch}")["commit"]["sha"]
        if observed != expected:
            raise ValueError(f"{branch} changed during preparation; inspect the run before retrying")


def make_pr_body(tag: str, main: str, develop: str, refs: set[tuple[str, int]]) -> str:
    lines = [
        "## Summary",
        f"- Prepare {tag} from `develop` at `{develop}`.",
        f"- Compare and preserve the `main` baseline `{main}`.",
        "- Review the changelog, component pins and release scope before merging.",
        "",
        "## Validation",
        "- [ ] Required PR checks and the exact candidate have passed.",
        "- [ ] Release contents, component compatibility and issue references have been reviewed.",
        "- [ ] The implications of the release merge and publication have been reviewed.",
    ]
    for repo, number in sorted(refs, key=lambda value: (value[0].lower(), value[1])):
        target = f"#{number}" if repo.lower() == REPOSITORY.lower() else f"{repo}#{number}"
        lines.extend(["", f"Refs {target}"])
    return "\n".join(lines) + "\n"


def pr_command(tag: str, branch: str, body: str) -> str:
    # These single-quoted arguments work in both Bash and PowerShell.
    if "'" in body:
        raise ValueError("PR body cannot safely be embedded in the cross-shell command")
    return (
        f"gh pr create --repo {REPOSITORY} --base main --head {branch} "
        f"--title 'Release {tag}' --body '{body.rstrip()}' --draft"
    )


def main() -> None:
    tag = check_version(os.environ["RELEASE_VERSION"])
    main_sha = os.environ["GITHUB_SHA"]
    if os.environ.get("GITHUB_REPOSITORY") != REPOSITORY or not SHA.fullmatch(main_sha):
        raise ValueError("Release preparation requires the trusted repository and main commit")
    root = Path(os.environ["CANDIDATE_DIR"]).resolve()
    os.chdir(root)
    develop = git("rev-parse", "HEAD")
    if not SHA.fullmatch(develop) or git("status", "--porcelain", "--untracked-files=all"):
        raise ValueError("Candidate checkout must be clean and resolve to an exact commit")
    assert_refs(main_sha, develop)
    branch = f"release/{tag[1:]}"
    if publication.get_optional(f"repos/{REPOSITORY}/git/ref/heads/{branch}") is not None:
        raise ValueError(f"Branch {branch} already exists; inspect it before recovery")
    if publication.tag_commit(REPOSITORY, tag) or publication.get_optional(
        f"repos/{REPOSITORY}/releases/tags/{tag}"
    ) is not None:
        raise ValueError(f"Tag or release {tag} already exists")

    pages = publication.api(f"repos/{REPOSITORY}/releases?per_page=100", paginate=True)
    releases = [item for page in pages for item in page]
    stable_versions = [
        publication.version(item["tag_name"]) for item in releases
        if not item["draft"] and publication.VERSION.fullmatch(item["tag_name"])
    ]
    if stable_versions and publication.version(tag) <= max(stable_versions):
        raise ValueError(f"{tag} must be newer than every existing published release")
    previous = publication.previous_release(releases, tag)["tag_name"]
    previous_commit = publication.tag_commit(REPOSITORY, previous)
    if not previous_commit:
        raise ValueError(f"Previous release tag {previous} is missing")

    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    table = component_table(manifest)
    check_component_bindings(root, manifest)
    verify_component_releases(manifest)
    changelog_path = root / "CHANGELOG.md"
    changelog = prepare_changelog(
        changelog_path.read_text(encoding="utf-8"), tag,
        datetime.now(timezone.utc).date().isoformat(), table, previous,
    )
    publication.sections(changelog, tag, previous)
    manifest["tag"] = tag
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    changelog_path.write_text(changelog, encoding="utf-8", newline="\n")
    (root / "VERSION").write_text(tag + "\n", encoding="utf-8", newline="\n")
    git("add", "--", "manifest.json", "CHANGELOG.md", "VERSION")
    tree = git("write-tree")
    message = (
        f"Prepare release {tag}\n\n"
        "Co-authored-by: Copilot App <223556219+Copilot@users.noreply.github.com>"
    )
    env = os.environ.copy()
    env.update({
        "GIT_AUTHOR_NAME": "github-actions[bot]",
        "GIT_AUTHOR_EMAIL": "41898282+github-actions[bot]@users.noreply.github.com",
        "GIT_COMMITTER_NAME": "github-actions[bot]",
        "GIT_COMMITTER_EMAIL": "41898282+github-actions[bot]@users.noreply.github.com",
    })
    local_commit = subprocess.run(
        ["git", "commit-tree", tree, "-p", develop], input=message, text=True,
        encoding="utf-8", stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, env=env,
    ).stdout.strip()
    try:
        git("merge-tree", "--write-tree", main_sha, local_commit)
    except subprocess.CalledProcessError as exc:
        raise ValueError(
            "Release candidate conflicts with main; reconcile histories before preparing the release"
        ) from exc

    already = publication.previously_recorded(releases, previous)
    cutoff = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    prs = publication.verified_prs(
        REPOSITORY, publication.commit_subjects(previous_commit, develop),
        cutoff, already.get(REPOSITORY.lower(), set()),
    )
    refs = publication.issue_references(REPOSITORY, prs)
    old_manifest = json.loads(git("show", f"{previous_commit}:manifest.json"))
    old_components = {item["name"]: item for item in old_manifest["components"]}
    if set(old_components) != publication.COMPONENTS or len(old_components) != len(old_manifest["components"]):
        raise ValueError("Previous release has an unexpected component manifest")
    for item in manifest["components"]:
        old = old_components[item["name"]]
        repo = "Azure/" + item["name"]
        if (
            old.get("repo") != item["repo"]
            or not publication.VERSION.fullmatch(old.get("tag", ""))
            or not SHA.fullmatch(old.get("commit", ""))
            or publication.tag_commit(repo, old["tag"]) != old["commit"]
        ):
            raise ValueError(f"Previous component release does not match its pin: {repo}")
        if old["tag"] == item["tag"]:
            if old["commit"] != item["commit"]:
                raise ValueError(f"Component tag has conflicting commits: {repo}")
            continue
        component_prs = publication.verified_prs(
            repo, publication.component_subjects(repo, old["tag"], item["tag"]),
            cutoff, already.get(repo.lower(), set()),
        )
        component_prs = publication.component_release_prs(repo, old["tag"], component_prs)
        refs.update(publication.issue_references(repo, component_prs))
    body = make_pr_body(tag, main_sha, develop, refs)
    create_pr = pr_command(tag, branch, body)
    assert_refs(main_sha, develop)

    tree_entries = []
    for name in ("manifest.json", "CHANGELOG.md", "VERSION"):
        encoded = base64.b64encode((root / name).read_bytes()).decode("ascii")
        blob = api_write(f"repos/{REPOSITORY}/git/blobs", {"content": encoded, "encoding": "base64"})
        tree_entries.append({"path": name, "mode": "100644", "type": "blob", "sha": blob["sha"]})
    base_tree = git("rev-parse", f"{develop}^{{tree}}")
    remote_tree = api_write(f"repos/{REPOSITORY}/git/trees", {"base_tree": base_tree, "tree": tree_entries})
    if remote_tree.get("sha") != tree:
        raise ValueError("GitHub candidate tree does not match the locally checked tree")
    commit = api_write(f"repos/{REPOSITORY}/git/commits", {
        "message": message, "tree": tree, "parents": [develop],
    })["sha"]
    assert_refs(main_sha, develop)
    try:
        created = api_write(f"repos/{REPOSITORY}/git/refs", {"ref": f"refs/heads/{branch}", "sha": commit})
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"Branch creation failed or could not be confirmed; inspect {branch} before retrying"
        ) from exc
    if created.get("ref") != f"refs/heads/{branch}" or created.get("object", {}).get("sha") != commit:
        raise RuntimeError(
            f"Branch creation response differs from the candidate; inspect {branch} before retrying"
        )
    summary = (
        f"## Release branch prepared\n\n"
        f"Branch: `{branch}` at `{commit}`. No pull request was created.\n\n"
        "Confirm that the branch still points to this commit, and review the issue "
        "references and release scope. With an authorized "
        "GitHub identity, run this command in Bash or PowerShell to open a draft PR:\n\n"
        f"```text\n{create_pr}\n```\n\n"
        "Confirm the PR head commit, body and required checks after creation. Review the effects of "
        "merging, including any automatic pre-release publication, before approval.\n"
    )
    print(summary)
    try:
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as output:
            output.write(summary)
    except (OSError, KeyError) as exc:
        raise RuntimeError(
            f"Branch {branch} was created, but the run summary could not be saved; "
            "inspect the branch and run log before recovery"
        ) from exc


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError, RuntimeError) as exc:
        print(f"::error::{exc}", file=sys.stderr)
        sys.exit(1)
