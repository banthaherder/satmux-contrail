# Credentials come from the standard AWS provider chain (AWS_PROFILE, SSO, env vars).
provider "aws" {
  region = var.aws_region
}
