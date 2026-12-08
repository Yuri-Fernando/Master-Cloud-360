variable "package_path" {
  description = "Deterministic zip built by cloud360.serverless_proof.package_zip()."
  type        = string
}

variable "name_prefix" {
  type    = string
  default = "cloud360-lab"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,30}$", var.name_prefix))
    error_message = "name_prefix must be 3-31 lowercase letters, digits or hyphens."
  }
}

variable "expires_at" {
  description = "UTC date (YYYY-MM-DD) after which anything still tagged must be destroyed."
  type        = string

  validation {
    condition     = can(regex("^20[0-9]{2}-[01][0-9]-[0-3][0-9]$", var.expires_at))
    error_message = "expires_at must be a date as YYYY-MM-DD."
  }
}

variable "log_retention_days" {
  type    = number
  default = 1

  validation {
    condition     = contains([1, 3], var.log_retention_days)
    error_message = "Logs are kept for 1 or 3 days only."
  }
}

variable "throttle_burst" {
  type    = number
  default = 10

  validation {
    condition     = var.throttle_burst >= 1 && var.throttle_burst <= 50
    error_message = "throttle_burst must be between 1 and 50."
  }
}

variable "throttle_rate" {
  type    = number
  default = 5

  validation {
    condition     = var.throttle_rate >= 1 && var.throttle_rate <= 20
    error_message = "throttle_rate must be between 1 and 20 requests per second."
  }
}

variable "tags" {
  type    = map(string)
  default = {}
}

variable "architecture" {
  description = "arm64 is cheaper on AWS; the local emulator runs functions as x86_64."
  type        = string
  default     = "arm64"

  validation {
    condition     = contains(["arm64", "x86_64"], var.architecture)
    error_message = "architecture must be arm64 or x86_64."
  }
}

variable "timeout_seconds" {
  description = "3 s on AWS; the emulator starts a container per call and needs longer."
  type        = number
  default     = 3

  validation {
    condition     = var.timeout_seconds >= 1 && var.timeout_seconds <= 60
    error_message = "timeout_seconds must be between 1 and 60."
  }
}
