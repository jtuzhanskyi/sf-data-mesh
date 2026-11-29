locals {
  prefix           = "sales/order_events"
  shipments_prefix = "sales/shipments"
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

# Role assumed by the Snowflake storage integration (read-only on the order-events and shipments prefixes).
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
    resources = ["${aws_s3_bucket.events.arn}/${local.prefix}/*", "${aws_s3_bucket.events.arn}/${local.shipments_prefix}/*"]
  }
  statement {
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.events.arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["${local.prefix}/*", "${local.shipments_prefix}/*"]
    }
  }
}

resource "aws_iam_role_policy" "read" {
  name   = "read-order-events"
  role   = aws_iam_role.snowflake.id
  policy = data.aws_iam_policy_document.read.json
}

# One notification resource per bucket. Snowflake uses a single account-level SQS queue for S3 auto-refresh and Snowpipe auto-ingest
# (the external table and the pipe report the same notification_channel), so two prefix-filtered configurations point at one ARN:
# - order events: external table auto-refresh (creates AND removals, so deleted files leave its file list)
# - shipments: Snowpipe auto-ingest (creates only)
# The ARN is a required variable (no default): an unset value fails the plan instead of silently removing the notification.
resource "aws_s3_bucket_notification" "events" {
  bucket = aws_s3_bucket.events.id

  queue {
    queue_arn     = var.snowflake_sqs_arn
    events        = ["s3:ObjectCreated:*", "s3:ObjectRemoved:*"]
    filter_prefix = "${local.prefix}/"
  }

  queue {
    queue_arn     = var.snowflake_sqs_arn
    events        = ["s3:ObjectCreated:*"]
    filter_prefix = "${local.shipments_prefix}/"
  }
}
