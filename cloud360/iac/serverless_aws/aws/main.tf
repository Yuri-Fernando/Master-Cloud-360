# Root for a REAL AWS account. Used only in the joint session, through
# `py -3.10 -B -m cloud360.aws_deploy_proof --target aws --i-authorize-real-aws ...`.
#
# Guards:
# - the account id is required and pinned with allowed_account_ids, so a wrong profile fails
#   before any change;
# - one region (us-east-1); local state in non-synced staging, removed with the stack;
# - every resource is tagged with ExpiresAt; the proof destroys the stack and then checks
#   that nothing billable is left.

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

variable "profile" {
  description = "AWS CLI profile with short-lived deploy credentials (MFA)."
  type        = string

  validation {
    condition     = can(regex("^[A-Za-z0-9_-]{1,64}$", var.profile))
    error_message = "profile must be a plain profile name."
  }
}

variable "account_id" {
  description = "The only account this root may touch."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "account_id must be 12 digits."
  }
}

variable "package_path" {
  type = string
}

variable "expires_at" {
  type = string
}

provider "aws" {
  region              = "us-east-1"
  profile             = var.profile
  allowed_account_ids = [var.account_id]
  max_retries         = 3
}

# The account's deployer role may only create IAM roles named argus-platform-* (06-identity).
module "scoring" {
  source       = "../module"
  name_prefix  = "argus-platform-cloud360"
  package_path = var.package_path
  expires_at   = var.expires_at
  tags         = { Target = "aws" }
}

output "endpoint" {
  value = module.scoring.endpoint
}

output "function_name" {
  value = module.scoring.function_name
}

output "api_id" {
  value = module.scoring.api_id
}
