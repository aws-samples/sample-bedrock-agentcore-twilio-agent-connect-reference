#!/usr/bin/env node
/**
 * CDK app entry point — SkyOwl Airlines platform infrastructure.
 *
 * Reads configuration from the root .env file (via dotenv) and creates:
 *   1. {PROJECT_NAME}-Data          — DynamoDB tables + IAM policies
 *   2. {PROJECT_NAME}-Container     — ECR repository
 *   3. {PROJECT_NAME}-CustomDomain  — ECS + ALB + Route53 + ACM (optional)
 *
 * Stacks are deployed independently via Makefile targets:
 *   make deploy-application   → deploys Data stack
 *   make deploy-image         → deploys Container stack + builds/pushes Docker
 *   make deploy-custom-domain → deploys CustomDomain stack
 *
 * Usage:
 *   npx cdk synth                                 — preview all stacks
 *   npx cdk deploy {PROJECT_NAME}-Data            — deploy DynamoDB + IAM
 *   npx cdk deploy {PROJECT_NAME}-Container       — deploy ECR repo
 *   npx cdk deploy {PROJECT_NAME}-CustomDomain    — deploy ECS + ALB
 *   npx cdk destroy --all                         — tear down everything
 */

import "source-map-support/register";
import * as path from "path";
import * as dotenv from "dotenv";
import * as cdk from "aws-cdk-lib";
import { DataStack } from "../lib/data-stack";
import { ContainerStack } from "../lib/container-stack";
import { CustomDomainStack } from "../lib/custom-domain-stack";

// ---------------------------------------------------------------------------
// Load .env from project root (three levels up: bin/ → platform/ → infra/ → root)
// ---------------------------------------------------------------------------
const envPath = path.resolve(__dirname, "../../../.env");
const envConfig = dotenv.config({ path: envPath }).parsed || {};

const projectName = envConfig.PROJECT_NAME || "SkyOwlTac";
const region = envConfig.AWS_REGION || "us-east-1";

// Auto-detect account from CDK environment (falls back to CLI default)
const app = new cdk.App();
const env: cdk.Environment = {
  account: process.env.CDK_DEFAULT_ACCOUNT,
  region,
};

// ---------------------------------------------------------------------------
// Stack 1: Data — DynamoDB tables + IAM policies for agent roles
// Deployed by: make deploy-application
// ---------------------------------------------------------------------------
new DataStack(app, `${projectName}-Data`, {
  env,
  description: `${projectName} — DynamoDB tables, IAM policies`,
  projectName,
  voiceConciergeRoleArn: envConfig.VOICE_CONCIERGE_ROLE_ARN || undefined,
});

// ---------------------------------------------------------------------------
// Stack 2: Container — ECR repository for TAC server Docker images
// Deployed by: make deploy-image (first run)
// ---------------------------------------------------------------------------
const containerStack = new ContainerStack(app, `${projectName}-Container`, {
  env,
  description: `${projectName} — ECR repository`,
  projectName,
});

// ---------------------------------------------------------------------------
// Stack 3: Custom Domain — ECS + ALB + Route53 + ACM (optional)
// Deployed by: make deploy-custom-domain or make prod
// Only created when HOSTED_ZONE_ID and HOSTED_ZONE_NAME are set in .env.
// ---------------------------------------------------------------------------
const domainName = envConfig.TWILIO_TAC_VOICE_PUBLIC_DOMAIN;
const hostedZoneId = envConfig.HOSTED_ZONE_ID;
const hostedZoneName = envConfig.HOSTED_ZONE_NAME;
const enableCustomDomain = !!(hostedZoneId && hostedZoneName && domainName);

if (enableCustomDomain) {
  // Collect TWILIO_* and runtime ARN env vars for ECS container
  const containerEnv: Record<string, string> = {};
  for (const [key, value] of Object.entries(envConfig)) {
    if (
      key.startsWith("TWILIO_") ||
      key === "VOICE_CONCIERGE_RUNTIME_ARN" ||
      key === "AGENTCORE_MEMORY_ID"
    ) {
      containerEnv[key] = value;
    }
  }

  const customDomainStack = new CustomDomainStack(
    app,
    `${projectName}-CustomDomain`,
    {
      env,
      description: `${projectName} — ECS Fargate + ALB + Route53 + ACM`,
      projectName,
      ecrRepoName: containerStack.ecrRepoName,
      domainName,
      hostedZoneId,
      hostedZoneName,
      containerEnv,
    }
  );

  customDomainStack.addDependency(containerStack);
}
