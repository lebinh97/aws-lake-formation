# Read by the workflow and passed to scripts/athena/athena_ddl.py
output "glue_database_name" {
  value = module.create_database.database_name
}

output "iceberg_bucket" {
  value = module.setting_up_lf.bucket_name
}

# Where to upload test-data/ (see README)
output "landing_bucket" {
  value = module.setting_up_lf.landing_bucket_name
}

output "batches_table" {
  value = module.load_data.batches_table
}

output "glue_job" {
  value = module.load_data.glue_job
}
