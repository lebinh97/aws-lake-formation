# Terraform only reads the .tf files in this folder, so each sub folder is pulled in as a module here.
# Order: setting-up-lf -> create-database -> create-roles-and-athena -> create-and-grant-lf-tags (destroy runs in reverse)

# 1. Iceberg bucket + LF admins + register the bucket in LF
module "setting_up_lf" {
  source      = "./01-setting-up-lf"
  name_prefix = local.name_prefix
  account_id  = local.account_id
}

# 2. Glue database (the tables themselves are created by scripts/athena_ddl.py)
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
