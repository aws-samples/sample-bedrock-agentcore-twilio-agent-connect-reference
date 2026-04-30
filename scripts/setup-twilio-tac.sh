#!/usr/bin/env bash
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
# =============================================================================
# Twilio TAC Resource Setup — API Key, Memory, Intelligence, Orchestrator
# =============================================================================
# Creates all Twilio resources via API:
#   1. Twilio API Key (for Conversation Memory runtime auth — TAC SDK needs SK... key)
#   2. Memory Store (async creation — polls statusUrl for completion)
#   3. Intelligence Configuration (CI — sentiment + summary)
#   4. Conversation Configuration (Orchestrator — links Memory + CI, async creation)
#
# Profile creation is skipped — profiles are auto-created on first call
# when Conversation Memory identifies the caller by phone number.
#
# Idempotent: skips creation if the resource ID is already set in .env.
# Resumable: writes each resource ID to .env immediately after creation.
#
# On success, auto-updates .env with:
#   TWILIO_API_KEY, TWILIO_API_SECRET
#   MEMORY_STORE_ID
#   CONVERSATION_INTELLIGENCE_CONFIGURATION_ID
#   TWILIO_CONVERSATION_CONFIGURATION_ID
#
# Usage:
#   ./scripts/setup-twilio-tac.sh                          Create Twilio resources
#   ./scripts/setup-twilio-tac.sh --update-webhooks <domain>  Update webhooks (called by make run-*)
#   make setup-twilio
#
# Prerequisites (.env must have):
#   TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_PHONE_NUMBER
#   PROJECT_NAME

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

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
    error ".env not found. Run 'make setup' first."
    exit 1
fi

# Validate PROJECT_NAME
if [ -z "${PROJECT_NAME:-}" ]; then
    error "PROJECT_NAME not set in .env"
    exit 1
fi

# Validate prerequisites
if [ -z "${TWILIO_ACCOUNT_SID:-}" ] || [[ "$TWILIO_ACCOUNT_SID" == AC*xxx* ]]; then
    error "TWILIO_ACCOUNT_SID not set in .env"
    exit 1
fi
if [ -z "${TWILIO_AUTH_TOKEN:-}" ]; then
    error "TWILIO_AUTH_TOKEN not set in .env"
    exit 1
fi
if [ -z "${TWILIO_PHONE_NUMBER:-}" ] || [ "$TWILIO_PHONE_NUMBER" = "+1234567890" ]; then
    error "TWILIO_PHONE_NUMBER not set in .env"
    exit 1
fi

PHONE_NUMBER="$TWILIO_PHONE_NUMBER"
# CI webhook URL uses placeholder — make run-* will update the Conversation Configuration
# statusCallbacks and CI webhook URL with the real domain after deployment.
CI_WEBHOOK_URL="https://placeholder.example.com/ci-webhook"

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

# ---------------------------------------------------------------------------
# Mode: --update-webhooks <domain>
# Called by make run-* to update Twilio webhooks after deployment.
# Uses GET→merge→PUT for Conversation Configuration (preserves existing settings).
# Also updates CI webhook and voice webhook on the phone number.
# ---------------------------------------------------------------------------
update_webhooks() {
    local DOMAIN="$1"
    info "Updating Twilio webhooks for domain: $DOMAIN"

    # --- 1. Update Conversation Configuration (statusCallbacks) ---
    if [ -z "${TWILIO_CONVERSATION_CONFIGURATION_ID:-}" ]; then
        warn "TWILIO_CONVERSATION_CONFIGURATION_ID not set — skipping statusCallbacks update."
    else
        # GET current config
        local CURRENT
        CURRENT=$(curl -s -w "\n%{http_code}" \
            "https://conversations.twilio.com/v2/ControlPlane/Configurations/$TWILIO_CONVERSATION_CONFIGURATION_ID" \
            -u "$TWILIO_API_KEY:$TWILIO_API_SECRET")
        local GET_CODE
        GET_CODE=$(echo "$CURRENT" | tail -1)
        local GET_BODY
        GET_BODY=$(echo "$CURRENT" | sed '$d')

        if [ "$GET_CODE" -ne 200 ]; then
            warn "Failed to GET Conversation Configuration (HTTP $GET_CODE). Skipping statusCallbacks."
        else
            # Merge: set statusCallbacks, ensure phone number in capture rules, remove read-only fields
            local UPDATED_BODY
            UPDATED_BODY=$(python3 -c "
import json, sys

config = json.loads('''$GET_BODY''')

# Set new statusCallbacks
config['statusCallbacks'] = [{'url': 'https://$DOMAIN/webhook', 'method': 'POST'}]

# Ensure phone number from .env is in capture rules (add if missing, preserve existing)
phone = '$PHONE_NUMBER'
cs = config.get('channelSettings', {})

for channel in ['SMS', 'RCS']:
    rules = cs.get(channel, {}).get('captureRules', [])
    to_numbers = [r.get('to') for r in rules if r.get('from') == '*']
    from_numbers = [r.get('from') for r in rules if r.get('to') == '*']
    if phone not in to_numbers:
        rules.append({'from': '*', 'to': phone, 'metadata': {}})
    if phone not in from_numbers:
        rules.append({'from': phone, 'to': '*', 'metadata': {}})
    cs.setdefault(channel, {})['captureRules'] = rules

voice_rules = cs.get('VOICE', {}).get('captureRules', [])
voice_to_numbers = [r.get('to') for r in voice_rules]
if phone not in voice_to_numbers:
    voice_rules.append({'from': '*', 'to': phone, 'metadata': {'callType': 'PSTN'}})
    cs.setdefault('VOICE', {})['captureRules'] = voice_rules

config['channelSettings'] = cs

# Remove read-only fields
for field in ['id', 'createdAt', 'updatedAt', 'version', 'conversationsV1Bridge']:
    config.pop(field, None)

print(json.dumps(config))
" 2>/dev/null)

            if [ -z "$UPDATED_BODY" ]; then
                warn "Failed to build updated config body. Skipping statusCallbacks."
            else
                # PUT full body
                local PUT_CODE
                PUT_CODE=$(curl -s -o /dev/null -w "%{http_code}" -X PUT \
                    "https://conversations.twilio.com/v2/ControlPlane/Configurations/$TWILIO_CONVERSATION_CONFIGURATION_ID" \
                    -u "$TWILIO_API_KEY:$TWILIO_API_SECRET" \
                    -H "Content-Type: application/json" \
                    -d "$UPDATED_BODY")

                if [ "$PUT_CODE" -ge 200 ] && [ "$PUT_CODE" -lt 300 ]; then
                    info "Maestro statusCallbacks updated: https://$DOMAIN/webhook"
                else
                    warn "Failed to update statusCallbacks (HTTP $PUT_CODE)."
                fi
            fi
        fi
    fi

    # --- 2. Update CI webhook (separate endpoint, GET→merge→PUT) ---
    if [ -n "${CONVERSATION_INTELLIGENCE_CONFIGURATION_ID:-}" ]; then
        local CI_CURRENT
        CI_CURRENT=$(curl -s \
            "https://intelligence.twilio.com/v3/ControlPlane/Configurations/$CONVERSATION_INTELLIGENCE_CONFIGURATION_ID" \
            -u "$TWILIO_API_KEY:$TWILIO_API_SECRET")

        local CI_BODY
        CI_BODY=$(python3 -c "
import json
config = json.loads('''$CI_CURRENT''')

# Update webhook URLs in all rules
for rule in config.get('rules', []):
    for action in rule.get('actions', []):
        if action.get('type') == 'WEBHOOK':
            action['url'] = 'https://$DOMAIN/ci-webhook'

# Remove read-only fields
for field in ['id', 'accountId', 'dateCreated', 'dateUpdated', 'version']:
    config.pop(field, None)
# Remove rule-level read-only fields
for rule in config.get('rules', []):
    rule.pop('id', None)
    rule.pop('context', None)
    for op in rule.get('operators', []):
        op.pop('parameters', None)
        op.pop('version', None)
    for trigger in rule.get('triggers', []):
        trigger.pop('parameters', None)

print(json.dumps(config))
" 2>/dev/null)

        if [ -n "$CI_BODY" ]; then
            local CI_CODE
            CI_CODE=$(curl -s -o /dev/null -w "%{http_code}" -X PUT \
                "https://intelligence.twilio.com/v3/ControlPlane/Configurations/$CONVERSATION_INTELLIGENCE_CONFIGURATION_ID" \
                -u "$TWILIO_API_KEY:$TWILIO_API_SECRET" \
                -H "Content-Type: application/json" \
                -d "$CI_BODY")

            if [ "$CI_CODE" -ge 200 ] && [ "$CI_CODE" -lt 300 ]; then
                info "CI webhook updated: https://$DOMAIN/ci-webhook"
            else
                warn "Failed to update CI webhook (HTTP $CI_CODE)."
            fi
        else
            warn "Failed to build CI config body. Skipping CI webhook."
        fi
    fi

    # --- 3. Update voice webhook on phone number ---
    if [ -n "${TWILIO_ACCOUNT_SID:-}" ] && [ -n "${TWILIO_AUTH_TOKEN:-}" ] && [ -n "$PHONE_NUMBER" ]; then
        local PHONE_SID
        PHONE_SID=$(curl -s \
            "https://api.twilio.com/2010-04-01/Accounts/$TWILIO_ACCOUNT_SID/IncomingPhoneNumbers.json?PhoneNumber=$PHONE_NUMBER" \
            -u "$TWILIO_ACCOUNT_SID:$TWILIO_AUTH_TOKEN" \
            | python3 -c "import sys,json; nums=json.load(sys.stdin).get('incoming_phone_numbers',[]); print(nums[0]['sid'] if nums else '')" \
            2>/dev/null)

        if [ -n "$PHONE_SID" ]; then
            curl -s -X POST \
                "https://api.twilio.com/2010-04-01/Accounts/$TWILIO_ACCOUNT_SID/IncomingPhoneNumbers/$PHONE_SID.json" \
                --data-urlencode "VoiceUrl=https://$DOMAIN/twiml" \
                --data-urlencode "VoiceMethod=POST" \
                -u "$TWILIO_ACCOUNT_SID:$TWILIO_AUTH_TOKEN" > /dev/null 2>&1 \
                && info "Voice webhook updated: https://$DOMAIN/twiml" \
                || warn "Failed to update voice webhook."
        else
            warn "Could not find phone number SID for $PHONE_NUMBER. Set voice webhook manually."
        fi
    fi

    # --- 4. Update .env ---
    update_env "TWILIO_VOICE_PUBLIC_DOMAIN" "$DOMAIN"
}

# Dispatch: --update-webhooks mode (called by make run-*)
if [ "${1:-}" = "--update-webhooks" ]; then
    DOMAIN="${2:?Usage: $0 --update-webhooks <domain>}"
    if [ -z "${TWILIO_API_KEY:-}" ] || [ -z "${TWILIO_API_SECRET:-}" ]; then
        error "TWILIO_API_KEY and TWILIO_API_SECRET required. Run make setup-twilio first."
        exit 1
    fi
    update_webhooks "$DOMAIN"
    exit 0
fi

# ---------------------------------------------------------------------------
# Creation Flow — creates all Twilio resources from scratch
# ---------------------------------------------------------------------------

info "Setting up Twilio TAC resources for project: $PROJECT_NAME"
info "Phone number: $PHONE_NUMBER"
echo ""

# Helper: poll an async operation statusUrl until COMPLETED or FAILED.
# Sets global POLL_RESULT to the full operation JSON on success.
# Returns 0 on COMPLETED, 1 on FAILED or timeout.
poll_operation() {
    local status_url="$1"
    local resource_name="$2"
    local max_attempts="${3:-30}"

    for i in $(seq 1 $max_attempts); do
        POLL_RESULT=$(curl -s "$status_url" -u "$TWILIO_ACCOUNT_SID:$TWILIO_AUTH_TOKEN")
        local op_status
        op_status=$(echo "$POLL_RESULT" \
            | python3 -c "import sys,json; print(json.load(sys.stdin).get('status',''))" \
            2>/dev/null)

        if [ "$op_status" = "COMPLETED" ]; then
            return 0
        elif [ "$op_status" = "FAILED" ]; then
            local error_detail
            error_detail=$(echo "$POLL_RESULT" \
                | python3 -c "import sys,json; print(json.load(sys.stdin).get('error',{}).get('detail','Unknown error'))" \
                2>/dev/null)
            error "$resource_name failed: $error_detail"
            return 1
        fi
        sleep 2
    done
    error "$resource_name: operation did not complete within $max_attempts attempts"
    return 1
}

# ---------------------------------------------------------------------------
# Step 1: Create Twilio API Key (for TAC SDK runtime auth)
#
# The TAC SDK uses API Key (SK...) + Secret for runtime operations.
# TACConfig.from_env() reads TWILIO_API_KEY + TWILIO_API_SECRET.
# This is separate from the Account SID / Auth Token.
#
# Reference: https://www.twilio.com/docs/iam/api-keys
# ---------------------------------------------------------------------------
step "1/5 — Creating Twilio API Key for TAC SDK runtime..."

if [ -n "${TWILIO_API_KEY:-}" ] && [ -n "${TWILIO_API_SECRET:-}" ]; then
    info "API Key already configured: $TWILIO_API_KEY (skipping creation)"
    API_KEY_SID="$TWILIO_API_KEY"
    API_KEY_SECRET="$TWILIO_API_SECRET"
else
    API_KEY_RESPONSE=$(curl -s -w "\n%{http_code}" -X POST \
        "https://api.twilio.com/2010-04-01/Accounts/${TWILIO_ACCOUNT_SID}/Keys.json" \
        -u "$TWILIO_ACCOUNT_SID:$TWILIO_AUTH_TOKEN" \
        -d "FriendlyName=${PROJECT_NAME}-api-key")

    API_KEY_HTTP_CODE=$(echo "$API_KEY_RESPONSE" | tail -1)
    API_KEY_BODY=$(echo "$API_KEY_RESPONSE" | sed '$d')

    if [ "$API_KEY_HTTP_CODE" -ge 200 ] && [ "$API_KEY_HTTP_CODE" -lt 300 ]; then
        API_KEY_SID=$(echo "$API_KEY_BODY" | python3 -c "import sys,json; print(json.load(sys.stdin)['sid'])")
        API_KEY_SECRET=$(echo "$API_KEY_BODY" | python3 -c "import sys,json; print(json.load(sys.stdin)['secret'])")
        info "API Key created: $API_KEY_SID"
        update_env "TWILIO_API_KEY" "$API_KEY_SID"
        update_env "TWILIO_API_SECRET" "$API_KEY_SECRET"
        info "Saved to .env"
    else
        error "Failed to create API Key (HTTP $API_KEY_HTTP_CODE):"
        echo "$API_KEY_BODY"
        exit 1
    fi
fi

# ---------------------------------------------------------------------------
# Step 2: Create Memory Store (async — polls statusUrl for completion)
#
# The Memory Store API returns a statusUrl for async creation.
# We poll until COMPLETED, then extract the store ID from result.id.
# The store is ACTIVE immediately upon operation completion.
# ---------------------------------------------------------------------------
step "2/5 — Creating Memory Store..."

if [ -n "${MEMORY_STORE_ID:-}" ]; then
    info "Memory Store already configured: $MEMORY_STORE_ID (skipping creation)"
else
    MEMORY_DISPLAY_NAME="${PROJECT_NAME}-memory"
    MEMORY_STORE_ID=""
    MAX_NAME_RETRIES=5

    for NAME_ATTEMPT in $(seq 1 $MAX_NAME_RETRIES); do
        MEMORY_STORE_RESPONSE=$(curl -s -w "\n%{http_code}" -X POST \
            "https://memory.twilio.com/v1/ControlPlane/Stores" \
            -u "$TWILIO_ACCOUNT_SID:$TWILIO_AUTH_TOKEN" \
            -H "Content-Type: application/json" \
            -d "{
                \"displayName\": \"${MEMORY_DISPLAY_NAME}\",
                \"description\": \"Memory store for ${PROJECT_NAME} reference architecture\"
            }")

        MEMORY_STORE_HTTP_CODE=$(echo "$MEMORY_STORE_RESPONSE" | tail -1)
        MEMORY_STORE_BODY=$(echo "$MEMORY_STORE_RESPONSE" | sed '$d')

        if [ "$MEMORY_STORE_HTTP_CODE" -ge 200 ] && [ "$MEMORY_STORE_HTTP_CODE" -lt 300 ]; then
            # Check if async (statusUrl) or sync (id directly)
            STATUS_URL=$(echo "$MEMORY_STORE_BODY" \
                | python3 -c "import sys,json; print(json.load(sys.stdin).get('statusUrl',''))" \
                2>/dev/null)

            if [ -n "$STATUS_URL" ]; then
                # Async creation — poll operation until COMPLETED
                info "Memory Store creation accepted ($MEMORY_DISPLAY_NAME). Polling for completion..."
                if poll_operation "$STATUS_URL" "Memory Store"; then
                    MEMORY_STORE_ID=$(echo "$POLL_RESULT" \
                        | python3 -c "import sys,json; print(json.load(sys.stdin).get('result',{}).get('id',''))" \
                        2>/dev/null)
                    if [ -n "$MEMORY_STORE_ID" ]; then
                        break  # Success
                    else
                        error "Memory Store operation completed but no ID in result"
                        exit 1
                    fi
                else
                    # Check if "already exists" — retry with incremented name suffix
                    ALREADY_EXISTS=$(echo "$POLL_RESULT" | python3 -c "
import sys,json
err = json.load(sys.stdin).get('error',{}).get('detail','')
print('yes' if 'already exists' in err.lower() else 'no')
" 2>/dev/null)
                    if [ "$ALREADY_EXISTS" = "yes" ] && [ "$NAME_ATTEMPT" -lt "$MAX_NAME_RETRIES" ]; then
                        NEXT_SUFFIX=$((NAME_ATTEMPT + 1))
                        MEMORY_DISPLAY_NAME="${PROJECT_NAME}-memory-${NEXT_SUFFIX}"
                        warn "Name '${PROJECT_NAME}-memory' taken. Retrying with: $MEMORY_DISPLAY_NAME"
                        continue
                    else
                        exit 1
                    fi
                fi
            else
                # Sync response (legacy) — parse id directly
                MEMORY_STORE_ID=$(echo "$MEMORY_STORE_BODY" \
                    | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")
                break
            fi
        else
            error "Failed to create Memory Store (HTTP $MEMORY_STORE_HTTP_CODE):"
            echo "$MEMORY_STORE_BODY"
            exit 1
        fi
    done

    if [ -z "$MEMORY_STORE_ID" ]; then
        error "Failed to create Memory Store after $MAX_NAME_RETRIES attempts"
        exit 1
    fi

    info "Memory Store created: $MEMORY_STORE_ID ($MEMORY_DISPLAY_NAME)"
    update_env "MEMORY_STORE_ID" "$MEMORY_STORE_ID"
    info "Saved to .env"
fi

# ---------------------------------------------------------------------------
# Step 3: Profile creation (skipped)
#
# Profiles are auto-created on first call when Conversation Memory identifies the caller
# by phone number via Conversation Orchestrator. No manual profile creation needed.
# On the second call from the same number, Conversation Memory recalls the profile.
# ---------------------------------------------------------------------------
step "3/5 — Profile creation skipped (auto-created on first call)."

# ---------------------------------------------------------------------------
# Step 4: Create Intelligence Configuration (CI)
#
# Configures real-time sentiment analysis and post-conversation summaries.
# Webhook actions POST results to /ci-webhook on the TAC server.
#
# NOTE: CI webhook uses a placeholder URL. make run-* will update it with
# the real domain after deployment. Results are stored in Twilio regardless.
#
# Operator IDs (from Twilio CI documentation):
#   Sentiment: intelligence_operator_01kcrvw16kfa88qvgrfmr7y151
#   Summary:   intelligence_operator_01kcv35pnkeysaf6z6cqtbpegn
# ---------------------------------------------------------------------------
step "4/5 — Creating Intelligence Configuration (CI)..."

if [ -n "${CONVERSATION_INTELLIGENCE_CONFIGURATION_ID:-}" ]; then
    info "Intelligence Configuration already configured: $CONVERSATION_INTELLIGENCE_CONFIGURATION_ID (skipping creation)"
    INTEL_CONFIG_ID="$CONVERSATION_INTELLIGENCE_CONFIGURATION_ID"
else
    INTEL_CONFIG_RESPONSE=$(curl -s -w "\n%{http_code}" -X POST \
        "https://intelligence.twilio.com/v3/ControlPlane/Configurations" \
        -u "$TWILIO_ACCOUNT_SID:$TWILIO_AUTH_TOKEN" \
        -H "Content-Type: application/json" \
        -d "{
            \"displayName\": \"${PROJECT_NAME}-intelligence\",
            \"description\": \"${PROJECT_NAME} — real-time sentiment and post-conversation summaries\",
            \"rules\": [
                {
                    \"displayName\": \"Real-time sentiment\",
                    \"operators\": [
                        {\"id\": \"intelligence_operator_01kcrvw16kfa88qvgrfmr7y151\"}
                    ],
                    \"triggers\": [{\"on\": \"COMMUNICATION\"}],
                    \"actions\": [{\"type\": \"WEBHOOK\", \"method\": \"POST\", \"url\": \"${CI_WEBHOOK_URL}\"}]
                },
                {
                    \"displayName\": \"Post-conversation summary\",
                    \"operators\": [
                        {\"id\": \"intelligence_operator_01kcv35pnkeysaf6z6cqtbpegn\"}
                    ],
                    \"triggers\": [{\"on\": \"CONVERSATION_END\"}],
                    \"actions\": [{\"type\": \"WEBHOOK\", \"method\": \"POST\", \"url\": \"${CI_WEBHOOK_URL}\"}]
                }
            ]
        }")

    INTEL_HTTP_CODE=$(echo "$INTEL_CONFIG_RESPONSE" | tail -1)
    INTEL_BODY=$(echo "$INTEL_CONFIG_RESPONSE" | sed '$d')

    if [ "$INTEL_HTTP_CODE" -ge 200 ] && [ "$INTEL_HTTP_CODE" -lt 300 ]; then
        INTEL_CONFIG_ID=$(echo "$INTEL_BODY" | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")
        info "Intelligence Configuration created: $INTEL_CONFIG_ID"
        update_env "CONVERSATION_INTELLIGENCE_CONFIGURATION_ID" "$INTEL_CONFIG_ID"
        info "Saved to .env"
    else
        error "Failed to create Intelligence Configuration (HTTP $INTEL_HTTP_CODE):"
        echo "$INTEL_BODY"
        exit 1
    fi
fi

# ---------------------------------------------------------------------------
# Step 5: Create Conversation Configuration (Orchestrator, async)
#
# Links Memory Store and Intelligence Configuration.
# Capture rules bind voice, SMS, and RCS to the Twilio phone number.
# statusCallbacks are NOT set here — make run-* will auto-update them
# with the real domain after deployment.
#
# The Conversation Config API returns a statusUrl for async creation.
# After operation completes, we list configurations and match by displayName
# to get the ID (the operation response does not include it).
# ---------------------------------------------------------------------------
step "5/5 — Creating Conversation Configuration (Orchestrator)..."

if [ -n "${TWILIO_CONVERSATION_CONFIGURATION_ID:-}" ]; then
    info "Conversation Configuration already configured: $TWILIO_CONVERSATION_CONFIGURATION_ID (skipping creation)"
    CONV_CONFIG_ID="$TWILIO_CONVERSATION_CONFIGURATION_ID"
else
    CONV_DISPLAY_NAME="${PROJECT_NAME}-orchestration"
    CONV_CONFIG_ID=""
    MAX_NAME_RETRIES=5

    for NAME_ATTEMPT in $(seq 1 $MAX_NAME_RETRIES); do
        CONV_CONFIG_RESPONSE=$(curl -s -w "\n%{http_code}" -X POST \
            "https://conversations.twilio.com/v2/ControlPlane/Configurations" \
            -u "$TWILIO_ACCOUNT_SID:$TWILIO_AUTH_TOKEN" \
            -H "Content-Type: application/json" \
            -d "{
                \"displayName\": \"${CONV_DISPLAY_NAME}\",
                \"description\": \"${PROJECT_NAME} conversation config — voice, SMS, and RCS capture with CI\",
                \"conversationGroupingType\": \"GROUP_BY_PARTICIPANT_ADDRESSES_AND_CHANNEL_TYPE\",
                \"memoryStoreId\": \"${MEMORY_STORE_ID}\",
                \"intelligenceConfigurationIds\": [\"${INTEL_CONFIG_ID}\"],
                \"channelSettings\": {
                    \"VOICE\": {
                        \"statusTimeouts\": {\"inactive\": 5, \"closed\": 30},
                        \"captureRules\": [{\"from\": \"*\", \"to\": \"${PHONE_NUMBER}\", \"metadata\": {\"callType\": \"PSTN\"}}]
                    },
                    \"SMS\": {
                        \"statusTimeouts\": {\"inactive\": 2, \"closed\": 3},
                        \"captureRules\": [
                            {\"from\": \"*\", \"to\": \"${PHONE_NUMBER}\"},
                            {\"from\": \"${PHONE_NUMBER}\", \"to\": \"*\"}
                        ]
                    },
                    \"RCS\": {
                        \"statusTimeouts\": {\"inactive\": 10, \"closed\": 15},
                        \"captureRules\": [
                            {\"from\": \"*\", \"to\": \"${PHONE_NUMBER}\"},
                            {\"from\": \"${PHONE_NUMBER}\", \"to\": \"*\"}
                        ]
                    }
                }
            }")

        CONV_HTTP_CODE=$(echo "$CONV_CONFIG_RESPONSE" | tail -1)
        CONV_BODY=$(echo "$CONV_CONFIG_RESPONSE" | sed '$d')

        if [ "$CONV_HTTP_CODE" -ge 200 ] && [ "$CONV_HTTP_CODE" -lt 300 ]; then
            # Check if async (statusUrl) or sync (id directly)
            STATUS_URL=$(echo "$CONV_BODY" \
                | python3 -c "import sys,json; print(json.load(sys.stdin).get('statusUrl',''))" \
                2>/dev/null)

            if [ -n "$STATUS_URL" ]; then
                # Async creation — poll operation, then list and match by displayName
                info "Conversation Configuration creation accepted ($CONV_DISPLAY_NAME). Polling for completion..."
                if poll_operation "$STATUS_URL" "Conversation Configuration"; then
                    # Operation completed but response has no result/resultUrl.
                    # List configurations and match by displayName to get the ID.
                    CONV_CONFIG_ID=$(curl -s \
                        "https://conversations.twilio.com/v2/ControlPlane/Configurations" \
                        -u "$TWILIO_ACCOUNT_SID:$TWILIO_AUTH_TOKEN" \
                        | python3 -c "
import sys, json
d = json.load(sys.stdin)
for cfg in d.get('configurations', []):
    if cfg.get('displayName') == '${CONV_DISPLAY_NAME}':
        print(cfg['id'])
        break
" 2>/dev/null)
                    if [ -n "$CONV_CONFIG_ID" ]; then
                        break  # Success
                    else
                        error "Conversation Configuration created but could not find ID by displayName: $CONV_DISPLAY_NAME"
                        exit 1
                    fi
                else
                    # Check if "already exists" — retry with incremented name suffix
                    ALREADY_EXISTS=$(echo "$POLL_RESULT" | python3 -c "
import sys,json
err = json.load(sys.stdin).get('error',{}).get('detail','')
print('yes' if 'already exists' in err.lower() else 'no')
" 2>/dev/null)
                    if [ "$ALREADY_EXISTS" = "yes" ] && [ "$NAME_ATTEMPT" -lt "$MAX_NAME_RETRIES" ]; then
                        NEXT_SUFFIX=$((NAME_ATTEMPT + 1))
                        CONV_DISPLAY_NAME="${PROJECT_NAME}-orchestration-${NEXT_SUFFIX}"
                        warn "Name '${PROJECT_NAME}-orchestration' taken. Retrying with: $CONV_DISPLAY_NAME"
                        continue
                    else
                        exit 1
                    fi
                fi
            else
                # Sync response (legacy) — parse id directly
                CONV_CONFIG_ID=$(echo "$CONV_BODY" | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")
                break
            fi
        else
            error "Failed to create Conversation Configuration (HTTP $CONV_HTTP_CODE):"
            echo "$CONV_BODY"
            exit 1
        fi
    done

    if [ -z "$CONV_CONFIG_ID" ]; then
        error "Failed to create Conversation Configuration after $MAX_NAME_RETRIES attempts"
        exit 1
    fi

    info "Conversation Configuration created: $CONV_CONFIG_ID ($CONV_DISPLAY_NAME)"
    update_env "TWILIO_CONVERSATION_CONFIGURATION_ID" "$CONV_CONFIG_ID"
    info "Saved to .env"
fi

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
echo ""
info "Twilio TAC setup complete."
info ""
info "Resources created:"
info "  API Key:                    ${API_KEY_SID:-$(grep '^TWILIO_API_KEY=' "$PROJECT_DIR/.env" | cut -d= -f2)}"
info "  Memory Store:               ${MEMORY_STORE_ID:-$(grep '^MEMORY_STORE_ID=' "$PROJECT_DIR/.env" | cut -d= -f2)}"
INTEL_ENV=$(grep '^CONVERSATION_INTELLIGENCE_CONFIGURATION_ID=' "$PROJECT_DIR/.env" 2>/dev/null | cut -d= -f2)
info "  Intelligence Configuration: ${INTEL_CONFIG_ID:-$INTEL_ENV}"
CONV_ENV=$(grep '^TWILIO_CONVERSATION_CONFIGURATION_ID=' "$PROJECT_DIR/.env" 2>/dev/null | cut -d= -f2)
info "  Conversation Configuration: ${CONV_CONFIG_ID:-$CONV_ENV}"
info ""
info "Note: CI webhook set to placeholder (${CI_WEBHOOK_URL})."
info "      make run-* will auto-update Conversation Configuration statusCallbacks"
info "      with the real domain after deployment."
info ""
info "Next: make setup-aws"
