# Glue job (scripts/glue/load_batches.py): one batch (--BATCH_ID) -> dedup -> MERGE into Iceberg -> LOADED / FAILED
locals {
  load_tables = ["customers", "conversations", "participants", "messages"]

  # { messages = ["message_id"], ... } from the data contracts
  primary_keys = {
    for t in local.load_tables : t => [
      for c in jsondecode(file("${path.module}/../../data-contracts/${t}-data-contract.json")).columns : c.name if c.primary_key
    ]
  }

  glue_role_name = element(split("/", var.glue_role_arn), 1) # glue-worker role from 03
}

resource "aws_s3_object" "load_batches_script" {
  bucket = var.scripts_bucket_name
  key    = "glue/load_batches.py"
  source = "${path.module}/../../scripts/glue/load_batches.py"
  etag   = filemd5("${path.module}/../../scripts/glue/load_batches.py") # re-upload on change
}

resource "aws_glue_job" "load_batches" {
  name              = "${var.name_prefix}-load-batches"
  role_arn          = var.glue_role_arn
  glue_version      = "5.0"
  worker_type       = "G.1X"
  number_of_workers = 2

  command {
    script_location = "s3://${var.scripts_bucket_name}/${aws_s3_object.load_batches_script.key}"
  }

  # One run per batch (--BATCH_ID from the Lambda), one at a time so two MERGEs never hit the same table.
  # A run started while another is busy waits in the queue instead of failing.
  execution_property {
    max_concurrent_runs = 1
  }
  job_run_queuing_enabled = true

  default_arguments = {
    "--datalake-formats"      = "iceberg"
    "--enable-spark-ui"       = "true"
    "--spark-event-logs-path" = "s3://${var.logs_bucket_name}/glue/spark-events/"
    "--TempDir"               = "s3://${var.logs_bucket_name}/glue/temp/"
    "--conf" = join(" --conf ", [
      "spark.sql.extensions=org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions",
      "spark.sql.catalog.glue_catalog=org.apache.iceberg.spark.SparkCatalog",
      "spark.sql.catalog.glue_catalog.catalog-impl=org.apache.iceberg.aws.glue.GlueCatalog",
      "spark.sql.catalog.glue_catalog.io-impl=org.apache.iceberg.aws.s3.S3FileIO",
      "spark.sql.catalog.glue_catalog.warehouse=s3://${var.iceberg_bucket_name}/",
      "spark.sql.session.timeZone=UTC",
    ])
    "--DATABASE"      = var.database_name
    "--BATCHES_TABLE" = aws_dynamodb_table.batches.name
    "--PRIMARY_KEYS"  = jsonencode(local.primary_keys)
  }
}

resource "aws_iam_role_policy_attachment" "load_batches_glue" {
  role       = local.glue_role_name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSGlueServiceRole"
}

# Table access itself comes from LF (04)
resource "aws_iam_role_policy" "load_batches" {
  name = "load-batches"
  role = local.glue_role_name

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:ListBucket"]
        Resource = [var.landing_bucket_arn, "${var.landing_bucket_arn}/*"]
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:ListBucket"]
        Resource = [var.iceberg_bucket_arn, "${var.iceberg_bucket_arn}/*", var.logs_bucket_arn, "${var.logs_bucket_arn}/*"]
      },
      {
        Effect   = "Allow"
        Action   = "s3:GetObject"
        Resource = "${var.scripts_bucket_arn}/*"
      },
      {
        Effect = "Allow"
        Action = ["glue:GetDatabase", "glue:GetTable", "glue:GetTables", "glue:UpdateTable"]
        Resource = [
          "arn:aws:glue:${var.aws_region}:${var.account_id}:catalog",
          "arn:aws:glue:${var.aws_region}:${var.account_id}:database/${var.database_name}",
          "arn:aws:glue:${var.aws_region}:${var.account_id}:table/${var.database_name}/*",
        ]
      },
      {
        Effect   = "Allow"
        Action   = ["dynamodb:GetItem", "dynamodb:UpdateItem"]
        Resource = aws_dynamodb_table.batches.arn
      },
    ]
  })
}
