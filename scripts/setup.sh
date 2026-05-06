#!/usr/bin/env bash
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
# =============================================================================
# Project Setup — Prerequisites Check, .env Validation, Dependency Install
# =============================================================================
# Validates prerequisites, checks .env has required fields, and installs
# Python dependencies.
#
# Before running:
#   cp .env.example .env
#   Edit .env and fill in required fields (Section 1)
#
# Usage:
#   ./scripts/setup.sh
#   make setup

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
ENV_FILE="$PROJECT_ROOT/.env"
ENV_EXAMPLE="$PROJECT_ROOT/.env.example"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

info()  { echo -e "${GREEN}[INFO]${NC} $1"; }
warn()  { echo -e "${YELLOW}[WARN]${NC} $1"; }
error() { echo -e "${RED}[ERROR]${NC} $1"; }
step()  { echo -e "${CYAN}[STEP]${NC} $1"; }

PREREQ_OK=true

# =========================================================================
# Step 1: Check .env exists
# =========================================================================
step "1/3 — Checking .env..."

if [ ! -f "$ENV_FILE" ]; then
    error ".env not found."
    info  "  Run: cp .env.example .env"
    info  "  Then fill in required fields (Section 1) and re-run make setup."
    exit 1
fi

info "  .env found."

# =========================================================================
# Step 2: Check prerequisites
# =========================================================================
step "2/3 — Checking prerequisites..."

# Python + uv
if command -v uv &> /dev/null; then
    info "  uv: $(uv --version)"
else
    warn "  uv not found. Installing..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
    if command -v uv &> /dev/null; then
        info "  uv installed: $(uv --version)"
    else
        error "  uv installation failed. Install manually: https://docs.astral.sh/uv/"
        PREREQ_OK=false
    fi
fi

# Node.js + npm
if command -v node &> /dev/null; then
    NODE_VER=$(node --version | sed 's/v//' | cut -d. -f1)
    if [ "$NODE_VER" -ge 18 ]; then
        info "  Node.js: $(node --version)"
    else
        error "  Node.js >= 18 required, found $(node --version)"
        PREREQ_OK=false
    fi
else
    error "  Node.js not found. Install: https://nodejs.org/"
    PREREQ_OK=false
fi

# agentcore CLI (>= 0.13.0)
# Source nvm if available (Cloud9 / nvm-based Node.js installations)
[ -s "$HOME/.nvm/nvm.sh" ] && source "$HOME/.nvm/nvm.sh" 2>/dev/null || true

if command -v agentcore &> /dev/null; then
    AC_VER=$(agentcore --version 2>/dev/null || echo "unknown")
    info "  agentcore CLI: $AC_VER"
else
    warn "  agentcore CLI not found. Installing v0.13.0..."
    if ! npm install -g @aws/agentcore@0.13.0 2>/dev/null; then
        if ! sudo npm install -g @aws/agentcore@0.13.0 2>/dev/null; then
            warn "  sudo install failed. Trying user-level install..."
            mkdir -p ~/.npm-global
            npm config set prefix ~/.npm-global
            npm install -g @aws/agentcore@0.13.0 2>/dev/null || true
            NPM_BIN="$(npm config get prefix)/bin"
            export PATH="$NPM_BIN:$PATH"
            hash -r
            # Symlink to ~/.local/bin if available (makes it persistent in PATH)
            if [ -d "$HOME/.local/bin" ]; then
                ln -sf "$NPM_BIN/agentcore" "$HOME/.local/bin/agentcore" 2>/dev/null || true
            fi
        fi
    fi

    if command -v agentcore &> /dev/null; then
        info "  agentcore CLI installed: $(agentcore --version 2>/dev/null || echo 'unknown')"
    else
        error "  agentcore CLI installation failed. Install manually: sudo npm install -g @aws/agentcore@0.13.0"
        PREREQ_OK=false
    fi
fi

# AWS CLI + credentials
if command -v aws &> /dev/null; then
    if aws sts get-caller-identity --query Account --output text &> /dev/null; then
        ACCT=$(aws sts get-caller-identity --query Account --output text)
        info "  AWS CLI: configured (account: $ACCT)"
    else
        error "  AWS CLI installed but credentials not configured. Run: aws configure"
        PREREQ_OK=false
    fi
else
    error "  AWS CLI not found. Install: https://aws.amazon.com/cli/"
    PREREQ_OK=false
fi

# Docker / Finch (optional — only needed for PROD flow)
if command -v finch &> /dev/null; then
    info "  Container runtime: finch"
elif command -v docker &> /dev/null; then
    info "  Container runtime: docker"
else
    warn "  Docker/Finch not found. Only needed for PROD flow (make run-cloudfront or make run-custom-domain)."
fi

# Git dependency access check (disabled — all dependencies from PyPI)
# If reverting to git sources in [tool.uv.sources], uncomment this block:
# GIT_URLS=$(grep -ohE 'https://github\.com/[^"]+\.git' "$PROJECT_ROOT/pyproject.toml" "$PROJECT_ROOT/uv.lock" 2>/dev/null | sort -u || true)
#
# if [ -z "$GIT_URLS" ]; then
#     info "  Dependencies: no git repos required"
# else
#     _GIT_OK=true
#     for url in $GIT_URLS; do
#         if ! GIT_TERMINAL_PROMPT=0 git ls-remote "$url" HEAD &> /dev/null; then
#             error "  No access: $url"
#             _GIT_OK=false
#         fi
#     done
#
#     if [ "$_GIT_OK" = true ]; then
#         info "  Git dependencies: accessible"
#     else
#         echo ""
#         error "  Fix: run these commands, then re-run 'make setup':"
#         echo ""
#         echo "    git config --global credential.helper store"
#         echo "    git config --global credential.usehttppath true"
#         for url in $GIT_URLS; do
#             echo "    git ls-remote $url HEAD"
#         done
#         echo ""
#         PREREQ_OK=false
#     fi
# fi
info "  Dependencies: all from PyPI (no git access required)"

if [ "$PREREQ_OK" = false ]; then
    echo ""
    error "Prerequisites check failed. Fix the issues above and re-run."
    exit 1
fi

echo ""

# =========================================================================
# Step 3: Validate required .env fields + install dependencies
# =========================================================================
step "3/3 — Validating .env and installing dependencies..."

# Load .env to check values
set -a; source "$ENV_FILE"; set +a

VALIDATION_OK=true
REQUIRED_VARS=(
    "PROJECT_NAME"
    "AWS_REGION"
    "TWILIO_ACCOUNT_SID"
    "TWILIO_AUTH_TOKEN"
    "TWILIO_PHONE_NUMBER"
)

for var in "${REQUIRED_VARS[@]}"; do
    val="${!var:-}"
    if [ -z "$val" ]; then
        error "  $var is empty in .env. Fill it in and re-run."
        VALIDATION_OK=false
    else
        info "  $var: OK"
    fi
done

# Check PROJECT_NAME length — Bedrock AgentCore runtime names are {PROJECT}_{agent_name}
# and AWS limits them to 48 characters. With "support_agent" (13 chars) + underscore,
# PROJECT_NAME must be ≤ 32 characters.
PROJECT_NAME_LEN=${#PROJECT_NAME}
if [ "$PROJECT_NAME_LEN" -gt 32 ]; then
    error "  PROJECT_NAME is $PROJECT_NAME_LEN chars (max 32). Bedrock AgentCore runtime names would exceed 48-char AWS limit."
    VALIDATION_OK=false
fi

if [[ ! "$PROJECT_NAME" =~ ^[a-zA-Z0-9]+$ ]]; then
    error "  PROJECT_NAME must contain only letters and numbers (no spaces, hyphens, or special characters)."
    VALIDATION_OK=false
fi

if [ "$VALIDATION_OK" = false ]; then
    echo ""
    error "Required .env fields are missing. Edit .env and re-run make setup."
    exit 1
fi

echo ""
info "Installing Python dependencies..."
cd "$PROJECT_ROOT"
uv sync

# =========================================================================
# Enable CloudWatch Transaction Search (AgentCore Observability prerequisite)
# One-time per account per region. Safe to re-run — no-ops if already enabled.
# Reference: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/observability-get-started.html
# =========================================================================
echo ""
info "Enabling CloudWatch Transaction Search for AgentCore Observability..."
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text 2>/dev/null || echo "")
if [ -n "$ACCOUNT_ID" ]; then
    aws logs put-resource-policy \
        --policy-name AgentCoreTransactionSearch \
        --policy-document "{
            \"Version\": \"2012-10-17\",
            \"Statement\": [{
                \"Sid\": \"TransactionSearchXRayAccess\",
                \"Effect\": \"Allow\",
                \"Principal\": {\"Service\": \"xray.amazonaws.com\"},
                \"Action\": \"logs:PutLogEvents\",
                \"Resource\": [
                    \"arn:aws:logs:${AWS_REGION}:${ACCOUNT_ID}:log-group:aws/spans:*\",
                    \"arn:aws:logs:${AWS_REGION}:${ACCOUNT_ID}:log-group:/aws/application-signals/data:*\"
                ],
                \"Condition\": {
                    \"ArnLike\": {\"aws:SourceArn\": \"arn:aws:xray:${AWS_REGION}:${ACCOUNT_ID}:*\"},
                    \"StringEquals\": {\"aws:SourceAccount\": \"${ACCOUNT_ID}\"}
                }
            }]
        }" --region "$AWS_REGION" > /dev/null 2>&1 \
        && info "  CloudWatch resource policy configured." \
        || warn "  Could not configure resource policy (may already exist or insufficient permissions)."

    aws xray update-trace-segment-destination \
        --destination CloudWatchLogs \
        --region "$AWS_REGION" > /dev/null 2>&1 \
        && info "  X-Ray trace destination set to CloudWatch Logs." \
        || warn "  Could not set trace destination (may already be configured)."
else
    warn "  Could not determine AWS account ID. Skipping Transaction Search setup."
    warn "  Run manually or enable via CloudWatch console. See: agents/README.md"
fi

echo ""
info "Setup complete."
info ""
info "  Project:  $PROJECT_NAME"
info "  Region:   $AWS_REGION"
info ""
info "Next: make setup-twilio"
