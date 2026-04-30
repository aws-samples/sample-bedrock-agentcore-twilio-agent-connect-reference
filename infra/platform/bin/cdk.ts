#!/usr/bin/env node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * CDK app entry point — SkyOwl Airlines platform infrastructure.
 *
 * Reads configuration from the root .env file (via dotenv) and creates:
 *   1. {PROJECT_NAME}-Data                 — DynamoDB tables + IAM policies
 *   2. {PROJECT_NAME}-ServerCloudFront     — ECS + HTTP ALB + CloudFront + TAC server + Dashboard
 *   3. {PROJECT_NAME}-ServerCustomDomain   — ECS + HTTPS ALB + Route53 + ACM + TAC server + Dashboard
 *
 * Stacks 2 and 3 are independent and can coexist simultaneously.
 * Stack 3 is only created when domain config (HOSTED_ZONE_*, CUSTOM_DOMAIN_SUBDOMAIN) is present.
 *
 * Deployed via Makefile targets:
 *   make setup-aws           → deploys Data stack
 *   make run-cloudfront      → deploys ServerCloudFront stack
 *   make run-custom-domain   → deploys ServerCustomDomain stack
 */

import "source-map-support/register";
import * as path from "path";
import * as dotenv from "dotenv";
import * as cdk from "aws-cdk-lib";
import { DataStack } from "../lib/data-stack";
import { ServerCloudFrontStack } from "../lib/server-cloudfront-stack";
import { ServerCustomDomainStack } from "../lib/server-custom-domain-stack";

// ---------------------------------------------------------------------------
// Load .env from project root
// ---------------------------------------------------------------------------
const envPath = path.resolve(__dirname, "../../../.env");
const envConfig = dotenv.config({ path: envPath }).parsed || {};

const projectName = envConfig.PROJECT_NAME || "SkyOwlTac";
const region = envConfig.AWS_REGION || "us-east-1";
const ecrRepoName = `${projectName.toLowerCase()}-repo`;

const app = new cdk.App();
const env: cdk.Environment = {
  account: process.env.CDK_DEFAULT_ACCOUNT,
  region,
};

// ---------------------------------------------------------------------------
// Collect container environment variables
// ---------------------------------------------------------------------------

// TAC server env: all TWILIO_* + CI + Memory + runtime ARNs + memory ID
const tacServerEnv: Record<string, string> = {};
for (const [key, value] of Object.entries(envConfig)) {
  if (
    key.startsWith("TWILIO_") ||
    key.startsWith("CONVERSATION_INTELLIGENCE_") ||
    key.startsWith("MEMORY_PROFILE_") ||
    key === "AGENTCORE_RUNTIME_ARN_SUPPORT_AGENT" ||
    key === "AGENTCORE_MEMORY_ID"
  ) {
    tacServerEnv[key] = value;
  }
}

// Dashboard env: filtered subset (no auth token, no account SID)
const dashboardKeys = [
  "PROJECT_NAME",
  "TWILIO_PHONE_NUMBER",
  "TWILIO_CONVERSATION_CONFIGURATION_ID",
  "TWILIO_API_KEY",
  "TWILIO_API_SECRET",
  "DASHBOARD_PASSWORD",
  "AGENTCORE_RUNTIME_ARN_SUPPORT_AGENT",
  "LOG_LEVEL",
];
const dashboardEnv: Record<string, string> = {};
for (const key of dashboardKeys) {
  if (envConfig[key]) dashboardEnv[key] = envConfig[key];
}

// ---------------------------------------------------------------------------
// Stack 1: Data — DynamoDB tables + IAM policies for agent roles
// Deployed by: make setup-aws
// ---------------------------------------------------------------------------
new DataStack(app, `${projectName}-Data`, {
  env,
  description: `${projectName} — DynamoDB tables, IAM policies`,
  projectName,
  supportAgentRoleArn: envConfig.AGENTCORE_ROLE_ARN_SUPPORT_AGENT || undefined,
});

// ---------------------------------------------------------------------------
// Stack 2: ServerCloudFront — ECS + HTTP ALB + CloudFront
// Deployed by: make run-cloudfront
// Self-contained: one deploy creates everything including CloudFront.
// CloudFormation resolves the CF domain via Fn::GetAtt — no two-pass needed.
// ---------------------------------------------------------------------------
new ServerCloudFrontStack(app, `${projectName}-ServerCloudFront`, {
  env,
  description: `${projectName} — ECS + ALB + CloudFront + TAC server + Dashboard`,
  projectName,
  ecrRepoName,
  tacServerEnv,
  dashboardEnv,
  supportAgentRuntimeArn: envConfig.AGENTCORE_RUNTIME_ARN_SUPPORT_AGENT,
});

// ---------------------------------------------------------------------------
// Stack 3: ServerCustomDomain — ECS + HTTPS ALB + Route53 + ACM
// Deployed by: make run-custom-domain
// Only created when domain config is present in .env Section 2.
// Self-contained: one deploy creates everything.
// ---------------------------------------------------------------------------
const hostedZoneId = envConfig.HOSTED_ZONE_ID;
const hostedZoneName = envConfig.HOSTED_ZONE_NAME;
const customDomainSubdomain = envConfig.CUSTOM_DOMAIN_SUBDOMAIN;

if (hostedZoneId && hostedZoneName && customDomainSubdomain) {
  const fullDomain = `${customDomainSubdomain}.${hostedZoneName}`;

  new ServerCustomDomainStack(app, `${projectName}-ServerCustomDomain`, {
    env,
    description: `${projectName} — ECS + ALB + Route53 + ACM + TAC server + Dashboard`,
    projectName,
    ecrRepoName,
    tacServerEnv,
    dashboardEnv,
    domainName: fullDomain,
    hostedZoneId,
    hostedZoneName,
    supportAgentRuntimeArn: envConfig.AGENTCORE_RUNTIME_ARN_SUPPORT_AGENT,
  });
}
