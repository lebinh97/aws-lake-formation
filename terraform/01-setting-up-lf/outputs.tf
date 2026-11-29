# Read by ../main.tf (passed to 03-create-roles-and-athena) and ../outputs.tf (passed to the workflow)
output "bucket_name" {
  value = aws_s3_bucket.iceberg.bucket
}

output "bucket_arn" {
  value = aws_s3_bucket.iceberg.arn
}
