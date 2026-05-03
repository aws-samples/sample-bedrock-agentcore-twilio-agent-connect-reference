#!/usr/bin/env bash
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
# =============================================================================
# Bedrock AgentCore Setup — Create Project, Deploy Agents, Sync ARNs
# =============================================================================
# Creates the Bedrock AgentCore project under infra/{PROJECT_NAME}/, adds BYO agents
# pointing to ../../agents/, adds memory, deploys to AWS, and syncs the
# deployed ARNs back to .env.
#
# Usage:
#   ./scripts/setup-agentcore.sh
#   make setup-aws

set -euo pipefail

# Ensure agentcore CLI is in PATH (installed by make setup-environment)
export PATH="$(npm config get prefix)/bin:$HOME/.npm-global/bin:$PATH"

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

# Validate required env vars (no fallback defaults — must be set in .env)
if [ -z "${PROJECT_NAME:-}" ]; then
    error "PROJECT_NAME not set in .env. Fill it in and run 'make setup' first."
    exit 1
fi
if [ -z "${AWS_REGION:-}" ]; then
    error "AWS_REGION not set in .env. Fill it in and run 'make setup' first."
    exit 1
fi

AC_DIR="$PROJECT_ROOT/infra/$PROJECT_NAME"

# Helper: inject environment variables into agentcore.json so deployed agents
# have the correct runtime config (DynamoDB table names, region, log level).
# Per agentcore-cli docs, envVars is the official mechanism for runtime env vars.
# Ref: https://github.com/aws/agentcore-cli/blob/main/docs/configuration.md
inject_env_vars() {
    python3 -c "
import json
f = '$AC_DIR/agentcore/agentcore.json'
d = json.load(open(f))
env_vars = [
    {'name': 'PROJECT_NAME', 'value': '$PROJECT_NAME'},
    {'name': 'AWS_REGION', 'value': '$AWS_REGION'},
    {'name': 'LOG_LEVEL', 'value': '${LOG_LEVEL:-INFO}'},
    {'name': 'OTEL_LOGS_EXPORTER', 'value': 'none'}
]
for runtime in d.get('runtimes', []):
    runtime['envVars'] = env_vars
json.dump(d, open(f, 'w'), indent=2)
"
    info "  Adjusted agentcore.json to inject runtime environment variables:"
    info "    PROJECT_NAME=$PROJECT_NAME"
    info "    AWS_REGION=$AWS_REGION"
    info "    LOG_LEVEL=${LOG_LEVEL:-INFO}"
}

# Re-run path: if the agentcore project already exists, update env vars and
# redeploy. This handles cases like: developer changes LOG_LEVEL in .env,
# updates agent code, or re-runs after a failed deploy. Skips the create/add
# steps since the project structure is already in place.
if [ -d "$AC_DIR/agentcore" ]; then
    info "Bedrock AgentCore project already exists at infra/$PROJECT_NAME/"
    info "Skipping create — updating environment variables and redeploying."
    info "To recreate from scratch: rm -rf infra/$PROJECT_NAME/ && make setup-aws"
    echo ""

    inject_env_vars

    # Add gateway + target if Lambda ARN available and gateway not yet configured
    LAMBDA_ARN="${AGENTCORE_GATEWAY_TOOL_ARN_LAMBDA_REFUNDS:-}"
    if [ -n "$LAMBDA_ARN" ]; then
        HAS_GATEWAY=$(python3 -c "import json; d=json.load(open('$AC_DIR/agentcore/agentcore.json')); print('yes' if d.get('agentCoreGateways') else 'no')" 2>/dev/null || echo "no")
        HAS_TARGET=$(python3 -c "
import json
d=json.load(open('$AC_DIR/agentcore/agentcore.json'))
gws = d.get('agentCoreGateways', [])
has = any(t.get('name') == 'refund-check' for gw in gws for t in gw.get('targets', []))
print('yes' if has else 'no')
" 2>/dev/null || echo "no")

        if [ "$HAS_GATEWAY" = "no" ]; then
            info "Adding AgentCore Gateway + refund-check target..."
            cd "$AC_DIR" && agentcore add gateway \
                --name gateway \
                --authorizer-type NONE \
                --runtimes support_agent
            cd "$AC_DIR" && agentcore add gateway-target \
                --name refund-check \
                --type lambda-function-arn \
                --lambda-arn "$LAMBDA_ARN" \
                --tool-schema-file "$PROJECT_ROOT/infra/gateway/refund_tool_schema.json" \
                --gateway gateway
            info "Gateway + target added."
        elif [ "$HAS_TARGET" = "no" ]; then
            info "Gateway exists but target missing. Adding refund-check target..."
            cd "$AC_DIR" && agentcore add gateway-target \
                --name refund-check \
                --type lambda-function-arn \
                --lambda-arn "$LAMBDA_ARN" \
                --tool-schema-file "$PROJECT_ROOT/infra/gateway/refund_tool_schema.json" \
                --gateway gateway
            info "Target added."
        else
            info "Gateway + target already configured (skipping)."
        fi
    fi

    # Ensure aws-targets.json is configured (may be missing from a partial first run)
    ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text --region "$AWS_REGION")
    echo "[{\"name\":\"default\",\"account\":\"${ACCOUNT_ID}\",\"region\":\"${AWS_REGION}\"}]" \
        > "$AC_DIR/agentcore/aws-targets.json"

    step "Deploying agents..."
    cd "$AC_DIR" && agentcore deploy -y
    info "Syncing ARNs to .env..."
    cd "$PROJECT_ROOT" && uv run python scripts/sync-agentcore-env.py

    echo ""
    info "Deployment status:"
    cd "$AC_DIR" && agentcore status

    echo ""
    info "Bedrock AgentCore updated. ARNs synced to .env."
    exit 0
fi

# =========================================================================
# Step 1: Create Bedrock AgentCore project
# =========================================================================
step "1/5 — Creating Bedrock AgentCore project: $PROJECT_NAME..."
cd "$PROJECT_ROOT/infra"
agentcore create --name "$PROJECT_NAME" --no-agent --skip-git --skip-python-setup --defaults || true

# Fix CDK version — agentcore-cli may generate an outdated aws-cdk-lib version
# that's incompatible with @aws/agentcore-cdk peer dependency. Update and re-install.
if [ -f "$AC_DIR/agentcore/cdk/package.json" ] && ! [ -x "$AC_DIR/agentcore/cdk/node_modules/.bin/tsc" ]; then
    info "Fixing CDK dependency version and running npm install..."
    sed -i.bak 's/"aws-cdk-lib": "\^*2\.[0-9]*\.[0-9]*"/"aws-cdk-lib": "^2.248.0"/' "$AC_DIR/agentcore/cdk/package.json" && rm -f "$AC_DIR/agentcore/cdk/package.json.bak"
    (cd "$AC_DIR/agentcore/cdk" && rm -rf node_modules && npm install --silent)
fi

echo ""

# =========================================================================
# Step 2: Add BYO agents
# =========================================================================
step "2/5 — Adding support agent (BYO)..."
cd "$AC_DIR"
agentcore add agent \
    --name "support_agent" \
    --type byo \
    --code-location "../../agents/support_agent/" \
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

ENABLE_STM="${ENABLE_AGENTCORE_MEMORY_STM:-false}"
LTM_STRATEGIES=$(echo "${AGENTCORE_MEMORY_LTM_STRATEGIES:-}" | tr -d ' ')  # strip spaces

if [ "$ENABLE_STM" = "true" ]; then
    if [ -n "$LTM_STRATEGIES" ]; then
        info "  Memory: STM + LTM ($LTM_STRATEGIES)"
        agentcore add memory --name "shared" --strategies "$LTM_STRATEGIES" --expiry 30
    else
        info "  Memory: STM only (no LTM strategies)"
        agentcore add memory --name "shared" --expiry 30
    fi
else
    info "  Memory: disabled (ENABLE_AGENTCORE_MEMORY_STM=false)"
fi

echo ""

# =========================================================================
# Step 3b: Add gateway + target (if Lambda ARN available)
# =========================================================================
LAMBDA_ARN="${AGENTCORE_GATEWAY_TOOL_ARN_LAMBDA_REFUNDS:-}"
if [ -n "$LAMBDA_ARN" ]; then
    step "3b/5 — Adding AgentCore Gateway + refund-check target..."
    agentcore add gateway \
        --name gateway \
        --authorizer-type NONE \
        --runtimes support_agent
    agentcore add gateway-target \
        --name refund-check \
        --type lambda-function-arn \
        --lambda-arn "$LAMBDA_ARN" \
        --tool-schema-file "$PROJECT_ROOT/infra/gateway/refund_tool_schema.json" \
        --gateway gateway
    info "Gateway + target added (Lambda: $LAMBDA_ARN)"
else
    info "  Gateway: skipped (AGENTCORE_GATEWAY_TOOL_ARN_LAMBDA_REFUNDS not set — deploy CDK Data stack first)"
fi

echo ""

# =========================================================================
# Step 4: Configure deployment target and runtime environment
# =========================================================================
step "4/5 — Configuring deployment target and runtime environment..."
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text --region "$AWS_REGION")

echo "[{\"name\":\"default\",\"account\":\"${ACCOUNT_ID}\",\"region\":\"${AWS_REGION}\"}]" \
    > "$AC_DIR/agentcore/aws-targets.json"

info "  AWS Account: $ACCOUNT_ID, Region: $AWS_REGION"

inject_env_vars

echo ""

# =========================================================================
# Step 5: Deploy + sync ARNs
# =========================================================================
step "5/5 — Deploying agents to Bedrock AgentCore Runtime..."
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
info "Bedrock AgentCore setup complete."
info ""
info "  Agent code:      agents/support_agent/"
info "  Bedrock AgentCore state: infra/$PROJECT_NAME/"
info ""
info "Next: make run-cloudfront (or make run-ngrok)"
