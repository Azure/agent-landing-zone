"""Offline proof of Terraform ordering, not deployed AzAPI behavior."""

import json
from pathlib import Path
import shutil
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def test_plan_time_inventory_protects_host_and_parent_without_lifecycle_propagation(tmp_path):
    terraform = shutil.which("terraform")
    assert terraform, "Terraform is required for native lifecycle evidence."
    foundation = (ROOT / "infra" / "terraform" / "main.foundry.tf").read_text(encoding="utf-8")
    for symbol in ("account_capability_host", "project_capability_host"):
        block = foundation.split(f'resource "azapi_resource" "{symbol}"', 1)[1].split('\nresource "', 1)[0]
        assert "create_before_destroy" not in block
        assert "module.capability_host_creation_intent" in block
        assert "precondition {" in block
    shutil.copytree(
        ROOT / "infra" / "terraform" / "modules" / "capability-host-intent",
        tmp_path / "guard",
    )
    (tmp_path / "main.tf").write_text("""
variable "revision" { type = string }
variable "host" { type = string }
variable "enable_guard" { type = bool }
resource "terraform_data" "parent" {
  input = var.revision
}
data "terraform_remote_state" "inventory" {
  count = var.enable_guard ? 1 : 0
  backend = "local"
  config = { path = "${path.module}/inventory.tfstate" }
  depends_on = [terraform_data.parent]
}
module "capability_host_creation_intent" {
  source = "./guard"
  for_each = var.enable_guard ? toset([
    data.terraform_remote_state.inventory[0].outputs.name == var.host ? "verified" : "rejected"
  ]) : toset([])
  decision = {
    account = true
    project = data.terraform_remote_state.inventory[0].outputs.name == var.host
  }
}
resource "terraform_data" "host" {
  input            = var.host
  triggers_replace = var.host
  depends_on = [module.capability_host_creation_intent]
  lifecycle {
    precondition {
      condition = var.enable_guard ? one(values(module.capability_host_creation_intent)).decision.project : true
      error_message = "Creation-only inventory rejected a host rename."
    }
  }
}
""", encoding="utf-8")
    (tmp_path / "inventory.tfstate").write_text(json.dumps({
        "version": 4, "terraform_version": "1.9.0", "serial": 1,
        "lineage": "00000000-0000-0000-0000-000000000001",
        "outputs": {"name": {"value": "Existing_Host", "type": "string"}},
        "resources": [],
    }), encoding="utf-8")

    def run(*arguments, success=True):
        result = subprocess.run(
            [terraform, f"-chdir={tmp_path}", *arguments],
            capture_output=True, text=True, timeout=60, check=False,
        )
        assert (result.returncode == 0) == success, result.stdout + result.stderr
        return result

    run("init", "-backend=false", "-input=false", "-no-color")
    run("apply", "-auto-approve", "-input=false", "-no-color",
        "-var=host=Existing_Host", "-var=revision=1", "-var=enable_guard=false")
    initial = json.loads(run("show", "-json").stdout)
    original = next(resource for resource in initial["values"]["root_module"]["resources"]
                    if resource["address"] == "terraform_data.host")["values"]
    run("plan", "-input=false", "-no-color", "-out=same-name.tfplan",
        "-var=host=Existing_Host", "-var=revision=1", "-var=enable_guard=true")
    plan = json.loads(run("show", "-json", "same-name.tfplan").stdout)
    changes = {resource["address"]: resource for resource in plan["resource_changes"]}
    assert changes["terraform_data.host"]["change"]["actions"] == ["no-op"]
    run("apply", "-input=false", "-no-color", "same-name.tfplan")
    known_mismatch = run("plan", "-input=false", "-no-color",
                         "-var=host=Different_Host", "-var=revision=1",
                         "-var=enable_guard=true", success=False)
    assert "Creation-only inventory rejected a host rename" in known_mismatch.stderr
    rejected = run("plan", "-input=false", "-no-color", "-out=rename.tfplan",
                   "-var=host=Different_Host", "-var=revision=2",
                   "-var=enable_guard=true", success=False)
    assert "Invalid for_each argument" in rejected.stderr
    if (tmp_path / "rename.tfplan").exists():
        incomplete = run("apply", "-input=false", "-no-color", "rename.tfplan", success=False)
        assert "Cannot apply incomplete plan" in incomplete.stderr
    targeted = run("plan", "-input=false", "-no-color", "-target=terraform_data.host",
                   "-var=host=Different_Host", "-var=revision=2",
                   "-var=enable_guard=true", success=False)
    assert "Invalid for_each argument" in targeted.stderr
    current = json.loads(run("show", "-json").stdout)
    retained = next(resource for resource in current["values"]["root_module"]["resources"]
                    if resource["address"] == "terraform_data.host")["values"]
    assert retained["id"] == original["id"]
    assert retained["input"] == "Existing_Host"
    parent_values = next(resource for resource in current["values"]["root_module"]["resources"]
                         if resource["address"] == "terraform_data.parent")["values"]
    assert parent_values["input"] == "1"
    state = json.loads((tmp_path / "terraform.tfstate").read_text(encoding="utf-8"))
    assert {resource["name"] for resource in state["resources"] if resource["mode"] == "managed"} == {"parent", "host"}
    assert not any(instance.get("create_before_destroy", False)
                   for resource in state["resources"] for instance in resource["instances"])
    run("destroy", "-auto-approve", "-input=false", "-no-color",
        "-var=host=Existing_Host", "-var=revision=1", "-var=enable_guard=true")
    assert not json.loads(run("show", "-json").stdout).get("values")
