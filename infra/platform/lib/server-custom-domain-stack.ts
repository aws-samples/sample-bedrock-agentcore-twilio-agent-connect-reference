// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * ServerCustomDomain Stack — Amazon ECS on Fargate + Application Load Balancer + Amazon Route 53 + ACM + TAC server + Dashboard.
 *
 * Self-contained single-stack deployment for the custom domain flow.
 * One `cdk deploy` creates everything. No CloudFront needed.
 *
 * Architecture:
 *   Twilio --wss://--> ALB (HTTPS:443, ACM cert, custom domain)
 *                        --http://--> ECS TAC server (port 8000)
 *                        --http://--> ECS Dashboard (port 8899, /dashboard*)
 *
 * Uses ApplicationLoadBalancedFargateService (L2 construct) since there's
 * no circular dependency — the domain name is known upfront from .env.
 *
 * Resources created:
 *   - ECS Fargate cluster (default VPC)
 *   - Application Load Balancer (HTTPS:443 + HTTP:80 redirect)
 *   - ACM certificate (DNS validated via Route 53)
 *   - Route 53 A record → ALB
 *   - TAC server ECS service + task definition (port 8000)
 *   - Dashboard ECS service + task definition (port 8899)
 *   - ALB listener rule: /dashboard* → dashboard (priority 10)
 *   - Security groups (ALB → TAC server, ALB → dashboard)
 *   - CloudWatch log groups
 *   - IAM task roles
 *
 * Prerequisites:
 *   - ECR repo with :tac-server and :dashboard images (created by Makefile)
 *   - Route 53 hosted zone (Section 2 of .env)
 */

import {
  CfnOutput,
  Duration,
  Names,
  RemovalPolicy,
  Stack,
  type StackProps,
} from "aws-cdk-lib";
import * as ec2 from "aws-cdk-lib/aws-ec2";
import * as ecr from "aws-cdk-lib/aws-ecr";
import * as ecs from "aws-cdk-lib/aws-ecs";
import * as ecsPatterns from "aws-cdk-lib/aws-ecs-patterns";
import * as elbv2 from "aws-cdk-lib/aws-elasticloadbalancingv2";
import * as iam from "aws-cdk-lib/aws-iam";
import * as logs from "aws-cdk-lib/aws-logs";
import * as s3 from "aws-cdk-lib/aws-s3";
import * as wafv2 from "aws-cdk-lib/aws-wafv2";
import * as acm from "aws-cdk-lib/aws-certificatemanager";
import * as route53 from "aws-cdk-lib/aws-route53";
import { Construct } from "constructs";

export interface ServerCustomDomainStackProps extends StackProps {
  projectName: string;
  ecrRepoName: string;
  tacServerEnv: Record<string, string>;
  dashboardEnv: Record<string, string>;
  domainName: string;
  hostedZoneId: string;
  hostedZoneName: string;
  /** Bedrock AgentCore Runtime ARN for the support agent (scoped IAM) */
  supportAgentRuntimeArn: string;
}

export class ServerCustomDomainStack extends Stack {
  constructor(
    scope: Construct,
    id: string,
    props: ServerCustomDomainStackProps
  ) {
    super(scope, id, props);

    const {
      projectName,
      ecrRepoName,
      tacServerEnv,
      dashboardEnv,
      domainName,
      hostedZoneId,
      hostedZoneName,
      supportAgentRuntimeArn,
    } = props;

    // -----------------------------------------------------------------
    // VPC — default VPC (reference architecture simplicity)
    // -----------------------------------------------------------------
    const vpc = ec2.Vpc.fromLookup(this, "Vpc", { isDefault: true });

    // -----------------------------------------------------------------
    // ECR Repository — created by Makefile, imported by name
    // -----------------------------------------------------------------
    const ecrRepo = ecr.Repository.fromRepositoryName(
      this,
      "EcrRepo",
      ecrRepoName
    );

    // -----------------------------------------------------------------
    // CloudWatch Log Groups — cd- prefix to avoid conflict with
    // ServerCloudFront stack when both are deployed simultaneously
    // -----------------------------------------------------------------
    const tacServerLogGroup = new logs.LogGroup(this, "TacServerLogGroup", {
      logGroupName: `/ecs/${projectName}-cd-tac-server`,
      retention: logs.RetentionDays.ONE_WEEK,
      removalPolicy: RemovalPolicy.DESTROY,
    });

    const dashboardLogGroup = new logs.LogGroup(this, "DashboardLogGroup", {
      logGroupName: `/ecs/${projectName}-cd-dashboard`,
      retention: logs.RetentionDays.ONE_WEEK,
      removalPolicy: RemovalPolicy.DESTROY,
    });

    // -----------------------------------------------------------------
    // Route 53 + ACM
    // -----------------------------------------------------------------
    const hostedZone = route53.HostedZone.fromHostedZoneAttributes(
      this,
      "HostedZone",
      {
        hostedZoneId,
        zoneName: hostedZoneName,
      }
    );

    const certificate = new acm.Certificate(this, "Certificate", {
      domainName,
      validation: acm.CertificateValidation.fromDns(hostedZone),
    });

    // -----------------------------------------------------------------
    // WAF — rate-based rule: 200 requests per 5 minutes per IP
    // Protects against abuse, bot scanning, and cost amplification attacks.
    // REGIONAL scope for ALB (vs CLOUDFRONT scope in server-cloudfront-stack).
    // -----------------------------------------------------------------
    const webAcl = new wafv2.CfnWebACL(this, "WebAcl", {
      scope: "REGIONAL",
      defaultAction: { allow: {} },
      visibilityConfig: {
        sampledRequestsEnabled: true,
        cloudWatchMetricsEnabled: true,
        metricName: `${projectName}-cd-waf`,
      },
      rules: [
        {
          name: "RateLimitPerIP",
          priority: 1,
          action: { block: {} },
          statement: {
            rateBasedStatement: {
              limit: 200,
              aggregateKeyType: "IP",
            },
          },
          visibilityConfig: {
            sampledRequestsEnabled: true,
            cloudWatchMetricsEnabled: true,
            metricName: `${projectName}-cd-rate-limit`,
          },
        },
      ],
    });

    // -----------------------------------------------------------------
    // TAC Server — ECS Fargate + HTTPS ALB via L2 pattern
    //
    // ApplicationLoadBalancedFargateService creates:
    //   ECS cluster, ALB (HTTPS:443 + HTTP:80 redirect), target group,
    //   service, task definition, security groups, Route 53 A record.
    // -----------------------------------------------------------------
    const tacService = new ecsPatterns.ApplicationLoadBalancedFargateService(
      this,
      "TacService",
      {
        vpc,
        cpu: 512,
        memoryLimitMiB: 1024,
        desiredCount: 1,
        assignPublicIp: true,
        publicLoadBalancer: true,
        serviceName: `${projectName}-cd-tac-server`,
        minHealthyPercent: 100,
        circuitBreaker: { rollback: true },
        protocol: elbv2.ApplicationProtocol.HTTPS,
        certificate,
        domainName,
        domainZone: hostedZone,
        redirectHTTP: true,
        taskImageOptions: {
          image: ecs.ContainerImage.fromEcrRepository(
            ecrRepo,
            "tac-server"
          ),
          containerPort: 8000,
          containerName: "tac-server",
          environment: {
            ...tacServerEnv,
            AWS_REGION: this.region,
            TWILIO_VOICE_PUBLIC_DOMAIN: domainName,
          },
          logDriver: ecs.LogDrivers.awsLogs({
            logGroup: tacServerLogGroup,
            streamPrefix: `${projectName}-cd-tac-server`,
          }),
        },
        healthCheckGracePeriod: Duration.seconds(120),
      }
    );

    // Health check
    tacService.targetGroup.configureHealthCheck({
      path: "/health",
      healthyHttpCodes: "200",
      interval: Duration.seconds(30),
      timeout: Duration.seconds(10),
    });

    // -----------------------------------------------------------------
    // Access Logs — S3 bucket for ALB access logs
    // -----------------------------------------------------------------
    const suffix = Names.uniqueId(this).slice(-8).toLowerCase();
    const accessLogsBucket = new s3.Bucket(this, "AccessLogsBucket", {
      bucketName: `${projectName.toLowerCase()}-access-logs-${this.account}-${suffix}`,
      encryption: s3.BucketEncryption.S3_MANAGED,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      objectOwnership: s3.ObjectOwnership.OBJECT_WRITER,
      versioned: true,
      enforceSSL: true,
      removalPolicy: RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
    });

    tacService.loadBalancer.logAccessLogs(accessLogsBucket, "alb");

    // Associate WAF with ALB
    new wafv2.CfnWebACLAssociation(this, "WebAclAssociation", {
      resourceArn: tacService.loadBalancer.loadBalancerArn,
      webAclArn: webAcl.attrArn,
    });

    // IAM: Bedrock AgentCore access
    // Security — Bedrock AgentCore Runtime IAM (Shared Responsibility):
    // Grants 5 specific invoke actions scoped to project runtime ARN pattern (least privilege).
    // AWS Responsibility: Bedrock AgentCore Runtime infrastructure, microVM isolation, presigned URL generation.
    // Customer Responsibility: IAM policy scoping, input validation, prompt injection prevention, session management.
    // For production: configure Amazon Bedrock Guardrails for content filtering and prompt attack prevention.
    tacService.taskDefinition.taskRole.addToPrincipalPolicy(
      new iam.PolicyStatement({
        effect: iam.Effect.ALLOW,
        actions: [
          "bedrock-agentcore:InvokeAgentRuntime",
          "bedrock-agentcore:InvokeAgentRuntimeCommand",
          "bedrock-agentcore:InvokeAgentRuntimeForUser",
          "bedrock-agentcore:InvokeAgentRuntimeWithWebSocketStream",
          "bedrock-agentcore:InvokeAgentRuntimeWithWebSocketStreamForUser",
        ],
        resources: [
          `arn:aws:bedrock-agentcore:${this.region}:${this.account}:runtime/${projectName}*`,
        ],
      })
    );

    // -----------------------------------------------------------------
    // Dashboard — separate ECS service behind the same ALB
    // -----------------------------------------------------------------

    // Dashboard IAM task role — scoped to project resources
    const dashboardTaskRole = new iam.Role(this, "DashboardTaskRole", {
      assumedBy: new iam.ServicePrincipal("ecs-tasks.amazonaws.com"),
    });

    dashboardTaskRole.addToPrincipalPolicy(
      new iam.PolicyStatement({
        effect: iam.Effect.ALLOW,
        actions: ["dynamodb:Scan", "dynamodb:GetItem"],
        resources: [
          `arn:aws:dynamodb:${this.region}:${this.account}:table/${projectName}Reservations`,
          `arn:aws:dynamodb:${this.region}:${this.account}:table/${projectName}Flights`,
        ],
        conditions: {
          Bool: { "aws:SecureTransport": "true" },
        },
      })
    );

    // Security — Amazon CloudWatch Logs IAM (Shared Responsibility):
    // Grants DescribeLogGroups and FilterLogEvents scoped to project log group patterns.
    // AWS Responsibility: CloudWatch Logs infrastructure, storage encryption, log delivery.
    // Customer Responsibility: Log group access policies, retention configuration, sensitive data redaction.
    dashboardTaskRole.addToPrincipalPolicy(
      new iam.PolicyStatement({
        effect: iam.Effect.ALLOW,
        actions: ["logs:DescribeLogGroups"],
        resources: [
          `arn:aws:logs:${this.region}:${this.account}:log-group:/ecs/${projectName}*`,
          `arn:aws:logs:${this.region}:${this.account}:log-group:/aws/bedrock-agentcore/*`,
        ],
      })
    );

    dashboardTaskRole.addToPrincipalPolicy(
      new iam.PolicyStatement({
        effect: iam.Effect.ALLOW,
        actions: ["logs:FilterLogEvents"],
        resources: [
          `arn:aws:logs:${this.region}:${this.account}:log-group:/ecs/${projectName}*:*`,
          `arn:aws:logs:${this.region}:${this.account}:log-group:/aws/bedrock-agentcore/runtimes/${projectName}*:*`,
        ],
      })
    );

    // Dashboard task definition
    const dashboardTaskDef = new ecs.FargateTaskDefinition(
      this,
      "DashboardTaskDef",
      {
        cpu: 512,
        memoryLimitMiB: 1024,
        taskRole: dashboardTaskRole,
      }
    );

    dashboardTaskDef.addContainer("dashboard", {
      image: ecs.ContainerImage.fromEcrRepository(ecrRepo, "dashboard"),
      containerName: "dashboard",
      portMappings: [{ containerPort: 8899 }],
      environment: {
        ...dashboardEnv,
        AWS_REGION: this.region,
        DASHBOARD_PORT: "8899",
      },
      logging: ecs.LogDrivers.awsLogs({
        logGroup: dashboardLogGroup,
        streamPrefix: "dashboard",
      }),
    });

    // Dashboard security group — ingress only from ALB SG on 8899
    const albSg = tacService.loadBalancer.connections.securityGroups[0];

    const dashboardSg = new ec2.SecurityGroup(this, "DashboardSg", {
      vpc,
      description: "Dashboard ECS - ingress only from ALB",
      allowAllOutbound: true,
    });

    dashboardSg.addIngressRule(
      albSg,
      ec2.Port.tcp(8899),
      "Allow ALB to reach dashboard on 8899"
    );

    const albSgForEgress = ec2.SecurityGroup.fromSecurityGroupId(
      this,
      "AlbSgForEgress",
      albSg.securityGroupId,
      { allowAllOutbound: false }
    );

    albSgForEgress.addEgressRule(
      dashboardSg,
      ec2.Port.tcp(8899),
      "Allow ALB to route to dashboard on 8899"
    );

    // Dashboard ECS service
    const dashboardService = new ecs.FargateService(
      this,
      "DashboardService",
      {
        cluster: tacService.cluster,
        taskDefinition: dashboardTaskDef,
        serviceName: `${projectName}-cd-dashboard`,
        desiredCount: 1,
        assignPublicIp: true,
        securityGroups: [dashboardSg],
        healthCheckGracePeriod: Duration.seconds(120),
        minHealthyPercent: 100,
        circuitBreaker: { rollback: true },
      }
    );

    // Dashboard target group + listener rule
    const dashboardTg = new elbv2.ApplicationTargetGroup(
      this,
      "DashboardTg",
      {
        vpc,
        port: 8899,
        protocol: elbv2.ApplicationProtocol.HTTP,
        targetType: elbv2.TargetType.IP,
        healthCheck: {
          path: "/dashboard/health",
          healthyHttpCodes: "200",
          interval: Duration.seconds(30),
          timeout: Duration.seconds(10),
          healthyThresholdCount: 2,
          unhealthyThresholdCount: 3,
        },
      }
    );

    dashboardService.attachToApplicationTargetGroup(dashboardTg);

    new elbv2.ApplicationListenerRule(this, "DashboardListenerRule", {
      listener: tacService.listener,
      priority: 10,
      conditions: [elbv2.ListenerCondition.pathPatterns(["/dashboard*"])],
      targetGroups: [dashboardTg],
    });

    // -----------------------------------------------------------------
    // Outputs
    // -----------------------------------------------------------------
    new CfnOutput(this, "TacServerUrl", {
      value: `https://${domainName}`,
      description: "TAC server URL",
    });

    new CfnOutput(this, "DashboardUrl", {
      value: `https://${domainName}/dashboard`,
      description: "Dashboard URL",
    });

    new CfnOutput(this, "ClusterName", {
      value: tacService.cluster.clusterName,
      description: "ECS cluster name",
    });

    new CfnOutput(this, "TacServiceName", {
      value: tacService.service.serviceName,
      description: "TAC server ECS service name",
    });

    new CfnOutput(this, "DashboardServiceName", {
      value: dashboardService.serviceName,
      description: "Dashboard ECS service name",
    });
  }
}
