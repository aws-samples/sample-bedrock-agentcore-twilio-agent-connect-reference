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

import boto3
import websockets
from dotenv import load_dotenv

from tac import TAC
from tac.core.config import TACConfig
from tac.channels.voice import VoiceChannelConfig
from tac.channels.sms import SMSChannelConfig
from tac.models.session import ConversationSession
from tac.server import TACFastAPIServer
from tac.server.config import TACServerConfig
from tac.session import ThreadSafeSessionManager
from bedrock_agentcore.runtime import AgentCoreRuntimeClient
from tac_aws.connectors import BedrockAgentCoreConnector
from tac_aws.connectors.bedrock_agentcore.config import RuntimeConfig, WebSocketConfig
from tac_aws.server.middleware import ALBForwardedHeadersMiddleware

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

AGENTCORE_RUNTIME_ARN = os.environ.get("AGENTCORE_RUNTIME_ARN_SUPPORT_AGENT") or exit(
    "AGENTCORE_RUNTIME_ARN_SUPPORT_AGENT not set. Run: make setup-aws"
)
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN") or exit(
    "TWILIO_AUTH_TOKEN not set. Run: make setup-twilio"
)
PUBLIC_DOMAIN = os.environ.get("TWILIO_VOICE_PUBLIC_DOMAIN") or exit(
    "TWILIO_VOICE_PUBLIC_DOMAIN not set. Run: make run-ngrok, make run-cloudfront, or make run-custom-domain"
)

tac = TAC(config=TACConfig.from_env())
logger.info(
    f"AWS - TAC initialized | arn={AGENTCORE_RUNTIME_ARN} region={AWS_REGION} "
    f"phone={os.environ.get('TWILIO_PHONE_NUMBER')} domain={PUBLIC_DOMAIN}"
)


# Prompt validation handled at agent boundary (agents/support_agent/main.py).
# For enterprise content policy (PII filtering, content scanning), add validation here.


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
        logger.info(f"[{context.channel}] AgentCore WS connected: domain={PUBLIC_DOMAIN} session={session_id} ({(time.time() - start) * 1000:.0f}ms)")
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
    session_id = context.profile_id or context.conversation_id
    logger.info(f"[{context.channel}] WS: domain={PUBLIC_DOMAIN} session={session_id} msg={len(user_message)} mem={len(memory_context or '')}")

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
    session_id = context.profile_id or context.conversation_id

    payload_data: dict[str, Any] = {
        "prompt": user_message,
        "channel": context.channel,
    }
    if memory_context:
        payload_data["memoryContext"] = memory_context

    logger.info(f"[{context.channel}] HTTP: domain={PUBLIC_DOMAIN} session={session_id} msg={len(user_message)} mem={len(memory_context or '')}")

    return agentcore_http_client.invoke_agent_runtime(
        agentRuntimeArn=AGENTCORE_RUNTIME_ARN,
        runtimeSessionId=session_id,  # Same session_id logic as WebSocket — see create_websocket()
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
        memory_mode="always",
    ),
    sms_config=SMSChannelConfig(
        memory_mode="always",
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
        public_domain=PUBLIC_DOMAIN,
    ),
)
logger.info(f"ConversationRelay WebSocket URL: wss://{PUBLIC_DOMAIN}/ws")


# ═══════════════════════════════════════════════════════════════════════════
# 6. AWS proxy header fix + health check
# ═══════════════════════════════════════════════════════════════════════════
# ALBForwardedHeadersMiddleware injects correct X-Forwarded-Host and X-Forwarded-Proto
# so TAC's built-in webhook signature validation works behind CloudFront/ALB/ngrok.
# Ref: twilio-agent-connect-aws 1.0.1 (tac_aws.server.middleware)

server.app.add_middleware(ALBForwardedHeadersMiddleware, public_domain=PUBLIC_DOMAIN)


@server.app.get("/health")
async def health():
    """ALB health check endpoint."""
    return {"status": "healthy"}


if __name__ == "__main__":
    logger.info(f"Starting server: domain={PUBLIC_DOMAIN} port={server.config.port}")
    server.start()
