# Read by ../main.tf (passed to create-and-grant-lf-tags) and ../outputs.tf (passed to the workflow)
output "database_name" {
  value = aws_glue_catalog_database.main.name
}
