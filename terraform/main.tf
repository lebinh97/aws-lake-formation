# Terraform only reads the .tf files in this folder, so each sub folder is pulled in as a module here.
# Order: setting-up-lf -> create-tables -> create-and-grant-lf-tags (destroy runs in reverse)

# 1. Iceberg bucket + LF admins + register the bucket in LF
module "setting_up_lf" {
  source      = "./01-setting-up-lf"
  name_prefix = local.name_prefix
  account_id  = local.account_id
}

# 2. Glue database (the tables themselves are created by scripts/athena_ddl.py)
module "create_tables" {
  source      = "./02-create-tables"
  name_prefix = local.name_prefix
  environment = var.environment

  depends_on = [module.setting_up_lf] # created after the LF settings, destroyed before them
}

# 3. LF-tags, reader roles + their Athena workgroups, LF grants
module "create_and_grant_lf_tags" {
  source        = "./03-create-and-grant-lf-tags"
  name_prefix   = local.name_prefix
  account_id    = local.account_id
  aws_region    = var.aws_region
  bucket_name   = module.setting_up_lf.bucket_name
  bucket_arn    = module.setting_up_lf.bucket_arn
  database_name = module.create_tables.database_name

  depends_on = [module.setting_up_lf] # tags + grants created after the LF settings, destroyed before them
}
