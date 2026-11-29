# Read by ../main.tf (passed to 03-create-roles-and-athena + 05-load-data) and ../outputs.tf (passed to the workflow)
output "bucket_name" {
  value = aws_s3_bucket.iceberg.bucket
}

output "bucket_arn" {
  value = aws_s3_bucket.iceberg.arn
}

output "landing_bucket_name" {
  value = aws_s3_bucket.landing.bucket
}

output "landing_bucket_arn" {
  value = aws_s3_bucket.landing.arn
}

output "scripts_bucket_name" {
  value = aws_s3_bucket.scripts.bucket
}

output "scripts_bucket_arn" {
  value = aws_s3_bucket.scripts.arn
}

output "logs_bucket_name" {
  value = aws_s3_bucket.logs.bucket
}

output "logs_bucket_arn" {
  value = aws_s3_bucket.logs.arn
}
