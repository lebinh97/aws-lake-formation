# Passed in by ../main.tf
variable "name_prefix" {
  type        = string
  description = "lf-learn-<env>-<account_id>"
}

variable "account_id" {
  type = string
}

variable "aws_region" {
  type = string
}

variable "bucket_name" {
  type        = string
  description = "Iceberg bucket (01-setting-up-lf-and-s3/s3-iceberg.tf). Athena results go under athena-results/<role>/"
}

variable "bucket_arn" {
  type = string
}

variable "database_name" {
  type        = string
  description = "Glue database the roles can query (02-create-database/)"
}
