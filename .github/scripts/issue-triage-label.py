"""Apply the triage's Spec Kit label without overriding a previous removal."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys


LABEL = "spec-driven"
REQUEST_TYPE = "classify_spec_driven"


class GitHubAPIError(RuntimeError):
    def __init__(self, message, not_found=False):
        super().__init__(message)
        self.not_found = not_found


def api(*arguments):
    result = subprocess.run(
        ["gh", "api", *arguments],
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode:
        message = result.stderr.strip() or "GitHub API request failed"
        raise GitHubAPIError(message, not_found="HTTP 404" in message)
    return json.loads(result.stdout)


def flag(item, name):
    value = item.get(name, False)
    if value is True or value == "true":
        return True
    if value is False or value == "false" or value is None:
        return False
    raise ValueError(f"{name} must be a boolean")


def text(item, name):
    value = item.get(name, "")
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    return value.strip()


def qualifies(item):
    issue_type = item.get("issue_type")
    if issue_type not in {"Bug", "Feature", "Task"}:
        raise ValueError("issue_type must be Bug, Feature, or Task")
    if not text(item, "reason"):
        raise ValueError("a reason is required")
    if issue_type == "Task":
        return False
    if issue_type == "Feature":
        conditions = [
            flag(item, key)
            for key in (
                "feature_existing_or_static",
                "feature_outcome_and_defaults",
                "feature_no_new_rules_or_open_decisions",
            )
        ]
        return not all(conditions)

    decisions_open = flag(item, "bug_decisions_open")
    decisions_required = flag(item, "bug_decisions_required")
    if not decisions_open or not decisions_required:
        return False
    decisions = []
    for number in ("first", "second"):
        decision = text(item, f"bug_{number}_decision")
        option_a = text(item, f"bug_{number}_option_a")
        option_b = text(item, f"bug_{number}_option_b")
        if not decision or not option_a or not option_b or option_a.casefold() == option_b.casefold():
            return False
        decisions.append(decision.casefold())
    return decisions[0] != decisions[1]


def target(repository, issue_number):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository) or any(
        part in {".", ".."} for part in repository.split("/")
    ):
        raise ValueError("invalid GitHub repository")
    if not re.fullmatch(r"[1-9][0-9]*", issue_number):
        return None
    return f"repos/{repository}/issues/{issue_number}"


def snapshot(endpoint):
    try:
        issue = api(endpoint)
    except GitHubAPIError as error:
        if not error.not_found:
            raise
        print("::warning::The issue was not found or is inaccessible.")
        return {"valid": False, "present": False, "removed": False, "triaged": False}

    if not isinstance(issue, dict):
        raise ValueError("GitHub returned invalid issue data")
    if issue.get("state") != "open" or issue.get("pull_request") is not None:
        return {"valid": False, "present": False, "removed": False, "triaged": False}

    labels = issue.get("labels")
    if not isinstance(labels, list) or any(
        not isinstance(label, dict) or not isinstance(label.get("name"), str)
        for label in labels
    ):
        raise ValueError("GitHub returned invalid issue labels")
    names = {label["name"].casefold() for label in labels}

    pages = api("--paginate", "--slurp", f"{endpoint}/events?per_page=100")
    if not isinstance(pages, list) or any(not isinstance(page, list) for page in pages):
        raise ValueError("GitHub returned invalid issue event pages")
    removed = False
    for page in pages:
        for event in page:
            if not isinstance(event, dict):
                raise ValueError("GitHub returned an invalid issue event")
            if event.get("event") == "unlabeled":
                label = event.get("label")
                if not isinstance(label, dict) or not isinstance(label.get("name"), str):
                    raise ValueError("GitHub returned an unlabeled event without a label")
                removed |= label["name"].casefold() == LABEL

    issue_type = issue.get("type")
    if issue_type is not None and (
        not isinstance(issue_type, dict) or not isinstance(issue_type.get("name"), str)
    ):
        raise ValueError("GitHub returned an invalid issue type")
    return {
        "valid": True,
        "present": LABEL in names,
        "removed": removed,
        "triaged": "triaged" in names,
        "issue_type": issue_type["name"] if issue_type else None,
    }


def apply(item, endpoint, staged=False):
    if not qualifies(item):
        return "not eligible"
    if staged:
        return "staged"

    state = snapshot(endpoint)
    if not state["valid"]:
        raise ValueError("the target is not an open issue")
    if not state["issue_type"]:
        raise ValueError("the issue has no type")
    if state["issue_type"].casefold() != item["issue_type"].casefold():
        raise ValueError("the requested type differs from the issue's current type")
    if state["present"]:
        return "already present"
    if state["removed"]:
        return "previously removed"

    labels = api("--method", "POST", endpoint + "/labels", "--raw-field", "labels[]=spec-driven")
    if not isinstance(labels, list) or not any(
        isinstance(label, dict) and label.get("name", "").casefold() == LABEL
        for label in labels
    ):
        raise ValueError("GitHub did not confirm the spec-driven label")
    return "applied"


def write_outputs(values):
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        for name, value in values.items():
            output.write(f"{name}={str(value).lower()}\n")


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in {"inspect", "apply"}:
        raise ValueError("expected inspect or apply")
    endpoint = target(os.environ["GITHUB_REPOSITORY"], os.environ.get("ISSUE_NUMBER", ""))
    if sys.argv[1] == "inspect":
        if endpoint is None:
            print("::warning::The issue number is invalid.")
            state = {"valid": False, "present": False, "removed": False, "triaged": False}
        else:
            state = snapshot(endpoint)
        write_outputs({key: state[key] for key in ("valid", "present", "removed", "triaged")})
        return

    if endpoint is None:
        raise ValueError("the issue number is invalid")
    payload = json.loads(Path(os.environ["GH_AW_AGENT_OUTPUT"]).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise ValueError("invalid agent output")
    if any(not isinstance(item, dict) for item in payload["items"]):
        raise ValueError("invalid agent output item")
    requests = [item for item in payload["items"] if item.get("type") == REQUEST_TYPE]
    if len(requests) > 1:
        raise ValueError("only one Spec Kit classification is allowed")
    result = (
        apply(requests[0], endpoint, os.environ.get("GH_AW_SAFE_OUTPUTS_STAGED") == "true")
        if requests
        else "not requested"
    )
    print(f"Spec Kit label: {result}")
    write_outputs({"status": "success" if result == "applied" else "skipped"})


if __name__ == "__main__":
    main()
