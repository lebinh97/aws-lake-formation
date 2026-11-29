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

variable "iceberg_bucket_name" {
  type        = string
  description = "Iceberg bucket (01-setting-up-lf-and-s3/s3-iceberg.tf). Glue writes the tables here"
}

variable "iceberg_bucket_arn" {
  type = string
}

variable "landing_bucket_name" {
  type        = string
  description = "Landing bucket (01-setting-up-lf-and-s3/s3-landing.tf). The ETL team drops raw parquet here"
}

variable "landing_bucket_arn" {
  type = string
}

variable "scripts_bucket_name" {
  type = string
}

variable "scripts_bucket_arn" {
  type = string
}

variable "logs_bucket_name" {
  type = string
}

variable "logs_bucket_arn" {
  type = string
}

variable "glue_role_arn" {
  type        = string
  description = "glue-worker role from lf-roles.yml (03-create-roles-and-athena/), the Glue job runs as it"
}

variable "database_name" {
  type        = string
  description = "Glue database with the Iceberg tables (02-create-database/)"
}
