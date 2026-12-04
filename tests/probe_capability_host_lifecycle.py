"""Bounded local architecture probes using Terraform's built-in provider only."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", type=Path)
arguments = parser.parse_args()
TERRAFORM = shutil.which("terraform")
assert TERRAFORM
RESULTS = []
INVENTORY = {
    "version": 4,
    "terraform_version": "1.13.0",
    "serial": 1,
    "lineage": "00000000-0000-0000-0000-000000000001",
    "outputs": {"name": {"value": "Existing_Host", "type": "string"}},
    "resources": [],
}
BASE = """
terraform { required_version = ">= 1.13.0, < 2.0.0" }
variable "revision" { type = string }
variable "enable_gate" { type = bool }
variable "host" {
  type = string
  VALIDATION
}
resource "terraform_data" "parent" {
  input = var.revision
}
data "terraform_remote_state" "inventory" {
  backend = "local"
  config = { path = "${path.module}/inventory.tfstate" }
  depends_on = [terraform_data.parent]
}
MODULE
resource "terraform_data" "host" {
  HOST_DEPENDENCIES
  input = var.host
  triggers_replace = var.host
  lifecycle {
    LIFECYCLE_POLICY
    precondition {
      condition = data.terraform_remote_state.inventory.outputs.name == var.host
      error_message = "Creation-only inventory rejected a host rename."
    }
  }
}
"""
MODULE = """
module "intent_gate" {
  source = "./gate"
  for_each = var.enable_gate ? toset([
    data.terraform_remote_state.inventory.outputs.name == var.host ? "verified" : "rejected"
  ]) : toset([])
  verified = each.key == "verified"
}
"""
GATE = """
variable "verified" { type = bool }
output "verified" {
  value = var.verified
  precondition {
    condition = var.verified
    error_message = "Creation-only inventory rejected a host rename."
  }
}
"""
VALIDATION = """
validation {
  condition = !var.enable_gate || data.terraform_remote_state.inventory.outputs.name == var.host
  error_message = "Creation-only inventory rejected a host rename."
}
"""

for policy in ("create-before-destroy", "resource-precondition", "variable-validation", "plan-time-module"):
    with tempfile.TemporaryDirectory(prefix="agentlz-lifecycle-review-") as temporary:
        root = Path(temporary)
        (root / "gate").mkdir()
        (root / "gate" / "main.tf").write_text(GATE, encoding="utf-8")
        (root / "main.tf").write_text(
            BASE.replace("VALIDATION", VALIDATION if policy == "variable-validation" else "")
            .replace("MODULE", MODULE if policy == "plan-time-module" else "")
            .replace("HOST_DEPENDENCIES", "depends_on = [module.intent_gate]" if policy == "plan-time-module" else "")
            .replace("LIFECYCLE_POLICY", "create_before_destroy = true" if policy == "create-before-destroy" else ""),
            encoding="utf-8",
        )
        (root / "inventory.tfstate").write_text(json.dumps(INVENTORY), encoding="utf-8")

        def run(*arguments, directory=root):
            return subprocess.run(
                [TERRAFORM, f"-chdir={directory}", *arguments],
                capture_output=True, text=True, encoding="utf-8", timeout=60, check=False,
            )

        def checked(*arguments):
            result = run(*arguments)
            assert result.returncode == 0, result.stdout + result.stderr
            return result

        def values():
            state = json.loads(checked("show", "-json").stdout)
            return {
                item["address"]: item["values"]
                for item in state.get("values", {}).get("root_module", {}).get("resources", [])
                if item.get("mode") == "managed"
            }

        checked("init", "-backend=false", "-input=false", "-no-color")
        checked("apply", "-auto-approve", "-input=false", "-no-color",
                "-var=host=Existing_Host", "-var=revision=1", "-var=enable_gate=false")
        original = values()["terraform_data.host"]
        checked("plan", "-input=false", "-no-color", "-out=adopt.tfplan",
                "-var=host=Existing_Host", "-var=revision=1", "-var=enable_gate=true")
        checked("apply", "-input=false", "-no-color", "adopt.tfplan")
        assert values()["terraform_data.host"]["id"] == original["id"]
        removal_results = {}
        if policy == "plan-time-module":
            for always_check in (False, True):
                with tempfile.TemporaryDirectory(prefix="agentlz-override-removal-") as removal:
                    clone = Path(removal)
                    shutil.copytree(root, clone, dirs_exist_ok=True)
                    config = (clone / "main.tf").read_text(encoding="utf-8")
                    if always_check:
                        config = config.replace("var.enable_gate ? toset", "true ? toset")
                    else:
                        config = config.replace(
                            "condition = data.terraform_remote_state.inventory.outputs.name == var.host",
                            "condition = !var.enable_gate || data.terraform_remote_state.inventory.outputs.name == var.host",
                        )
                    (clone / "main.tf").write_text(config, encoding="utf-8")
                    removed = run(
                        "plan", "-input=false", "-no-color", "-out=removal.tfplan",
                        "-var=host=Generated_Default", "-var=revision=1", "-var=enable_gate=false",
                        directory=clone,
                    )
                    if always_check:
                        assert removed.returncode != 0
                        assert "Creation-only inventory rejected a host rename" in removed.stderr
                        removal_results["removal_rejected_with_unconditional_inventory_guard"] = True
                    else:
                        assert removed.returncode == 0, removed.stdout + removed.stderr
                        applied = run("apply", "-input=false", "-no-color", "removal.tfplan", directory=clone)
                        assert applied.returncode == 0, applied.stdout + applied.stderr
                        changed = json.loads(run("show", "-json", directory=clone).stdout)
                        host = next(item for item in changed["values"]["root_module"]["resources"]
                                    if item["address"] == "terraform_data.host")
                        assert host["values"]["id"] != original["id"]
                        removal_results["removal_replaced_host_when_guard_was_override_only"] = True
        known_mismatch = run("plan", "-input=false", "-no-color",
                             "-var=host=Different_Host", "-var=revision=1", "-var=enable_gate=true")
        assert known_mismatch.returncode != 0
        plan = run("plan", "-input=false", "-no-color", "-out=rename.tfplan",
                   "-var=host=Different_Host", "-var=revision=2", "-var=enable_gate=true")
        result = {
            "policy": policy,
            "same_name_saved_plan_preserved_id": True,
            "known_mismatch_rejected_during_plan": True,
            "deferred_plan_rejected": plan.returncode != 0,
            **removal_results,
        }
        if plan.returncode == 0:
            saved = json.loads(checked("show", "-json", "rename.tfplan").stdout)
            host_change = next(item for item in saved["resource_changes"]
                               if item["address"] == "terraform_data.host")
            result["saved_host_actions"] = host_change["change"]["actions"]
            applied = run("apply", "-input=false", "-no-color", "rename.tfplan")
            result["apply_rejected"] = applied.returncode != 0
            result["diagnostic"] = applied.stderr.strip()
        else:
            result["diagnostic"] = plan.stderr.strip()
            failed_plan = root / "rename.tfplan"
            if failed_plan.exists():
                refused = run("apply", "-input=false", "-no-color", str(failed_plan))
                assert refused.returncode != 0
                assert "Cannot apply incomplete plan" in refused.stderr
            result["no_applicable_deferred_plan"] = True
            targeted = run("plan", "-input=false", "-no-color", "-target=terraform_data.host",
                           "-var=host=Different_Host", "-var=revision=2", "-var=enable_gate=true")
            assert "Invalid for_each argument" in targeted.stderr
            result["targeted_host_plan_also_rejected"] = targeted.returncode != 0
        current = values()
        retained = current.get("terraform_data.host")
        result["original_host_preserved"] = retained is not None and retained["id"] == original["id"]
        result["parent_revision"] = current["terraform_data.parent"]["input"]
        raw = json.loads((root / "terraform.tfstate").read_text(encoding="utf-8"))
        result["parent_create_before_destroy"] = any(
            instance.get("create_before_destroy", False)
            for item in raw["resources"] if item.get("name") == "parent"
            for instance in item["instances"]
        )
        if policy == "create-before-destroy":
            config = (root / "main.tf").read_text(encoding="utf-8")
            (root / "main.tf").write_text(config.replace("create_before_destroy = true", ""), encoding="utf-8")
            checked("apply", "-auto-approve", "-input=false", "-no-color",
                    "-var=host=Existing_Host", "-var=revision=2", "-var=enable_gate=true")
            rolled_back = json.loads((root / "terraform.tfstate").read_text(encoding="utf-8"))
            result["parent_flag_after_removing_policy_and_applying"] = any(
                instance.get("create_before_destroy", False)
                for item in rolled_back["resources"] if item.get("name") == "parent"
                for instance in item["instances"]
            )
        destroyed = run("destroy", "-auto-approve", "-input=false", "-no-color",
                        "-var=host=Different_Host", "-var=revision=2", "-var=enable_gate=true")
        result["destroy_after_rejection_succeeded"] = destroyed.returncode == 0
        if destroyed.returncode:
            result["destroy_diagnostic"] = destroyed.stderr.strip()
            corrected = run("destroy", "-auto-approve", "-input=false", "-no-color",
                            "-var=host=Existing_Host", "-var=revision=1", "-var=enable_gate=true")
            result["destroy_with_original_inputs_succeeded"] = corrected.returncode == 0
        RESULTS.append(result)

version = json.loads(subprocess.run(
    [TERRAFORM, "version", "-json"], capture_output=True, text=True, encoding="utf-8", check=True,
).stdout)["terraform_version"]
report = {"terraform_version": version, "results": RESULTS}
observed = {item["policy"]: item for item in RESULTS}
assert observed["create-before-destroy"]["original_host_preserved"]
assert observed["create-before-destroy"]["parent_create_before_destroy"]
assert not observed["create-before-destroy"]["parent_flag_after_removing_policy_and_applying"]
assert not observed["resource-precondition"]["original_host_preserved"]
assert not observed["variable-validation"]["original_host_preserved"]
assert observed["plan-time-module"]["deferred_plan_rejected"]
assert observed["plan-time-module"]["no_applicable_deferred_plan"]
assert "Invalid for_each argument" in observed["plan-time-module"]["diagnostic"]
assert observed["plan-time-module"]["original_host_preserved"]
assert observed["plan-time-module"]["parent_revision"] == "1"
assert not observed["plan-time-module"]["parent_create_before_destroy"]
assert observed["plan-time-module"]["destroy_with_original_inputs_succeeded"]
if arguments.output:
    arguments.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
print(json.dumps({
    "terraform_version": version,
    "results": [{key: value for key, value in item.items() if "diagnostic" not in key} for item in RESULTS],
}, indent=2))
