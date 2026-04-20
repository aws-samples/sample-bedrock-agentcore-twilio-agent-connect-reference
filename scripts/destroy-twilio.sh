#!/usr/bin/env bash
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
# =============================================================================
# Destroy Twilio Resources
# =============================================================================
# Deletes Twilio resources created by setup-twilio-tac.sh:
#   - Conversation Configuration (Maestro)
#   - Intelligence Configuration (CI)
#   - Memory Store (Memora)
#   - API Key
#
# Deletion order matters: Maestro references CI + Memory Store,
# so it must be deleted first.
#
# After deletion, clears the auto-populated Section 4 vars in .env.
#
# Usage: make destroy-twilio
# =============================================================================

set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

info()  { echo -e "${GREEN}[INFO]${NC} $1"; }
warn()  { echo -e "${YELLOW}[WARN]${NC} $1"; }
error() { echo -e "${RED}[ERROR]${NC} $1"; }
step()  { echo -e "${CYAN}[STEP]${NC} $1"; }

# Load .env
if [ -f "$PROJECT_DIR/.env" ]; then
    set -a; source "$PROJECT_DIR/.env"; set +a
else
    error ".env not found."
    exit 1
fi

# Validate auth credentials
if [ -z "${TWILIO_TAC_ACCOUNT_SID:-}" ]; then
    error "TWILIO_TAC_ACCOUNT_SID not set in .env"
    exit 1
fi
if [ -z "${TWILIO_TAC_AUTH_TOKEN:-}" ]; then
    error "TWILIO_TAC_AUTH_TOKEN not set in .env"
    exit 1
fi

AUTH="$TWILIO_TAC_ACCOUNT_SID:$TWILIO_TAC_AUTH_TOKEN"

# Read resource IDs (may be empty if not yet created)
CONV_CONFIG_ID="${TWILIO_TAC_CONVERSATION_CONFIGURATION_ID:-}"
CI_CONFIG_ID="${TWILIO_TAC_CI_CONFIGURATION_ID:-}"
MEMORY_STORE_ID="${TWILIO_TAC_MEMORY_STORE_ID:-}"
API_KEY_SID="${TWILIO_TAC_API_KEY:-}"

# Check if there's anything to destroy
if [ -z "$CONV_CONFIG_ID" ] && [ -z "$CI_CONFIG_ID" ] && [ -z "$MEMORY_STORE_ID" ] && [ -z "$API_KEY_SID" ]; then
    info "No Twilio resources found in .env (Section 4 is empty). Nothing to destroy."
    exit 0
fi

# Confirmation prompt
echo ""
warn "This will destroy the following Twilio resources:"
[ -n "$CONV_CONFIG_ID" ]  && echo "         - Conversation Configuration (Maestro): $CONV_CONFIG_ID"
[ -n "$CI_CONFIG_ID" ]    && echo "         - Intelligence Configuration (CI):      $CI_CONFIG_ID"
[ -n "$MEMORY_STORE_ID" ] && echo "         - Memory Store (Memora):                $MEMORY_STORE_ID"
[ -n "$API_KEY_SID" ]     && echo "         - API Key:                              $API_KEY_SID"
echo ""
printf "Continue? [y/N]: "
read -r ans
if [ "$ans" != "y" ]; then
    info "Aborted."
    exit 0
fi
echo ""

# Helper: update or append a key=value in .env
update_env() {
    local key="$1"
    local value="$2"
    if grep -q "^${key}=" "$PROJECT_DIR/.env" 2>/dev/null; then
        sed -i.bak "s|^${key}=.*|${key}=${value}|" "$PROJECT_DIR/.env"
        rm -f "$PROJECT_DIR/.env.bak"
    else
        echo "${key}=${value}" >> "$PROJECT_DIR/.env"
    fi
}

# Helper: delete a Twilio resource via REST API
delete_resource() {
    local name="$1"
    local url="$2"
    local env_key="$3"

    HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" -X DELETE "$url" -u "$AUTH")
    if [ "$HTTP_CODE" -ge 200 ] && [ "$HTTP_CODE" -lt 300 ]; then
        info "Deleted $name"
        update_env "$env_key" ""
    elif [ "$HTTP_CODE" = "404" ]; then
        warn "$name not found (404) — may have been deleted already."
        update_env "$env_key" ""
    else
        error "Failed to delete $name (HTTP $HTTP_CODE)"
    fi
}

# ---------------------------------------------------------------------------
# Step 1: Delete Conversation Configuration (Maestro)
# Must be deleted first — it references CI config and Memory Store.
# ---------------------------------------------------------------------------
if [ -n "$CONV_CONFIG_ID" ]; then
    step "1/4 — Deleting Conversation Configuration (Maestro): $CONV_CONFIG_ID"
    delete_resource "Conversation Configuration" \
        "https://conversations.twilio.com/v2/ControlPlane/Configurations/$CONV_CONFIG_ID" \
        "TWILIO_TAC_CONVERSATION_CONFIGURATION_ID"
else
    step "1/4 — Conversation Configuration: not set, skipping."
fi

# ---------------------------------------------------------------------------
# Step 2: Delete Intelligence Configuration (CI)
# ---------------------------------------------------------------------------
if [ -n "$CI_CONFIG_ID" ]; then
    step "2/4 — Deleting Intelligence Configuration (CI): $CI_CONFIG_ID"
    delete_resource "Intelligence Configuration" \
        "https://intelligence.twilio.com/v3/ControlPlane/Configurations/$CI_CONFIG_ID" \
        "TWILIO_TAC_CI_CONFIGURATION_ID"
else
    step "2/4 — Intelligence Configuration: not set, skipping."
fi

# ---------------------------------------------------------------------------
# Step 3: Delete Memory Store (Memora)
# ---------------------------------------------------------------------------
if [ -n "$MEMORY_STORE_ID" ]; then
    step "3/4 — Deleting Memory Store (Memora): $MEMORY_STORE_ID"
    delete_resource "Memory Store" \
        "https://memory.twilio.com/v1/ControlPlane/Stores/$MEMORY_STORE_ID" \
        "TWILIO_TAC_MEMORY_STORE_ID"
else
    step "3/4 — Memory Store: not set, skipping."
fi

# ---------------------------------------------------------------------------
# Step 4: Delete API Key
# ---------------------------------------------------------------------------
if [ -n "$API_KEY_SID" ]; then
    step "4/4 — Deleting API Key: $API_KEY_SID"
    delete_resource "API Key" \
        "https://api.twilio.com/2010-04-01/Accounts/${TWILIO_TAC_ACCOUNT_SID}/Keys/${API_KEY_SID}.json" \
        "TWILIO_TAC_API_KEY"
    # Also clear the API token (secret is not needed for deletion but should be cleared)
    update_env "TWILIO_TAC_API_TOKEN" ""
else
    step "4/4 — API Key: not set, skipping."
fi

echo ""
info "Twilio resources destroyed."
info ".env Section 4 cleared."
echo ""
