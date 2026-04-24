# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""
SkyOwl Airlines TAC Server — Bedrock AgentCore dual-runtime pattern.

Voice: WebSocket streaming (~50ms latency) | SMS: HTTP buffered response
Uses BedrockAgentCoreConnector for WebSocket pooling, streaming, and memory injection.
"""

# Security — Shared Responsibility:
# Customer PII (profiles, conversation transcripts, sentiment) is stored by Twilio, not AWS.
# AWS: Infrastructure security for DynamoDB (synthetic data only), CloudWatch Logs (ephemeral).
# For production: configure Amazon Bedrock Guardrails for content filtering and prompt attack prevention.

import json
import logging
import os
import time
from typing import Any
from urllib.parse import parse_qs

import boto3
import websockets
from dotenv import load_dotenv
from fastapi.responses import JSONResponse

from tac import TAC
from tac.core.config import TACConfig
from tac.channels.voice import VoiceChannelConfig
from tac.channels.sms import SMSChannelConfig
from tac.models.session import ConversationSession
from tac.server import TACFastAPIServer
from tac.server.config import TACServerConfig
from twilio.request_validator import RequestValidator
from tac.session import ThreadSafeSessionManager
from bedrock_agentcore.runtime import AgentCoreRuntimeClient
from tac_aws.connectors import BedrockAgentCoreConnector
from tac_aws.connectors.bedrock_agentcore.config import RuntimeConfig, WebSocketConfig

from tac_server.cr_config import WELCOME_GREETING

load_dotenv()

logger = logging.getLogger(__name__)
logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)

# ═══════════════════════════════════════════════════════════════════════════
# Configuration
# ═══════════════════════════════════════════════════════════════════════════

AGENTCORE_RUNTIME_ARN = os.environ.get("SUPPORT_AGENT_RUNTIME_ARN") or exit(
    "SUPPORT_AGENT_RUNTIME_ARN not set. Run: make setup-aws"
)
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")

tac = TAC(config=TACConfig.from_env())
logger.info(
    f"TAC initialized | arn={AGENTCORE_RUNTIME_ARN} region={AWS_REGION} "
    f"phone={os.environ.get('TWILIO_PHONE_NUMBER')} "
    f"domain={os.environ.get('TWILIO_VOICE_PUBLIC_DOMAIN')}"
)


def _sanitize_prompt(prompt: str) -> str:
    """Example prompt validation against enterprise policy. For production, add Bedrock Guardrails."""
    if not prompt or not isinstance(prompt, str):
        raise ValueError("Prompt must be a non-empty string")
    if len(prompt) > 10000:
        raise ValueError("Prompt exceeds 10000 character limit")
    return prompt.strip()


# ═══════════════════════════════════════════════════════════════════════════
# 1. WebSocket Factory — called once per session, connection pooled by connector
# ═══════════════════════════════════════════════════════════════════════════

agentcore_client = AgentCoreRuntimeClient(region=AWS_REGION)


async def create_websocket(context: ConversationSession) -> Any:
    """Create SigV4-signed WebSocket to Bedrock AgentCore agent's /ws endpoint."""
    # profile_id gives cross-call continuity for returning callers (Conversation Memory).
    # Falls back to conversation_id for new/unidentified callers.
    session_id = context.profile_id or context.conversation_id
    start = time.time()
    try:
        ws_url, headers = agentcore_client.generate_ws_connection(
            runtime_arn=AGENTCORE_RUNTIME_ARN,
            # New session_id -> creates new isolated microVM with session timeout
            # (default 15mins, max 8hrs). Reusing session_id connects to same instance
            # of microVM until timeout expiry for persistence. Leaving empty creates
            # new unique random session_id.
            session_id=session_id,
        )
        ws = await websockets.connect(ws_url, extra_headers=headers)
        logger.info(f"[{context.channel}] AgentCore WS connected: url={ws_url} session={session_id} ({(time.time() - start) * 1000:.0f}ms)")
        return ws
    except Exception as e:
        logger.error(f"[{context.channel}] AgentCore WS failed: session={session_id} error={e}")
        raise


# ═══════════════════════════════════════════════════════════════════════════
# 2. Payload Builder — called every turn, matches agent's @app.websocket protocol
# ═══════════════════════════════════════════════════════════════════════════


def build_websocket_payload(
    context: ConversationSession,
    user_message: str,
    memory_context: str | None,
) -> dict[str, Any]:
    """Build WebSocket payload: {type, voicePrompt, channel, memoryContext}."""
    user_message = _sanitize_prompt(user_message)
    session_id = context.profile_id or context.conversation_id
    logger.info(f"[{context.channel}] WS: session={session_id} msg={len(user_message)} mem={len(memory_context or '')}")

    payload: dict[str, Any] = {
        "type": "prompt",
        "voicePrompt": user_message,
        "channel": context.channel,
    }
    if memory_context:
        payload["memoryContext"] = memory_context
    return payload


# ═══════════════════════════════════════════════════════════════════════════
# 3. HTTP Invoke — SMS primary, voice fallback. Structured payload for agent.
# ═══════════════════════════════════════════════════════════════════════════

agentcore_http_client: Any = boto3.client("bedrock-agentcore", region_name=AWS_REGION)


def invoke_agent_http(
    context: ConversationSession,
    user_message: str,
    memory_context: str | None,
) -> Any:
    """HTTP invocation via boto3 invoke_agent_runtime. Hits {runtime}/invocations endpoint."""
    user_message = _sanitize_prompt(user_message)
    session_id = context.profile_id or context.conversation_id

    payload_data: dict[str, Any] = {
        "prompt": user_message,
        "channel": context.channel,
    }
    if memory_context:
        payload_data["memoryContext"] = memory_context

    logger.info(f"[{context.channel}] HTTP: session={session_id} msg={len(user_message)} mem={len(memory_context or '')}")

    return agentcore_http_client.invoke_agent_runtime(
        agentRuntimeArn=AGENTCORE_RUNTIME_ARN,
        # New session_id -> creates new isolated microVM with session timeout
        # (default 15mins, max 8hrs). Reusing session_id connects to same instance
        # of microVM until timeout expiry for persistence. Leaving empty creates
        # new unique random session_id.
        runtimeSessionId=session_id,
        payload=json.dumps(payload_data).encode("utf-8"),
    )


# ═══════════════════════════════════════════════════════════════════════════
# 4. Connector — creates Voice/SMS channels, handles routing + memory injection
# ═══════════════════════════════════════════════════════════════════════════

connector = BedrockAgentCoreConnector(
    tac=tac,
    runtime=RuntimeConfig(
        http=invoke_agent_http,
        websocket=WebSocketConfig(
            factory=create_websocket,
            payload_fn=build_websocket_payload,
        ),
    ),
    voice_config=VoiceChannelConfig(
        session_manager=ThreadSafeSessionManager(),
        auto_retrieve_memory=True,
    ),
    sms_config=SMSChannelConfig(
        auto_retrieve_memory=True,
    ),
)
logger.info("Connector initialized: voice=WebSocket+HTTP, sms=HTTP, memory=auto")


# ═══════════════════════════════════════════════════════════════════════════
# 5. Server — routes: /twiml, /ws, /conversation-relay-callback, /webhook
# ═══════════════════════════════════════════════════════════════════════════

server = TACFastAPIServer(
    tac=tac,
    voice_channel=connector.voice,
    messaging_channels=[connector.sms],
    config=TACServerConfig(
        welcome_greeting=WELCOME_GREETING,
        public_domain=os.environ.get("TWILIO_VOICE_PUBLIC_DOMAIN", ""),
    ),
)


# ═══════════════════════════════════════════════════════════════════════════
# 6. Twilio Webhook Signature Validation
# ═══════════════════════════════════════════════════════════════════════════
# Validates X-Twilio-Signature on inbound Twilio webhooks.
# Blocks forged requests that could trigger LLM invocations or SMS sends.
# Uses request.body() (not request.form()) to preserve body for downstream handlers.

TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN") or exit(
    "TWILIO_AUTH_TOKEN not set. Run: make setup-twilio"
)
PUBLIC_DOMAIN = os.environ.get("TWILIO_VOICE_PUBLIC_DOMAIN") or exit(
    "TWILIO_VOICE_PUBLIC_DOMAIN not set. Run: make run-ngrok, make run-cloudfront, or make run-custom-domain"
)
VALIDATED_PATHS = {"/webhook", "/twiml", "/conversation-relay-callback"}
_validator = RequestValidator(TWILIO_AUTH_TOKEN)


@server.app.middleware("http")
async def twilio_signature_validation(request, call_next):
    """Validate X-Twilio-Signature on inbound Twilio webhooks."""
    if request.method == "POST" and request.url.path in VALIDATED_PATHS:
        signature = request.headers.get("x-twilio-signature")
        if not signature:
            logger.warning(f"[AUTH] Missing signature on {request.url.path}")
            return JSONResponse(status_code=403, content={"error": "Invalid signature"})

        # Build URL from known public domain — avoids proxy header issues behind CloudFront.
        # Twilio signs https://<configured_domain>/<path>. TWILIO_VOICE_PUBLIC_DOMAIN is
        # set by make run-* to the ngrok, CloudFront, or custom domain.
        url = f"https://{PUBLIC_DOMAIN}{request.url.path}"
        if request.url.query:
            url = f"{url}?{request.url.query}"

        raw_body = await request.body()
        content_type = request.headers.get("content-type", "")

        # JSON body → params={} (Maestro webhooks — signature computed over URL only)
        # Form body → parse to dict (voice callbacks — signature includes POST params)
        params = {} if "json" in content_type else {
            k: v[0] for k, v in parse_qs(raw_body.decode("utf-8"), keep_blank_values=True).items()
        }

        if not _validator.validate(url, params, signature):
            logger.warning(f"[AUTH] Invalid signature on {request.url.path}")
            return JSONResponse(status_code=403, content={"error": "Invalid signature"})

    return await call_next(request)


@server.app.get("/health")
async def health():
    """ALB health check endpoint."""
    return {"status": "healthy"}


if __name__ == "__main__":
    logger.info(f"Starting server: domain={server.config.public_domain} port={server.config.port}")
    server.start()
