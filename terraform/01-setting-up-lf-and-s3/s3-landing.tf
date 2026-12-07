# Landing bucket (raw files, NOT registered in LF): the ETL team drops raw parquet here, one folder per batch
#   <batch_id>/<table>.parquet + <table>.receipt.json   (x4 tables, one flat folder)
#   <batch_id>/_receipt.json      <- uploaded LAST, it's what triggers the load (05-load-data/lambda.tf)
resource "aws_s3_bucket" "landing" {
  bucket        = "${var.name_prefix}-landing"
  force_destroy = true # lets terraform destroy delete it with files inside
}

resource "aws_s3_bucket_public_access_block" "landing" {
  bucket                  = aws_s3_bucket.landing.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}
