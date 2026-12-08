terraform {
  required_version = ">= 1.6.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # Local state. satmuxctl sets the path at init (-backend-config=path=...) and uses one TF_DATA_DIR
  # for each relay slot, so two relays (dual mode) have separate states.
  backend "local" {}
}
