terraform {
  required_version = ">= 1.6.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # Local state for the POC. satmuxctl keeps one session at a time in ../.state/.
  backend "local" {
    path = "../.state/terraform.tfstate"
  }
}
