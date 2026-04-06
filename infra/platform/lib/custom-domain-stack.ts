/**
 * Custom Domain Stack — ECS Fargate + ALB + Route53 + ACM.
 *
 * Deploys the TAC server to ECS Fargate behind an ALB with HTTPS,
 * DNS via Route53, and an ACM certificate. Only deployed when
 * HOSTED_ZONE_ID and HOSTED_ZONE_NAME are set in .env.
 *
 * Prerequisite: Container Stack must be deployed first (creates ECR repo).
 * Docker image must be pushed to ECR before this stack deploys.
 *
 * All resource names derive from PROJECT_NAME env var.
 * Application env vars are read from the root .env at synth time via dotenv.
 *
 * References:
 *   - aws-ecs-patterns: https://docs.aws.amazon.com/cdk/api/v2/docs/aws-cdk-lib.aws_ecs_patterns-readme.html
 *   - ApplicationLoadBalancedFargateService: https://docs.aws.amazon.com/cdk/api/v2/docs/aws-cdk-lib.aws_ecs_patterns.ApplicationLoadBalancedFargateService.html
 */

import {
  CfnOutput,
  Duration,
  Stack,
  type StackProps,
} from "aws-cdk-lib";
import * as ec2 from "aws-cdk-lib/aws-ec2";
import * as ecr from "aws-cdk-lib/aws-ecr";
import * as ecs from "aws-cdk-lib/aws-ecs";
import * as ecsPatterns from "aws-cdk-lib/aws-ecs-patterns";
import * as iam from "aws-cdk-lib/aws-iam";
import * as acm from "aws-cdk-lib/aws-certificatemanager";
import * as route53 from "aws-cdk-lib/aws-route53";
import { Construct } from "constructs";

export interface CustomDomainStackProps extends StackProps {
  /** Project name from .env PROJECT_NAME */
  projectName: string;
  /** ECR repository name — from Container Stack */
  ecrRepoName: string;
  /** Full domain name (e.g., "tac.skyowl.adhawale.people.aws.dev") */
  domainName: string;
  /** Route53 hosted zone ID */
  hostedZoneId: string;
  /** Route53 hosted zone name (e.g., "adhawale.people.aws.dev") */
  hostedZoneName: string;
  /** Environment variables to inject into the ECS task (from .env) */
  containerEnv: Record<string, string>;
}

export class CustomDomainStack extends Stack {
  constructor(scope: Construct, id: string, props: CustomDomainStackProps) {
    super(scope, id, props);

    const { projectName, domainName } = props;

    // -----------------------------------------------------------------
    // VPC — use default VPC for simplicity
    // -----------------------------------------------------------------
    const vpc = ec2.Vpc.fromLookup(this, "DefaultVpc", {
      isDefault: true,
    });

    // -----------------------------------------------------------------
    // ECR Repository — import from Application Stack
    // -----------------------------------------------------------------
    const ecrRepo = ecr.Repository.fromRepositoryName(
      this,
      "TacServerRepo",
      props.ecrRepoName
    );

    // -----------------------------------------------------------------
    // ECS Cluster
    // -----------------------------------------------------------------
    const cluster = new ecs.Cluster(this, "TacCluster", {
      vpc,
      clusterName: `${projectName}-tac-cluster`,
    });

    // -----------------------------------------------------------------
    // Route53 Hosted Zone — lookup existing zone
    // -----------------------------------------------------------------
    const hostedZone = route53.HostedZone.fromHostedZoneAttributes(
      this,
      "HostedZone",
      {
        hostedZoneId: props.hostedZoneId,
        zoneName: props.hostedZoneName,
      }
    );

    // -----------------------------------------------------------------
    // ACM Certificate — DNS-validated via the hosted zone
    // -----------------------------------------------------------------
    const certificate = new acm.Certificate(this, "TacCert", {
      domainName,
      validation: acm.CertificateValidation.fromDns(hostedZone),
    });

    // -----------------------------------------------------------------
    // ECS Fargate Service + ALB
    //
    // ApplicationLoadBalancedFargateService creates:
    //   - ALB (internet-facing, HTTPS listener on 443)
    //   - Target group (health check on /health)
    //   - ECS Fargate service + task definition
    //   - Security groups (ALB → ECS on container port)
    //   - CloudWatch log group
    //   - Route53 A record (alias to ALB)
    // -----------------------------------------------------------------
    const service = new ecsPatterns.ApplicationLoadBalancedFargateService(
      this,
      "TacService",
      {
        cluster,
        serviceName: `${projectName}-tac-server`,
        cpu: 512,
        memoryLimitMiB: 1024,
        desiredCount: 1,
        publicLoadBalancer: true,

        // Container config — image from ECR, env vars from .env
        taskImageOptions: {
          image: ecs.ContainerImage.fromEcrRepository(ecrRepo, "latest"),
          containerPort: 8000,
          environment: {
            ...props.containerEnv,
            AWS_REGION: this.region,
          },
          logDriver: ecs.LogDrivers.awsLogs({
            streamPrefix: `${projectName}-tac-server`,
          }),
        },

        // HTTPS with ACM cert + Route53 A record
        certificate,
        domainName,
        domainZone: hostedZone,
        redirectHTTP: true,

        // Fargate needs public IP in default VPC (no NAT gateway)
        assignPublicIp: true,
      }
    );

    // ALB target group health check
    service.targetGroup.configureHealthCheck({
      path: "/health",
      healthyHttpCodes: "200",
      interval: Duration.seconds(30),
    });

    // -----------------------------------------------------------------
    // IAM — ECS task role with bedrock-agentcore:* permissions.
    // Broad scope for reference architecture simplicity. For production,
    // scope to: InvokeAgentRuntime, InvokeAgentRuntimeWithWebSocketStream.
    // -----------------------------------------------------------------
    service.taskDefinition.taskRole.addToPrincipalPolicy(
      new iam.PolicyStatement({
        effect: iam.Effect.ALLOW,
        actions: ["bedrock-agentcore:*"],
        resources: ["*"],
      })
    );

    // -----------------------------------------------------------------
    // Outputs
    // -----------------------------------------------------------------
    new CfnOutput(this, "TacServerUrl", {
      value: `https://${domainName}`,
      description: "Production TAC server URL",
    });

    new CfnOutput(this, "ClusterName", {
      value: cluster.clusterName,
      description: "ECS cluster name",
    });

    new CfnOutput(this, "ServiceName", {
      value: service.service.serviceName,
      description: "ECS service name",
    });

    new CfnOutput(this, "AlbDnsName", {
      value: service.loadBalancer.loadBalancerDnsName,
      description: "ALB DNS name",
    });
  }
}
