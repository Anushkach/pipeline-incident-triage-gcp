# Sensitive Data Protection: what counts as personal data and how it is replaced.
resource "google_data_loss_prevention_inspect_template" "pii" {
  parent       = "projects/${var.project_id}/locations/global"
  display_name = "pit-incident-pii"
  depends_on   = [google_project_service.api]

  inspect_config {
    min_likelihood = "POSSIBLE"
    dynamic "info_types" {
      for_each = ["PERSON_NAME", "EMAIL_ADDRESS", "PHONE_NUMBER", "IP_ADDRESS", "AUTH_TOKEN", "GCP_CREDENTIALS", "GCP_API_KEY", "PASSWORD"]
      content {
        name = info_types.value
      }
    }
    custom_info_types {
      info_type {
        name = "EMPLOYEE_ID"
      }
      likelihood = "VERY_LIKELY"
      regex {
        pattern = "EMP-?[0-9]{4,6}"
      }
    }
  }
}

resource "google_data_loss_prevention_deidentify_template" "pii" {
  parent       = "projects/${var.project_id}/locations/global"
  display_name = "pit-incident-pii"
  depends_on   = [google_project_service.api]

  deidentify_config {
    info_type_transformations {
      transformations {
        primitive_transformation {
          replace_with_info_type_config = true
        }
      }
    }
  }
}

# Model Armor: screens the prompt for injection and the reply for unsafe content.
resource "google_model_armor_template" "guard" {
  location    = var.region
  template_id = "pit-guard-${local.suffix}"
  labels      = var.labels
  depends_on  = [google_project_service.api]

  filter_config {
    rai_settings {
      dynamic "rai_filters" {
        for_each = ["HATE_SPEECH", "HARASSMENT", "DANGEROUS", "SEXUALLY_EXPLICIT"]
        content {
          filter_type      = rai_filters.value
          confidence_level = "MEDIUM_AND_ABOVE"
        }
      }
    }
    pi_and_jailbreak_filter_settings {
      filter_enforcement = "ENABLED"
      confidence_level   = "MEDIUM_AND_ABOVE"
    }
    malicious_uri_filter_settings {
      filter_enforcement = "ENABLED"
    }
  }
}
