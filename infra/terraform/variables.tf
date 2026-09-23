variable "project_id" {
  description = "GCP project that holds everything."
  type        = string
  default     = "healthcare-mapping-prod"
}

variable "region" {
  description = "Region for buckets and future compute. us-central1 is close to the Chicago launch metro and among the cheapest."
  type        = string
  default     = "us-central1"
}

variable "site_public" {
  description = "Grant public read on the site bucket. Leave false until the site launches."
  type        = bool
  default     = false
}

variable "raw_retention_days" {
  description = "Days to keep raw price-file downloads. They can always be re-fetched from hospitals."
  type        = number
  default     = 30
}
