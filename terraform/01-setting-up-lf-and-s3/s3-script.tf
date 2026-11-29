# Scripts bucket: code that jobs run (Glue script)
resource "aws_s3_bucket" "scripts" {
  bucket        = "${var.name_prefix}-scripts"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "scripts" {
  bucket                  = aws_s3_bucket.scripts.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}
