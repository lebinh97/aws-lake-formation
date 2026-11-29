# Read by the workflow and passed to scripts/athena_ddl.py
output "glue_database_name" {
  value = module.create_database.database_name
}

output "iceberg_bucket" {
  value = module.setting_up_lf.bucket_name
}
