# Passed in by ../main.tf
variable "database_name" {
  type        = string
  description = "Glue database the roles get DESCRIBE on (02-create-database/)"
}

variable "role_arns" {
  type        = map(string)
  description = "Reader role ARNs by name from lf-roles.yml (03-create-roles-and-athena/)"
}
