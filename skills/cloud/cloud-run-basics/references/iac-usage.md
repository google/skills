# Cloud Run Infrastructure as Code

Cloud Run resources can be provisioned and managed using Terraform and other IaC
tools.

## Terraform

The Google Cloud Terraform provider supports Cloud Run services, jobs, and worker pools.

### Cloud Run service example

```terraform
resource "google_cloud_run_v2_service" "default" {
  name                 = "cloudrun-service"
  location             = "europe-west1"
  deletion_protection  = false  # Set to true in production to prevent accidental deletion
  ingress              = "INGRESS_TRAFFIC_ALL"
  invoker_iam_disabled = true   # Recommended for public services (avoids allUsers IAM bindings)

  template {
    containers {
      image = "us-docker.pkg.dev/cloudrun/container/hello"
    }
  }
}
```

### Cloud Run job example

```terraform
resource "google_cloud_run_v2_job" "default" {
  name                = "cloudrun-job"
  location            = "europe-west1"
  deletion_protection = false  # Set to true in production to prevent accidental deletion

  template {
    template {
      containers {
        image = "us-docker.pkg.dev/cloudrun/container/job"
      }
    }
  }
}
```

### Cloud Run worker pool example

```terraform
resource "google_cloud_run_v2_worker_pool" "default" {
  name                = "cloudrun-workerpool"
  location            = "europe-west1"
  deletion_protection = false  # Set to true in production to prevent accidental deletion

  template {
    containers {
      image = "us-docker.pkg.dev/cloudrun/container/worker-pool:latest"
    }
  }
}
```

### Reference documentation

- [Terraform Google Provider - Cloud Run v2 Service](https://registry.terraform.io/providers/hashicorp/google/latest/docs/resources/cloud_run_v2_service)

- [Terraform Google Provider - Cloud Run v2 Job](https://registry.terraform.io/providers/hashicorp/google/latest/docs/resources/cloud_run_v2_job)
- [Terraform Google Provider - Cloud Run v2 Worker pool](https://registry.terraform.io/providers/hashicorp/google/latest/docs/resources/cloud_run_v2_worker_pool)

## YAML

Cloud Run resources can also be defined using YAML. For more information, see
[Cloud Run YAML reference](https://docs.cloud.google.com/run/docs/reference/yaml/v1.md.txt).
