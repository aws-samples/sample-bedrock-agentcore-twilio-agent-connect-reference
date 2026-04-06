/**
 * Data Stack — DynamoDB tables and IAM policies.
 *
 * Creates the data-layer resources for the SkyOwl Airlines demo:
 *   - DynamoDB tables for reservations and flights
 *   - IAM managed policy granting DynamoDB access to the AgentCore agent role
 *
 * All resource names derive from PROJECT_NAME env var (.env).
 *
 * Deploy after `make setup-agentcore` so the agent role ARNs are in .env.
 *
 * References:
 *   - DynamoDB CDK: https://docs.aws.amazon.com/cdk/api/v2/docs/aws-cdk-lib.aws_dynamodb-readme.html
 */

import { CfnOutput, RemovalPolicy, Stack, type StackProps } from "aws-cdk-lib";
import * as dynamodb from "aws-cdk-lib/aws-dynamodb";
import * as iam from "aws-cdk-lib/aws-iam";
import { Construct } from "constructs";

export interface DataStackProps extends StackProps {
  /** Project name from .env PROJECT_NAME (e.g., "SkyOwlTac") */
  projectName: string;
  /** Voice concierge agent execution role ARN (from deployed-state.json via sync-agentcore-env) */
  voiceConciergeRoleArn?: string;
}

export class DataStack extends Stack {
  constructor(scope: Construct, id: string, props: DataStackProps) {
    super(scope, id, props);

    const { projectName } = props;

    // -----------------------------------------------------------------
    // DynamoDB — Reservations table
    // PK: confirmation_code (String). No sort key. PAY_PER_REQUEST.
    // -----------------------------------------------------------------
    const reservationsTable = new dynamodb.Table(this, "ReservationsTable", {
      tableName: `${projectName}Reservations`,
      partitionKey: {
        name: "confirmation_code",
        type: dynamodb.AttributeType.STRING,
      },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      removalPolicy: RemovalPolicy.DESTROY,
    });

    // -----------------------------------------------------------------
    // DynamoDB — Flights table
    // PK: flight_number (String). No sort key. PAY_PER_REQUEST.
    // -----------------------------------------------------------------
    const flightsTable = new dynamodb.Table(this, "FlightsTable", {
      tableName: `${projectName}Flights`,
      partitionKey: {
        name: "flight_number",
        type: dynamodb.AttributeType.STRING,
      },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      removalPolicy: RemovalPolicy.DESTROY,
    });

    // -----------------------------------------------------------------
    // IAM — DynamoDB policy for agent execution role
    //
    // The voice_concierge agent runs in AgentCore Runtime and needs
    // DynamoDB access for local_tools.py (lookup_reservation, change_seat).
    // The agent role is created by `agentcore deploy` — we import it here
    // and attach a managed policy granting table access.
    //
    // Requires: VOICE_CONCIERGE_ROLE_ARN set in .env (via `make setup-agentcore`)
    // -----------------------------------------------------------------
    if (props.voiceConciergeRoleArn) {
      const agentRole = iam.Role.fromRoleArn(
        this,
        "VoiceConciergeAgentRole",
        props.voiceConciergeRoleArn,
        { mutable: true }
      );

      const dynamoPolicy = new iam.ManagedPolicy(this, "AgentDynamoPolicy", {
        managedPolicyName: `${projectName}-agent-dynamodb-access`,
        description: `DynamoDB access for ${projectName} agents`,
        statements: [
          new iam.PolicyStatement({
            effect: iam.Effect.ALLOW,
            actions: [
              "dynamodb:GetItem",
              "dynamodb:PutItem",
              "dynamodb:UpdateItem",
              "dynamodb:Query",
            ],
            resources: [reservationsTable.tableArn, flightsTable.tableArn],
          }),
        ],
      });

      agentRole.addManagedPolicy(dynamoPolicy);
    } else {
      console.warn(
        "WARNING: VOICE_CONCIERGE_ROLE_ARN not set — skipping DynamoDB IAM policy. " +
          "Run `make setup-agentcore` first."
      );
    }

    // -----------------------------------------------------------------
    // Outputs
    // -----------------------------------------------------------------
    new CfnOutput(this, "ReservationsTableName", {
      value: reservationsTable.tableName,
      description: "DynamoDB Reservations table name",
    });

    new CfnOutput(this, "FlightsTableName", {
      value: flightsTable.tableName,
      description: "DynamoDB Flights table name",
    });
  }
}
