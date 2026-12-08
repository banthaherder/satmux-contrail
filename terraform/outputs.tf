output "instance_name" {
  value = aws_lightsail_instance.this.name
}

output "public_ip" {
  value = aws_lightsail_instance.this.public_ip_address
}

output "aws_region" {
  value = var.aws_region
}

output "availability_zone" {
  value = aws_lightsail_instance.this.availability_zone
}

output "satmux_port" {
  value = var.satmux_port
}

output "satmux_carriers" {
  value = var.satmux_carriers
}

output "bundle_id" {
  value = aws_lightsail_instance.this.bundle_id
}

output "blueprint_id" {
  value = aws_lightsail_instance.this.blueprint_id
}

output "ssh_user" {
  value = aws_lightsail_instance.this.username
}

output "instance_arn" {
  value = aws_lightsail_instance.this.arn
}

output "created_at" {
  value = var.created_at
}

output "expires_at" {
  value = local.expires_at
}

output "ttl_schedule" {
  value = var.enable_ttl_cleanup ? aws_scheduler_schedule.ttl[0].name : null
}
