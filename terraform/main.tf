# Terraform only reads the .tf files in this folder, so each sub folder is pulled in as a module here.
# Order: setting-up-lf -> create-database -> create-roles-and-athena -> create-and-grant-lf-tags -> load-data (destroy runs in reverse)

# 1. Iceberg, landing, scripts + logs buckets, LF admins, register the Iceberg bucket in LF
module "setting_up_lf" {
  source      = "./01-setting-up-lf-and-s3"
  name_prefix = local.name_prefix
  account_id  = local.account_id
}

# 2. Glue database (the tables themselves are created by scripts/athena/athena_ddl.py)
module "create_database" {
  source      = "./02-create-database"
  name_prefix = local.name_prefix
  environment = var.environment

  depends_on = [module.setting_up_lf] # created after the LF settings, destroyed before them
}

# 3. Reader roles (IAM) + one Athena workgroup per role
module "create_roles_and_athena" {
  source        = "./03-create-roles-and-athena"
  name_prefix   = local.name_prefix
  account_id    = local.account_id
  aws_region    = var.aws_region
  bucket_name   = module.setting_up_lf.bucket_name
  bucket_arn    = module.setting_up_lf.bucket_arn
  database_name = module.create_database.database_name
}

# 4. LF-tags + LF grants that give each role its tagged tables/columns
module "create_and_grant_lf_tags" {
  source        = "./04-create-and-grant-lf-tags"
  database_name = module.create_database.database_name
  role_arns     = module.create_roles_and_athena.role_arns # waits for the roles in 3

  depends_on = [module.setting_up_lf] # tags + grants created after the LF settings, destroyed before them
}

# 5. Lambda trigger on the landing bucket + DynamoDB batch log + Glue job that MERGEs batches into Iceberg
module "load_data" {
  source              = "./05-load-data"
  name_prefix         = local.name_prefix
  account_id          = local.account_id
  aws_region          = var.aws_region
  iceberg_bucket_name = module.setting_up_lf.bucket_name
  iceberg_bucket_arn  = module.setting_up_lf.bucket_arn
  landing_bucket_name = module.setting_up_lf.landing_bucket_name
  landing_bucket_arn  = module.setting_up_lf.landing_bucket_arn
  scripts_bucket_name = module.setting_up_lf.scripts_bucket_name
  scripts_bucket_arn  = module.setting_up_lf.scripts_bucket_arn
  logs_bucket_name    = module.setting_up_lf.logs_bucket_name
  logs_bucket_arn     = module.setting_up_lf.logs_bucket_arn
  database_name       = module.create_database.database_name
  glue_role_arn       = module.create_roles_and_athena.role_arns["glue-worker"]

  depends_on = [module.create_and_grant_lf_tags] # glue-worker's LF write grants exist before the job can run
}
