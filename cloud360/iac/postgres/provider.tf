# Fail-closed provider: this module only talks to a loopback emulator (Floci AWS).
# There is no null/real-AWS fallback; the endpoint variable rejects anything else and
# the credentials are the emulator's fixed placeholders. A real-account plan needs a
# separate, explicitly authorised root module.
provider "aws" {
  region                      = var.aws_region
  access_key                  = "test"
  secret_key                  = "test"
  skip_credentials_validation = true
  skip_requesting_account_id  = true
  skip_metadata_api_check     = true
  skip_region_validation      = true
  max_retries                 = 2

  endpoints {
    ec2            = var.emulator_endpoint
    rds            = var.emulator_endpoint
    secretsmanager = var.emulator_endpoint
    sts            = var.emulator_endpoint
    iam            = var.emulator_endpoint
    cloudwatch     = var.emulator_endpoint
  }

  default_tags {
    tags = local.tags
  }
}
