/**
 * Container Stack — ECR repository for TAC server Docker images.
 *
 * Creates the ECR repository used by `make deploy-image` to push Docker images
 * and by the Custom Domain Stack (ECS Fargate) to pull them.
 *
 * Deployed as part of `make deploy-image` (first run creates the repo,
 * subsequent runs skip CDK as no changes are detected).
 *
 * References:
 *   - ECR CDK: https://docs.aws.amazon.com/cdk/api/v2/docs/aws-cdk-lib.aws_ecr-readme.html
 */

import { CfnOutput, RemovalPolicy, Stack, type StackProps } from "aws-cdk-lib";
import * as ecr from "aws-cdk-lib/aws-ecr";
import { Construct } from "constructs";

export interface ContainerStackProps extends StackProps {
  /** Project name from .env PROJECT_NAME (e.g., "SkyOwlTac") */
  projectName: string;
}

export class ContainerStack extends Stack {
  /** ECR repository name — used by Custom Domain Stack and push-image.sh */
  public readonly ecrRepoName: string;

  constructor(scope: Construct, id: string, props: ContainerStackProps) {
    super(scope, id, props);

    const { projectName } = props;
    const ecrRepoName = `${projectName.toLowerCase()}-tac-server`;

    // -----------------------------------------------------------------
    // ECR Repository — for TAC server Docker images
    // -----------------------------------------------------------------
    const ecrRepo = new ecr.Repository(this, "TacServerRepo", {
      repositoryName: ecrRepoName,
      removalPolicy: RemovalPolicy.DESTROY,
      emptyOnDelete: true,
    });

    this.ecrRepoName = ecrRepo.repositoryName;

    // -----------------------------------------------------------------
    // Outputs
    // -----------------------------------------------------------------
    new CfnOutput(this, "EcrRepoUri", {
      value: ecrRepo.repositoryUri,
      description: "ECR repository URI for Docker push",
    });

    new CfnOutput(this, "EcrRepoName", {
      value: ecrRepo.repositoryName,
      description: "ECR repository name",
    });
  }
}
