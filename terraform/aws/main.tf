locals {
  prefix = "sales/order_events"
}

resource "aws_s3_bucket" "events" {
  bucket = var.bucket_name
}

resource "aws_s3_bucket_public_access_block" "events" {
  bucket                  = aws_s3_bucket.events.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "events" {
  bucket = aws_s3_bucket.events.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# Role assumed by the Snowflake storage integration (read-only on the order-events prefix).
data "aws_iam_policy_document" "trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "AWS"
      identifiers = [var.snowflake_iam_user_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "sts:ExternalId"
      values   = [var.snowflake_external_id]
    }
  }
}

resource "aws_iam_role" "snowflake" {
  name               = var.role_name
  assume_role_policy = data.aws_iam_policy_document.trust.json
}

data "aws_iam_policy_document" "read" {
  statement {
    actions   = ["s3:GetObject", "s3:GetObjectVersion"]
    resources = ["${aws_s3_bucket.events.arn}/${local.prefix}/*"]
  }
  statement {
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.events.arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["${local.prefix}/*"]
    }
  }
}

resource "aws_iam_role_policy" "read" {
  name   = "read-order-events"
  role   = aws_iam_role.snowflake.id
  policy = data.aws_iam_policy_document.read.json
}

# Auto-refresh of the external table (creates AND removals, so deleted files leave its file list): S3 events -> Snowflake-owned SQS queue (only once its ARN is known).
resource "aws_s3_bucket_notification" "events" {
  count  = var.snowflake_sqs_arn == "" ? 0 : 1
  bucket = aws_s3_bucket.events.id
  queue {
    queue_arn     = var.snowflake_sqs_arn
    events        = ["s3:ObjectCreated:*", "s3:ObjectRemoved:*"]
    filter_prefix = "${local.prefix}/"
  }
}
