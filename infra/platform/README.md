<!-- Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved. -->
<!-- SPDX-License-Identifier: MIT-0 -->

# Platform Infrastructure (CDK)

AWS CDK stacks for the SkyOwl Airlines platform.

## Stacks

| Stack | CloudFormation Name | Make Target | Resources |
|-------|-------------------|-------------|-----------|
| Data | `{PROJECT_NAME}-Data` | `deploy-application` | DynamoDB tables, IAM policy |
| Container | `{PROJECT_NAME}-Container` | `deploy-image` | ECR repository |
| Custom Domain | `{PROJECT_NAME}-CustomDomain` | `deploy-custom-domain` | ECS, ALB, Route 53, ACM |

## Files

- `bin/cdk.ts` — App entry point. Reads root `.env` via dotenv, creates stacks.
- `lib/data-stack.ts` — DynamoDB + IAM DynamoDB policy on agent execution roles
- `lib/container-stack.ts` — ECR repository for Docker images
- `lib/custom-domain-stack.ts` — ECS Fargate + ALB + Route 53 + ACM

## Usage

```bash
make deploy-application    # Deploys Data stack + seeds DynamoDB
make deploy-image          # Deploys Container stack + builds/pushes Docker
make deploy-custom-domain  # Deploys Custom Domain stack
make prod                  # Runs deploy-image + deploy-custom-domain
```

Custom Domain stack is only created when `HOSTED_ZONE_ID`, `HOSTED_ZONE_NAME`, and `TWILIO_TAC_VOICE_PUBLIC_DOMAIN` are all set in `.env`.
