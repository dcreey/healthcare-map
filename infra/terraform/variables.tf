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

variable "web_viewers" {
  description = "Principals allowed to open the website through `gcloud run services proxy` when web_public is false."
  type        = list(string)
  default     = ["user:dcreey@gmail.com"]
}

variable "web_public" {
  description = "Allow unauthenticated access to the website's Cloud Run URL (unlisted, not linked anywhere, but not access-controlled). Leave false normally; flip on to share a link, then back off."
  type        = bool
  default     = true # public: the CDN reads it (docs/cdn.md)
}

variable "web_image" {
  description = "Stock nginx image that serves the site bucket (mounted read-only); no custom build needed."
  type        = string
  default     = "nginx:1.30.9-alpine" # stable; keep current: nginx security releases are frequent
}

variable "billing_account" {
  description = "Billing account that pays for every project (`gcloud billing accounts list`)."
  type        = string
  default     = "018BA4-1EA1F0-CFD206"
}

variable "budget_usd" {
  description = "Monthly spend, across all projects on the billing account, that triggers alert emails."
  type        = number
  default     = 50
}

variable "custom_domain" {
  description = "Public hostname mapped to the web service, for the CDN (docs/cdn.md). Empty until the domain is verified in Search Console; then medical-costs.usefulailab.org."
  type        = string
  default     = "medical-costs.usefulailab.org"
}
