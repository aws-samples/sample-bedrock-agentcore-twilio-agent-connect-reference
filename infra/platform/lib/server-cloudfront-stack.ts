// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * ServerCloudFront Stack — Amazon ECS on Fargate + Application Load Balancer + Amazon CloudFront + TAC server + Dashboard.
 *
 * Self-contained single-stack deployment for the CloudFront flow.
 * One `cdk deploy` creates everything. No two-pass deploy needed.
 *
 * Architecture:
 *   Twilio --wss://--> CloudFront (TLS, *.cloudfront.net)
 *                        --http://--> ALB (port 80, forwarding)
 *                                       --http://--> ECS TAC server (port 8000)
 *                                       --http://--> ECS Dashboard (port 8899, /dashboard*)
 *
 * CloudFormation resolves the CloudFront domain at deploy time via Fn::GetAtt.
 * The ECS task definition references the CloudFront distribution's domain name,
 * so CloudFormation creates resources in the correct order:
 *   ALB → CloudFront → Task Definition → ECS Service
 *
 * Uses lower-level CDK constructs (not ApplicationLoadBalancedFargateService)
 * to control resource creation ordering and allow the task definition to
 * reference the CloudFront domain before the ECS service is created.
 *
 * Resources created:
 *   - Amazon ECS cluster using AWS Fargate (default VPC)
 *   - Application Load Balancer (HTTP:80, internet-facing)
 *   - CloudFront distribution (HTTPS viewer, HTTP origin on ALB:80)
 *   - TAC server ECS service + task definition (port 8000)
 *   - Dashboard ECS service + task definition (port 8899)
 *   - ALB listener rule: /dashboard* → dashboard (priority 10)
 *   - Security groups (ALB → TAC server, ALB → dashboard)
 *   - CloudWatch log groups
 *   - IAM task roles
 *
 * Prerequisites:
 *   - ECR repo with :tac-server and :dashboard images (created by Makefile)
 */

import {
  CfnOutput,
  Duration,
  Names,
  RemovalPolicy,
  Stack,
  type StackProps,
} from "aws-cdk-lib";
import * as cloudfront from "aws-cdk-lib/aws-cloudfront";
import * as origins from "aws-cdk-lib/aws-cloudfront-origins";
import * as ec2 from "aws-cdk-lib/aws-ec2";
import * as ecr from "aws-cdk-lib/aws-ecr";
import * as ecs from "aws-cdk-lib/aws-ecs";
import * as elbv2 from "aws-cdk-lib/aws-elasticloadbalancingv2";
import * as iam from "aws-cdk-lib/aws-iam";
import * as logs from "aws-cdk-lib/aws-logs";
import * as s3 from "aws-cdk-lib/aws-s3";
import * as wafv2 from "aws-cdk-lib/aws-wafv2";
import { Construct } from "constructs";

export interface ServerCloudFrontStackProps extends StackProps {
  projectName: string;
  ecrRepoName: string;
  tacServerEnv: Record<string, string>;
  dashboardEnv: Record<string, string>;
  /** Bedrock AgentCore Runtime ARN for the support agent (scoped IAM) */
  supportAgentRuntimeArn: string;
}

export class ServerCloudFrontStack extends Stack {
  constructor(
    scope: Construct,
    id: string,
    props: ServerCloudFrontStackProps
  ) {
    super(scope, id, props);

    const { projectName, ecrRepoName, tacServerEnv, dashboardEnv, supportAgentRuntimeArn } = props;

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
    // CloudWatch Log Groups
    // -----------------------------------------------------------------
    const tacServerLogGroup = new logs.LogGroup(this, "TacServerLogGroup", {
      logGroupName: `/ecs/${projectName}-tac-server`,
      retention: logs.RetentionDays.ONE_WEEK,
      removalPolicy: RemovalPolicy.DESTROY,
    });

    const dashboardLogGroup = new logs.LogGroup(this, "DashboardLogGroup", {
      logGroupName: `/ecs/${projectName}-dashboard`,
      retention: logs.RetentionDays.ONE_WEEK,
      removalPolicy: RemovalPolicy.DESTROY,
    });

    // -----------------------------------------------------------------
    // ECS Cluster
    // -----------------------------------------------------------------
    const cluster = new ecs.Cluster(this, "Cluster", {
      vpc,
      clusterName: `${projectName}-cf-cluster`,
    });

    // -----------------------------------------------------------------
    // Access Logs — S3 bucket for ALB and CloudFront access logs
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

    // -----------------------------------------------------------------
    // ALB — HTTP:80, internet-facing
    // CloudFront connects to this on port 80.
    // -----------------------------------------------------------------
    const alb = new elbv2.ApplicationLoadBalancer(this, "Alb", {
      vpc,
      internetFacing: true,
    });

    alb.logAccessLogs(accessLogsBucket, "alb");

    const listener = alb.addListener("HttpListener", {
      port: 80,
      protocol: elbv2.ApplicationProtocol.HTTP,
      open: true,
    });

    // -----------------------------------------------------------------
    // -----------------------------------------------------------------
    // WAF — rate-based rule: 200 requests per 5 minutes per IP
    // Protects against abuse, bot scanning, and cost amplification attacks.
    // -----------------------------------------------------------------
    const webAcl = new wafv2.CfnWebACL(this, "WebAcl", {
      scope: "CLOUDFRONT",
      defaultAction: { allow: {} },
      visibilityConfig: {
        sampledRequestsEnabled: true,
        cloudWatchMetricsEnabled: true,
        metricName: `${projectName}-waf`,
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
            metricName: `${projectName}-rate-limit`,
          },
        },
      ],
    });

    // CloudFront Distribution
    //
    // Created BEFORE the ECS task definition so that
    // distribution.distributionDomainName is available as a
    // CloudFormation reference (Fn::GetAtt) for the container env.
    // -----------------------------------------------------------------
    const distribution = new cloudfront.Distribution(this, "Distribution", {
      comment: `${projectName} - CloudFront (HTTPS + WSS)`,
      enableLogging: true,
      logBucket: accessLogsBucket,
      logFilePrefix: "cloudfront/",
      webAclId: webAcl.attrArn,
      defaultBehavior: {
        origin: new origins.HttpOrigin(alb.loadBalancerDnsName, {
          protocolPolicy: cloudfront.OriginProtocolPolicy.HTTP_ONLY,
        }),
        viewerProtocolPolicy:
          cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
        allowedMethods: cloudfront.AllowedMethods.ALLOW_ALL,
        cachePolicy: cloudfront.CachePolicy.CACHING_DISABLED,
        originRequestPolicy: cloudfront.OriginRequestPolicy.ALL_VIEWER,
      },
    });

    // -----------------------------------------------------------------
    // TAC Server — ECS Fargate service
    //
    // The task definition uses distribution.distributionDomainName
    // for TWILIO_VOICE_PUBLIC_DOMAIN. CloudFormation resolves this
    // at deploy time — no two-pass deploy needed.
    // -----------------------------------------------------------------

    // IAM task role
    const tacServerTaskRole = new iam.Role(this, "TacServerTaskRole", {
      assumedBy: new iam.ServicePrincipal("ecs-tasks.amazonaws.com"),
    });

    // Security — Bedrock AgentCore Runtime IAM (Shared Responsibility):
    // Grants 5 specific invoke actions scoped to project runtime ARN pattern (least privilege).
    // AWS Responsibility: Bedrock AgentCore Runtime infrastructure, microVM isolation, presigned URL generation.
    // Customer Responsibility: IAM policy scoping, input validation, prompt injection prevention, session management.
    // For production: configure Amazon Bedrock Guardrails for content filtering and prompt attack prevention.
    tacServerTaskRole.addToPrincipalPolicy(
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

    // Task definition
    const tacServerTaskDef = new ecs.FargateTaskDefinition(
      this,
      "TacServerTaskDef",
      {
        cpu: 512,
        memoryLimitMiB: 1024,
        taskRole: tacServerTaskRole,
      }
    );

    tacServerTaskDef.addContainer("tac-server", {
      image: ecs.ContainerImage.fromEcrRepository(ecrRepo, "tac-server"),
      containerName: "tac-server",
      portMappings: [{ containerPort: 8000 }],
      environment: {
        ...tacServerEnv,
        AWS_REGION: this.region,
        TWILIO_VOICE_PUBLIC_DOMAIN:
          distribution.distributionDomainName,
      },
      logging: ecs.LogDrivers.awsLogs({
        logGroup: tacServerLogGroup,
        streamPrefix: `${projectName}-tac-server`,
      }),
    });

    // TAC server target group
    const tacServerTg = new elbv2.ApplicationTargetGroup(
      this,
      "TacServerTg",
      {
        vpc,
        port: 8000,
        protocol: elbv2.ApplicationProtocol.HTTP,
        targetType: elbv2.TargetType.IP,
        healthCheck: {
          path: "/health",
          healthyHttpCodes: "200",
          interval: Duration.seconds(30),
          timeout: Duration.seconds(10),
        },
      }
    );

    // Default listener action → TAC server
    listener.addTargetGroups("TacServerDefault", {
      targetGroups: [tacServerTg],
    });

    // TAC server ECS service
    const tacServerService = new ecs.FargateService(
      this,
      "TacServerService",
      {
        cluster,
        taskDefinition: tacServerTaskDef,
        serviceName: `${projectName}-tac-server`,
        desiredCount: 1,
        assignPublicIp: true,
        healthCheckGracePeriod: Duration.seconds(120),
        minHealthyPercent: 100,
        circuitBreaker: { rollback: true },
      }
    );

    tacServerService.attachToApplicationTargetGroup(tacServerTg);

    // -----------------------------------------------------------------
    // Dashboard — ECS Fargate service behind the same ALB
    //
    // Path-based routing: /dashboard* → dashboard (priority 10)
    // Dashboard SG: ingress only from ALB SG on port 8899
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
    const dashboardSg = new ec2.SecurityGroup(this, "DashboardSg", {
      vpc,
      description: "Dashboard ECS - ingress only from ALB",
      allowAllOutbound: true,
    });

    const albSg = alb.connections.securityGroups[0];

    dashboardSg.addIngressRule(
      albSg,
      ec2.Port.tcp(8899),
      "Allow ALB to reach dashboard on 8899"
    );

    // ALB SG egress to dashboard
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

    // Dashboard target group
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

    // Dashboard listener rule: /dashboard* → dashboard target group
    new elbv2.ApplicationListenerRule(this, "DashboardListenerRule", {
      listener,
      priority: 10,
      conditions: [elbv2.ListenerCondition.pathPatterns(["/dashboard*"])],
      targetGroups: [dashboardTg],
    });

    // Dashboard ECS service
    const dashboardService = new ecs.FargateService(
      this,
      "DashboardService",
      {
        cluster,
        taskDefinition: dashboardTaskDef,
        serviceName: `${projectName}-dashboard`,
        desiredCount: 1,
        assignPublicIp: true,
        securityGroups: [dashboardSg],
        healthCheckGracePeriod: Duration.seconds(120),
        minHealthyPercent: 100,
        circuitBreaker: { rollback: true },
      }
    );

    dashboardService.attachToApplicationTargetGroup(dashboardTg);

    // -----------------------------------------------------------------
    // Outputs
    // -----------------------------------------------------------------
    new CfnOutput(this, "CloudFrontDomain", {
      value: distribution.distributionDomainName,
      description: "CloudFront domain",
    });

    new CfnOutput(this, "TwimlUrl", {
      value: `https://${distribution.distributionDomainName}/twiml`,
      description: "Twilio Voice webhook URL",
    });

    new CfnOutput(this, "DashboardUrl", {
      value: `https://${distribution.distributionDomainName}/dashboard`,
      description: "Dashboard URL",
    });

    new CfnOutput(this, "WebSocketUrl", {
      value: `wss://${distribution.distributionDomainName}/ws`,
      description: "WebSocket URL (used internally by TwiML)",
    });

    new CfnOutput(this, "ClusterName", {
      value: cluster.clusterName,
      description: "ECS cluster name",
    });

    new CfnOutput(this, "TacServiceName", {
      value: tacServerService.serviceName,
      description: "TAC server ECS service name",
    });

    new CfnOutput(this, "DashboardServiceName", {
      value: dashboardService.serviceName,
      description: "Dashboard ECS service name",
    });

    new CfnOutput(this, "AlbDnsName", {
      value: alb.loadBalancerDnsName,
      description: "ALB DNS name",
    });
  }
}
