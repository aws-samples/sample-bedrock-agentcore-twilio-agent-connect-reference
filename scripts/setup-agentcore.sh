#!/usr/bin/env bash
# =============================================================================
# AgentCore Setup — Create Project, Deploy Agents, Sync ARNs
# =============================================================================
# Creates the AgentCore project under infra/{PROJECT_NAME}/, adds BYO agents
# pointing to ../../agents/, adds memory, deploys to AWS, and syncs the
# deployed ARNs back to .env.
#
# Usage:
#   ./scripts/setup-agentcore.sh
#   make setup-agentcore

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

RED='\033[0;31m'
GREEN='\033[0;32m'
CYAN='\033[0;36m'
NC='\033[0m'

info()  { echo -e "${GREEN}[INFO]${NC} $1"; }
error() { echo -e "${RED}[ERROR]${NC} $1"; }
step()  { echo -e "${CYAN}[STEP]${NC} $1"; }

# Load .env
if [ -f "$PROJECT_ROOT/.env" ]; then
    set -a; source "$PROJECT_ROOT/.env"; set +a
else
    error ".env not found. Run 'make setup' first."
    exit 1
fi

PROJECT="${PROJECT_NAME:-SkyOwlTac}"
REGION="${AWS_REGION:-us-east-1}"
AC_DIR="$PROJECT_ROOT/infra/$PROJECT"

# Check if agentcore project already exists
if [ -d "$AC_DIR/agentcore" ]; then
    info "AgentCore project already exists at infra/$PROJECT/"
    info "Skipping create — running deploy only."
    info "To recreate: rm -rf infra/$PROJECT/ && make setup-agentcore"

    # Jump to deploy
    step "Deploying agents..."
    cd "$AC_DIR" && agentcore deploy -y
    info "Syncing ARNs to .env..."
    cd "$PROJECT_ROOT" && uv run python scripts/sync-agentcore-env.py

    info ""
    info "AgentCore updated. ARNs synced to .env."
    exit 0
fi

# =========================================================================
# Step 1: Create AgentCore project
# =========================================================================
step "1/5 — Creating AgentCore project: $PROJECT..."
cd "$PROJECT_ROOT/infra"
agentcore create --name "$PROJECT" --no-agent --skip-git --skip-python-setup --defaults

echo ""

# =========================================================================
# Step 2: Add BYO agents
# =========================================================================
step "2/5 — Adding voice concierge agent (BYO)..."
cd "$AC_DIR"
agentcore add agent \
    --name "voice_concierge" \
    --type byo \
    --code-location "../../agents/voice_concierge/" \
    --entrypoint main.py \
    --build CodeZip \
    --framework Strands \
    --language Python \
    --model-provider Bedrock

step "      Adding refund manager agent (BYO)..."
agentcore add agent \
    --name "refund_manager" \
    --type byo \
    --code-location "../../agents/refund_manager/" \
    --entrypoint main.py \
    --build CodeZip \
    --framework Strands \
    --language Python \
    --model-provider Bedrock

echo ""

# =========================================================================
# Step 3: Add memory
# =========================================================================
step "3/5 — Adding memory..."

# Read memory strategy flags from .env
ENABLE_STM="${ENABLE_AGENTCORE_MEMORY_STM:-true}"
ENABLE_LTM="${ENABLE_AGENTCORE_MEMORY_LTM:-false}"

STRATEGIES="SEMANTIC,SUMMARIZATION,USER_PREFERENCE"
if [ "$ENABLE_LTM" = "true" ]; then
    info "  Memory: STM + LTM strategies enabled"
else
    info "  Memory: STM strategies enabled (LTM disabled)"
fi

agentcore add memory \
    --name "memory" \
    --strategies "$STRATEGIES" \
    --expiry 30

echo ""

# =========================================================================
# Step 4: Auto-fill aws-targets.json
# =========================================================================
step "4/5 — Configuring deployment target..."
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text --region "$REGION")

echo "[{\"name\":\"default\",\"account\":\"${ACCOUNT_ID}\",\"region\":\"${REGION}\"}]" \
    > "$AC_DIR/agentcore/aws-targets.json"

info "  AWS Account: $ACCOUNT_ID, Region: $REGION"

echo ""

# =========================================================================
# Step 5: Deploy + sync ARNs
# =========================================================================
step "5/5 — Deploying agents to AgentCore Runtime..."
cd "$AC_DIR"
agentcore deploy -y

echo ""
info "Syncing deployed ARNs to .env..."
cd "$PROJECT_ROOT"
uv run python scripts/sync-agentcore-env.py

echo ""
info "Deployment status:"
cd "$AC_DIR" && agentcore status

echo ""
info "AgentCore setup complete."
info ""
info "  Agent code:      agents/voice_concierge/, agents/refund_manager/"
info "  AgentCore state: infra/$PROJECT/"
info ""
info "Next: make deploy-application"
