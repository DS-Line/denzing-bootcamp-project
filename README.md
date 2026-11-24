# YCOTEK Cloud Academy — demo application

Unrelated to this repo's other content (`main`, `day-*`). Hosts the demo app for the
YCOTEK Cloud Academy AWS course's Session 2 pipeline demo.

## What this is

A small Flask app (`app.py`): writes a row to RDS Postgres on every page load, and calls
Amazon Bedrock from the application tier. Full course material lives elsewhere.

## The pipeline

`.github/workflows/ci.yml` runs the security gates Session 2 teaches: secret scan, SAST,
dependency scan, image scan.

Deploy (OIDC role assumption) is left out — this account's Organization SCP blocks
`iam:CreateOpenIDConnectProvider`. Known limitation, documented in the instructor material.
