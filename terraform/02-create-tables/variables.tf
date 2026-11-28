# Passed in by ../main.tf
variable "name_prefix" {
  type        = string
  description = "lf-learn-<env>-<account_id>"
}

variable "environment" {
  type        = string
  description = "dev / prod"
}
