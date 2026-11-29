# One row per (table, batch): PENDING (Lambda) -> LOADED / FAILED (Glue)
resource "aws_dynamodb_table" "batches" {
  name         = "${var.name_prefix}-batches"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "table_name"
  range_key    = "batch_id"

  attribute {
    name = "table_name"
    type = "S"
  }

  attribute {
    name = "batch_id"
    type = "S"
  }
}
