"""Cancels a Agent Platform Supervised Tuning Job.

This script provides a function to cancel an ongoing SupervisedTuningJob
on Agent Platform given the project, location, and job ID.
"""

import argparse
from google import genai


def cancel_job(project: str, location: str, job_id: str) -> None:
  job_resource = f"projects/{project}/locations/{location}/tuningJobs/{job_id}"
  with genai.Client(
      enterprise=True, project=project, location=location
  ) as client:
    print(f"Cancelling job: {job_resource}")
    client.tunings.cancel(name=job_resource)
  print("Cancellation request sent.")


if __name__ == "__main__":
  parser = argparse.ArgumentParser(
      description="Cancel Vertex AI Supervised Tuning Job"
  )
  parser.add_argument("--project", required=True)
  # Must match the location the job was submitted with, which is `global` for
  # open model jobs that did not pin a region.
  parser.add_argument("--location", required=True)
  parser.add_argument("--job_id", required=True)

  args = parser.parse_args()
  cancel_job(args.project, args.location, args.job_id)
