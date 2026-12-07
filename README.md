# YCOTEK Cloud Academy: demo application

Unrelated to this repo's other content (`main`, `day-*`). Hosts the live demo app for
the three-tier reference build presented at AWS User Group Nepal, Session 1.

## What this is

A small Flask app (`app.py`): writes a row to RDS Postgres on every page load, and calls
Amazon Bedrock from the application tier, over a private VPC endpoint, with no NAT
gateway in the path. Full build steps live in the hosting guide for this environment.

## The pipeline

`.github/workflows/ci.yml` runs the security gates: secret scan, SAST, dependency scan,
image scan.

Deploy (OIDC role assumption) is left out, since this account's Organization SCP blocks
`iam:CreateOpenIDConnectProvider`. Known limitation, documented in the hosting guide.
