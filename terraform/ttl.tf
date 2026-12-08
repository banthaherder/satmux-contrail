# Cloud-side expiry: an EventBridge Scheduler one-time schedule calls the Lightsail
# DeleteInstance API directly (universal target, no Lambda) at created_at + ttl_hours.
# This works when the laptop is offline. A stopped instance still costs money, so the
# schedule deletes the instance; it does not stop it.
#
# Order: these resources do not refer to the instance, and the instance depends on the
# schedule (main.tf). So Terraform creates the schedule BEFORE the instance and destroys it
# AFTER the instance. If a destroy stops halfway (for example, the plane Wi-Fi goes down),
# the safety net is still there. (In the first version the policy referred to the instance
# ARN, so a destroy deleted the schedule first. That happened on 2026-12-04.)
#
# After the schedule fires, the key pair, this role and the completed schedule stay
# (they cost nothing). 'satmuxctl down' destroys them and reconciles the state.

data "aws_caller_identity" "current" {}

data "aws_partition" "current" {}

locals {
  ttl_schedule_name = "${var.instance_name}-ttl"
  # For Scheduler, aws:SourceArn is the schedule GROUP ARN (not the schedule ARN). With the
  # schedule ARN here, CreateSchedule fails: "The execution role you provide must allow AWS
  # EventBridge Scheduler to assume the role."
  ttl_schedule_group_arn = "arn:${data.aws_partition.current.partition}:scheduler:${var.aws_region}:${data.aws_caller_identity.current.account_id}:schedule-group/default"
}

resource "aws_iam_role" "ttl" {
  count       = var.enable_ttl_cleanup ? 1 : 0
  name        = "${var.instance_name}-ttl"
  description = "EventBridge Scheduler deletes satmux relay ${var.instance_name} at its TTL."

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "scheduler.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id }
        ArnEquals    = { "aws:SourceArn" = local.ttl_schedule_group_arn }
      }
    }]
  })

  tags = local.tags
}

# The role can delete only a Lightsail instance in this Region with the tag
# Session=<this session>. Lightsail supports aws:ResourceTag on DeleteInstance (Service
# Authorization Reference). A tag condition, not the instance ARN, keeps this policy
# independent of the instance (see the order note above).
resource "aws_iam_role_policy" "ttl" {
  count = var.enable_ttl_cleanup ? 1 : 0
  name  = "delete-this-relay"
  role  = aws_iam_role.ttl[0].id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "lightsail:DeleteInstance"
      Resource  = "arn:${data.aws_partition.current.partition}:lightsail:${var.aws_region}:${data.aws_caller_identity.current.account_id}:Instance/*"
      Condition = { StringEquals = { "aws:ResourceTag/Session" = var.instance_name } }
    }]
  })
}

resource "aws_scheduler_schedule" "ttl" {
  count       = var.enable_ttl_cleanup ? 1 : 0
  name        = local.ttl_schedule_name
  group_name  = "default"
  description = "Delete satmux relay ${var.instance_name} at ${local.expires_at}"

  schedule_expression          = "at(${formatdate("YYYY-MM-DD'T'hh:mm:ss", local.expires_at)})"
  schedule_expression_timezone = "UTC"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = "arn:${data.aws_partition.current.partition}:scheduler:::aws-sdk:lightsail:deleteInstance"
    role_arn = aws_iam_role.ttl[0].arn
    # Scheduler universal targets take the API members in PascalCase (InstanceName).
    input = jsonencode({ InstanceName = var.instance_name })

    retry_policy {
      maximum_event_age_in_seconds = 86400
      maximum_retry_attempts       = 185
    }
  }

  depends_on = [aws_iam_role_policy.ttl]
}
