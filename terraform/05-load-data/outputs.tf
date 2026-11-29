# Read by ../outputs.tf
output "batches_table" {
  value = aws_dynamodb_table.batches.name
}

output "glue_job" {
  value = aws_glue_job.load_batches.name
}
