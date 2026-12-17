# A VM for the monthly pipeline run: the pipeline downloads about 2 TB of hospital files at US scale and uploads tens of GB,
# which is slow from a laptop and free and fast from a VM in the bucket's region. Off by default (nothing is created until
# `pipeline_vm_enabled` is true); turn it on for a run and off again afterwards, see docs/pipeline-vm.md.

variable "pipeline_vm_enabled" {
  description = "Create the pipeline VM (billed while it exists; the disk too)."
  type        = bool
  default     = false
}

variable "pipeline_vm_machine_type" {
  default = "e2-standard-8" # 8 vCPU, 32 GB: the build's and ingest's memory shares are set for this class of machine
}

variable "pipeline_vm_scratch_gb" {
  description = "Disk for downloads and the working data; raw files are deleted after parsing, the biggest is about 15 GB."
  default     = 400
}

variable "pipeline_vm_spot" {
  description = "Spot VMs cost about a third as much and can be stopped by Google; the pipeline resumes (downloads and parsed files are kept)."
  default     = true
}

resource "google_compute_instance" "pipeline" {
  count        = var.pipeline_vm_enabled ? 1 : 0
  name         = "pipeline"
  machine_type = var.pipeline_vm_machine_type
  zone         = "${var.region}-a"
  labels       = local.labels

  boot_disk {
    initialize_params {
      image = "debian-cloud/debian-12"
      size  = var.pipeline_vm_scratch_gb
      type  = "pd-balanced"
    }
  }

  network_interface {
    network = "default"
    # No external address: reach it with `gcloud compute ssh --tunnel-through-iap`. It still downloads through Cloud NAT if one
    # exists; without it, give it an address in the Console for the run.
    access_config {}
  }

  scheduling {
    provisioning_model          = var.pipeline_vm_spot ? "SPOT" : "STANDARD"
    preemptible                 = var.pipeline_vm_spot
    automatic_restart           = var.pipeline_vm_spot ? false : true
    instance_termination_action = var.pipeline_vm_spot ? "STOP" : null
  }

  service_account {
    email  = google_service_account.pipeline.email
    scopes = ["cloud-platform"]
  }

  # Only installs the tools: nothing runs by itself. See docs/pipeline-vm.md for the run.
  metadata_startup_script = <<-EOT
    #!/bin/bash
    set -e
    command -v git >/dev/null || (apt-get update && apt-get install -y git curl)
    command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh
  EOT

  depends_on = [google_project_service.apis]
}
