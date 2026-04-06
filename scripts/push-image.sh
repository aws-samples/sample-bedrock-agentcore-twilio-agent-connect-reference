#!/usr/bin/env bash
# =============================================================================
# Push TAC Server Docker Image to ECR and Update ECS
# =============================================================================
# Builds the Docker image, pushes to ECR, and forces ECS to pull the new image.
# Use this for incremental Docker updates without redeploying CDK.
#
# All resource names derived from PROJECT_NAME in .env.
#
# Usage:
#   ./scripts/push-image.sh
#   (called by `make deploy-image`)
#
# Prerequisites:
#   - Docker (or finch) installed
#   - wheels/ directory exists (run scripts/build-wheels.sh)
#   - requirements.txt exists (run uv export)
#   - Container Stack deployed (ECR repo exists)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# Load .env
if [ -f "$PROJECT_ROOT/.env" ]; then
    set -a; source "$PROJECT_ROOT/.env"; set +a
else
    echo "[ERROR] .env not found. Run 'make setup' first."
    exit 1
fi

PROJECT="${PROJECT_NAME:-SkyOwlTac}"
REGION="${AWS_REGION:-us-east-1}"
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text --region "$REGION")

# Derive resource names from PROJECT_NAME (must match CDK stack names)
ECR_REPO="${PROJECT,,}-tac-server"          # lowercase
CLUSTER_NAME="${PROJECT}-tac-cluster"
SERVICE_NAME="${PROJECT}-tac-server"
ECR_URI="${ACCOUNT_ID}.dkr.ecr.${REGION}.amazonaws.com/${ECR_REPO}"

# Check prerequisites
if [ ! -d "$PROJECT_ROOT/wheels" ] || [ -z "$(ls "$PROJECT_ROOT/wheels"/*.whl 2>/dev/null)" ]; then
    echo "[ERROR] wheels/ directory is empty. Run 'scripts/build-wheels.sh' first."
    exit 1
fi
if [ ! -f "$PROJECT_ROOT/requirements.txt" ]; then
    echo "[ERROR] requirements.txt not found. Run 'uv export --no-hashes --no-emit-project > requirements.txt' first."
    exit 1
fi

# Detect container runtime
if command -v finch &> /dev/null; then
    CMD="finch"
elif command -v docker &> /dev/null; then
    CMD="docker"
else
    echo "[ERROR] Neither finch nor docker found."
    exit 1
fi

echo "[1/4] Building Docker image (linux/amd64)..."
echo "       Runtime: $CMD"
$CMD build --platform linux/amd64 -t "${ECR_REPO}:latest" \
    -f "$PROJECT_ROOT/tac_server/Dockerfile" \
    "$PROJECT_ROOT"

echo ""
echo "[2/4] Authenticating to ECR..."
aws ecr get-login-password --region "$REGION" \
    | $CMD login --username AWS --password-stdin "${ACCOUNT_ID}.dkr.ecr.${REGION}.amazonaws.com"

echo ""
echo "[3/4] Pushing image to ECR..."
$CMD tag "${ECR_REPO}:latest" "${ECR_URI}:latest"
$CMD push "${ECR_URI}:latest"

echo ""
echo "[4/4] Updating ECS service..."
# Only update ECS if the Custom Domain stack is deployed
if aws ecs describe-services --cluster "$CLUSTER_NAME" --services "$SERVICE_NAME" \
    --region "$REGION" --query 'services[?status==`ACTIVE`].serviceName' \
    --output text 2>/dev/null | grep -q "$SERVICE_NAME"; then

    aws ecs update-service \
        --cluster "$CLUSTER_NAME" \
        --service "$SERVICE_NAME" \
        --force-new-deployment \
        --region "$REGION" \
        --no-cli-pager > /dev/null

    echo "       ECS redeployment triggered."
else
    echo "       ECS service not found — skipping force-deploy."
    echo "       Image pushed to ECR. Deploy ECS with: make deploy-custom-domain"
fi

echo ""
echo "[INFO] Done. Image: ${ECR_URI}:latest"
