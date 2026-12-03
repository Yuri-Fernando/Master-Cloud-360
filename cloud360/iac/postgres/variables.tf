variable "emulator_endpoint" {
  description = "Loopback endpoint of the local AWS emulator. Required; there is no real-AWS default."
  type        = string

  validation {
    condition     = can(regex("^http://(127[.]0[.]0[.]1|localhost|localhost[.]floci[.]io):[0-9]{2,5}$", var.emulator_endpoint))
    error_message = "emulator_endpoint must be http on loopback with an explicit port (e.g. http://127.0.0.1:14566)."
  }
}

variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "name_prefix" {
  description = "Prefix for every resource name."
  type        = string
  default     = "cloud360-lab"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,30}$", var.name_prefix))
    error_message = "name_prefix must be 3-31 lowercase letters, digits or hyphens."
  }
}

variable "engine_version" {
  description = "PostgreSQL major.minor. The Flyway lab runs 16; keep both in step."
  type        = string
  default     = "16.4"

  validation {
    condition     = can(regex("^1[4-7][.][0-9]+$", var.engine_version))
    error_message = "engine_version must be PostgreSQL 14-17 as major.minor."
  }
}

variable "instance_class" {
  type    = string
  default = "db.t4g.micro"
}

variable "allocated_storage_gb" {
  type    = number
  default = 20

  validation {
    condition     = var.allocated_storage_gb >= 20 && var.allocated_storage_gb <= 100
    error_message = "allocated_storage_gb must be 20-100 for the lab profile."
  }
}

variable "backup_retention_days" {
  type    = number
  default = 7

  validation {
    condition     = var.backup_retention_days >= 1 && var.backup_retention_days <= 35
    error_message = "backups are mandatory: retention must be 1-35 days."
  }
}

variable "multi_az" {
  type    = bool
  default = false
}

variable "deletion_protection" {
  type    = bool
  default = false
}

variable "vpc_cidr" {
  type    = string
  default = "10.60.0.0/16"
}

variable "app_cidr" {
  description = "Only CIDR allowed to reach PostgreSQL (application subnet). Never 0.0.0.0/0."
  type        = string
  default     = "10.60.10.0/24"

  validation {
    condition     = var.app_cidr != "0.0.0.0/0" && can(cidrnetmask(var.app_cidr))
    error_message = "app_cidr must be a specific CIDR, never 0.0.0.0/0."
  }
}

variable "tags" {
  type    = map(string)
  default = {}
}
