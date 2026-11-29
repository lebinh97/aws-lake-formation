# One workgroup per role, e.g. lf-learn-<env>-<account_id>-customer-service
# Own results folder + own query history, so roles can't read each other's results
resource "aws_athena_workgroup" "role" {
  for_each      = local.lf_roles
  name          = "${var.name_prefix}-${each.key}"
  force_destroy = true

  configuration {
    enforce_workgroup_configuration = true
    result_configuration {
      output_location = "s3://${var.bucket_name}/athena-results/${each.key}/"
    }
  }
}
