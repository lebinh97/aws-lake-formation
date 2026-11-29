# Glue/Athena names can't contain "-", so "lf-learn" + "dev" -> "lf_learn_dev"
resource "aws_glue_catalog_database" "main" {
  name        = replace(var.name_prefix, "-", "_") # lf_learn_dev_903036621622 (Glue/Athena names can't have "-")
  description = "Lake Formation learning database (${var.environment})"

  # Created after the LF settings, destroyed before them: depends_on = [module.setting_up_lf] in ../main.tf
}
