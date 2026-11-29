# Read by ../main.tf (passed to 04-create-and-grant-lf-tags), e.g. { customer-service = "arn:aws:iam::...:role/..." }
output "role_arns" {
  value = { for k, r in aws_iam_role.lf : k => r.arn }
}
