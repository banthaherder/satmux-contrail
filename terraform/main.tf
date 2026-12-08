locals {
  expires_at = timeadd(var.created_at, "${var.ttl_hours * 60}m")

  tags = {
    Project   = var.project
    Session   = var.instance_name
    CreatedAt = var.created_at
    ExpiresAt = local.expires_at
    ManagedBy = "terraform"
  }

  # Lightsail runs the launch script as root on first boot. The provider documents it as a
  # single-line script, so this line decodes the bootstrap script and the systemd unit, then
  # runs the script. The PSK is not in user data: it is installed later over SSH. The
  # per-session SSH host key is in user data, so the first SSH connection can be verified
  # (Lightsail does not publish host keys until someone uses its browser SSH client).
  user_data = join(" ", [
    "mkdir -p /var/lib/satmux-bootstrap && cd /var/lib/satmux-bootstrap &&",
    "echo '${base64gzip(file("${path.module}/../scripts/bootstrap.sh"))}' | base64 -d | gunzip > bootstrap.sh &&",
    "echo '${base64gzip(file("${path.module}/../systemd/satmux.service"))}' | base64 -d | gunzip > satmux.service &&",
    "SATMUX_HOST_KEY_B64='${base64encode(var.ssh_host_private_key)}'",
    "SATMUX_REPO='${var.satmux_repo}' SATMUX_REF='${var.satmux_ref}' SATMUX_PORT='${var.satmux_port}'",
    "bash bootstrap.sh > /var/log/satmux-bootstrap.log 2>&1",
  ])
}

# Records the Region and session name of the first apply. If a later apply uses a different
# Region or name with this state, the instance precondition stops the plan. Without this guard,
# Terraform would look for the instance in the new Region, drop it from state and orphan it.
resource "terraform_data" "session" {
  input = {
    region        = var.aws_region
    instance_name = var.instance_name
  }

  lifecycle {
    ignore_changes = [input]
  }
}

resource "aws_lightsail_key_pair" "this" {
  name       = "${var.instance_name}-key"
  public_key = var.ssh_public_key
  tags       = local.tags
}

resource "aws_lightsail_instance" "this" {
  name              = var.instance_name
  availability_zone = var.availability_zone != "" ? var.availability_zone : "${var.aws_region}a"
  blueprint_id      = var.blueprint_id
  bundle_id         = var.bundle_id
  key_pair_name     = aws_lightsail_key_pair.this.name
  user_data         = local.user_data
  tags              = local.tags

  # IPv4 only: the instance gets no IPv6 address, so no IPv6 firewall rules are needed.
  ip_address_type = "ipv4"

  # The TTL schedule must exist before the instance and stay until the instance is gone.
  depends_on = [aws_scheduler_schedule.ttl]

  lifecycle {
    # User data runs only at first boot. A later edit of bootstrap.sh must not replace a running relay
    # (Lightsail replaces an instance when user_data changes), so 'extend' and 'refresh-firewall' stay in place.
    ignore_changes = [user_data]

    precondition {
      condition     = terraform_data.session.output.region == var.aws_region && terraform_data.session.output.instance_name == var.instance_name
      error_message = "This Terraform state belongs to another session or Region. Run 'satmuxctl down' first. A Region change in place would orphan the instance."
    }
  }
}

# Replaces the Lightsail default rules (22 and 80 open to all) with exactly these two rules.
resource "aws_lightsail_instance_public_ports" "this" {
  instance_name = aws_lightsail_instance.this.name

  port_info {
    protocol  = "tcp"
    from_port = 22
    to_port   = 22
    cidrs     = var.ssh_allowed_cidrs
  }

  port_info {
    protocol  = "tcp"
    from_port = var.satmux_port
    to_port   = var.satmux_port
    cidrs     = var.allowed_cidrs
  }
}
