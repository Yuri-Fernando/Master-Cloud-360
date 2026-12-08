# Root for the local Floci AWS emulator. Fail-closed: the endpoint must be loopback and the
# credentials are the emulator's placeholders, so this root can never reach a real account.

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

variable "emulator_endpoint" {
  description = "Loopback endpoint of Floci AWS. Required; there is no real-AWS default."
  type        = string

  validation {
    condition     = can(regex("^http://(127[.]0[.]0[.]1|localhost):[0-9]{2,5}$", var.emulator_endpoint))
    error_message = "emulator_endpoint must be http on loopback with an explicit port (e.g. http://127.0.0.1:14566)."
  }
}

variable "package_path" {
  type = string
}

variable "expires_at" {
  type = string
}

provider "aws" {
  region                      = "us-east-1"
  access_key                  = "test"
  secret_key                  = "test"
  skip_credentials_validation = true
  skip_requesting_account_id  = true
  skip_metadata_api_check     = true
  skip_region_validation      = true
  max_retries                 = 2

  endpoints {
    apigatewayv2 = var.emulator_endpoint
    iam          = var.emulator_endpoint
    lambda       = var.emulator_endpoint
    logs         = var.emulator_endpoint
    sts          = var.emulator_endpoint
  }
}

module "scoring" {
  source          = "../module"
  package_path    = var.package_path
  expires_at      = var.expires_at
  architecture    = "x86_64"
  timeout_seconds = 60
  tags            = { Target = "floci" }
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
