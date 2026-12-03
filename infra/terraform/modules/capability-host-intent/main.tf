variable "decision" {
  type = object({
    account = bool
    project = bool
  })
}

output "decision" {
  value = var.decision
}
