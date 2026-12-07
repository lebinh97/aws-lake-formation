# Lambda (scripts/lambda/start_load.py): _receipt.json lands -> PENDING rows in DynamoDB -> start Glue
data "archive_file" "start_load" {
  type        = "zip"
  source_file = "${path.module}/../../scripts/lambda/start_load.py"
  output_path = "${path.root}/.terraform/build/start_load.zip"
}

resource "aws_lambda_function" "start_load" {
  function_name    = "${var.name_prefix}-start-load"
  role             = aws_iam_role.start_load.arn
  runtime          = "python3.12"
  handler          = "start_load.handler"
  filename         = data.archive_file.start_load.output_path
  source_code_hash = data.archive_file.start_load.output_base64sha256
  timeout          = 30

  environment {
    variables = {
      BATCHES_TABLE = aws_dynamodb_table.batches.name
      GLUE_JOB      = aws_glue_job.load_batches.name
      TABLES        = join(",", local.load_tables)
    }
  }
}

resource "aws_lambda_permission" "s3" {
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.start_load.function_name
  principal     = "s3.amazonaws.com"
  source_arn    = var.landing_bucket_arn
}

resource "aws_s3_bucket_notification" "landing" {
  bucket = var.landing_bucket_name

  lambda_function {
    lambda_function_arn = aws_lambda_function.start_load.arn
    events              = ["s3:ObjectCreated:*"]
    filter_suffix       = "_receipt.json"
  }

  depends_on = [aws_lambda_permission.s3]
}

resource "aws_iam_role" "start_load" {
  name = "${var.name_prefix}-start-load"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "start_load_logs" {
  role       = aws_iam_role.start_load.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "start_load" {
  name = "start-load"
  role = aws_iam_role.start_load.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "s3:GetObject"
        Resource = "${var.landing_bucket_arn}/*"
      },
      { # check which data files of a batch are uploaded yet
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = var.landing_bucket_arn
      },
      {
        Effect   = "Allow"
        Action   = "dynamodb:PutItem"
        Resource = aws_dynamodb_table.batches.arn
      },
      {
        Effect   = "Allow"
        Action   = "glue:StartJobRun"
        Resource = aws_glue_job.load_batches.arn
      },
    ]
  })
}
