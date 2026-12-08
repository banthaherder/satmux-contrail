variable "aws_region" {
  description = "AWS Region for the relay. satmuxctl pins it for the life of a session."
  type        = string

  validation {
    condition     = can(regex("^[a-z]{2}(-gov)?-[a-z]+-[0-9]+$", var.aws_region))
    error_message = "The aws_region value must look like ap-southeast-1."
  }
}

variable "instance_name" {
  description = "Unique session name. Also names the key pair, the IAM role and the TTL schedule."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{2,50}$", var.instance_name))
    error_message = "The instance_name value must be 3-51 characters: lowercase letters, digits and hyphens."
  }
}

variable "availability_zone" {
  description = "Lightsail Availability Zone. An empty value means \"<region>a\". satmuxctl picks an available zone from the Lightsail API."
  type        = string
  default     = ""
}

variable "bundle_id" {
  description = "Lightsail bundle. Some Regions use a different ID for the same size (for example nano_3_2 in Sydney). satmuxctl maps the ID."
  type        = string
  default     = "nano_3_0"
}

variable "blueprint_id" {
  description = "Lightsail OS blueprint."
  type        = string
  default     = "ubuntu_24_04"
}

variable "satmux_port" {
  description = "TCP port for satmux carrier connections. 443 is allowed: bootstrap.sh then lets the unprivileged satmux user bind it."
  type        = number
  default     = 8444

  validation {
    condition     = var.satmux_port == 443 || (var.satmux_port >= 1024 && var.satmux_port <= 65535)
    error_message = "The satmux_port value must be 443 or in the range 1024-65535."
  }
}

variable "satmux_carriers" {
  description = "Number of client carrier connections. The server does not use it; it is an output for the client."
  type        = number
  default     = 12
}

variable "satmux_repo" {
  description = "Upstream satmux Git repository."
  type        = string
  default     = "https://github.com/Th0rgal/satmux.git"
}

variable "satmux_ref" {
  description = "Pinned upstream commit (full 40-character SHA). Use the same commit on the client."
  type        = string
  default     = "2922ebb835d0eb939ddbdfa3b5e7e0f247a0dc0c"

  validation {
    condition     = can(regex("^[0-9a-f]{40}$", var.satmux_ref))
    error_message = "The satmux_ref value must be a full 40-character commit SHA."
  }
}

variable "allowed_cidrs" {
  description = "IPv4 CIDRs that can connect to the satmux port. Inflight egress IPs can change, so the default is open. The PSK handshake protects the port."
  type        = list(string)
  default     = ["0.0.0.0/0"]

  validation {
    condition     = length(var.allowed_cidrs) > 0 && alltrue([for c in var.allowed_cidrs : can(cidrhost(c, 0))])
    error_message = "The allowed_cidrs value must be a non-empty list of IPv4 CIDRs."
  }
}

variable "ssh_allowed_cidrs" {
  description = "IPv4 CIDRs that can connect to SSH (TCP 22). satmuxctl uses the detected public IPs as /32."
  type        = list(string)

  validation {
    condition     = length(var.ssh_allowed_cidrs) > 0 && alltrue([for c in var.ssh_allowed_cidrs : can(cidrhost(c, 0))])
    error_message = "The ssh_allowed_cidrs value must be a non-empty list of IPv4 CIDRs."
  }
}

variable "ssh_public_key" {
  description = "OpenSSH public key for this session. The private key stays on the laptop."
  type        = string

  validation {
    condition     = can(regex("^(ssh-ed25519|ecdsa-sha2-nistp256|ssh-rsa) [A-Za-z0-9+/=]+", var.ssh_public_key))
    error_message = "The ssh_public_key value must be an OpenSSH public key."
  }
}

variable "ssh_host_private_key" {
  description = "Per-session SSH host key (OpenSSH ed25519 private key). Bootstrap installs it, so the client can verify the host from the first connection. It is in user data and local state; the PSK is not."
  type        = string
  sensitive   = true

  validation {
    condition     = startswith(trimspace(var.ssh_host_private_key), "-----BEGIN OPENSSH PRIVATE KEY-----")
    error_message = "The ssh_host_private_key value must be an OpenSSH private key."
  }
}

variable "ttl_hours" {
  description = "Planned session length. The cloud-side schedule deletes the instance at created_at + ttl_hours."
  type        = number
  default     = 24

  validation {
    condition     = var.ttl_hours > 0 && var.ttl_hours <= 168
    error_message = "The ttl_hours value must be more than 0 and not more than 168."
  }
}

variable "created_at" {
  description = "Session start time in RFC 3339 UTC, for example 2026-12-03T10:15:00Z. Set it once per session, so that tags and the TTL do not change on each apply."
  type        = string

  validation {
    condition     = can(timeadd(var.created_at, "0s"))
    error_message = "The created_at value must be an RFC 3339 timestamp."
  }
}

variable "enable_ttl_cleanup" {
  description = "Create an EventBridge Scheduler schedule that deletes the instance at its TTL, even if the laptop is offline."
  type        = bool
  default     = true
}

variable "project" {
  description = "Value of the Project tag. satmuxctl cleanup uses it to find stale resources."
  type        = string
  default     = "satmux-contrail"
}
