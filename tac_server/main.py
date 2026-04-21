# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""
SkyOwl Airlines TAC Server — BedrockAgentCoreConnector Edition.

Uses the tac-aws BedrockAgentCoreConnector to bridge Twilio ConversationRelay to
Bedrock AgentCore-deployed Strands agents. The connector handles WebSocket connection pooling,
streaming, interrupt forwarding, and memory context injection internally. We provide
three policy functions: how to connect, what to send, and how to invoke via HTTP.

Architecture (dual-runtime pattern):
  Voice:  Persistent WebSocket → Bedrock AgentCore agent (~50ms streaming latency)
  SMS:    HTTP invoke_agent_runtime → Bedrock AgentCore agent (buffered response)

This file replaces the manual implementation in main-tac.py (348 lines → ~110 lines).
The original is preserved for reference.

References:
- BedrockAgentCoreConnector: aws-twilio-agent-connect-python/src/tac_aws/connectors/
- TAC SDK patterns: twilio-agent-connect-python/examples/channels/voice_escalation.py
- Bedrock AgentCore presigned URLs: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-invoke.html
"""

# Security — Data Residency (Shared Responsibility):
# Customer PII (profiles, conversation transcripts, sentiment) is stored by Twilio, not AWS.
# AWS Responsibility: Infrastructure security for DynamoDB (synthetic data only), CloudWatch Logs (ephemeral).
# Customer Responsibility: Twilio account security, data classification, ensuring no real PII enters AWS.
# For production: configure Amazon Bedrock Guardrails for content filtering and prompt attack prevention.

import json
import logging
import os
import time
from typing import TYPE_CHECKING, Any

import websockets
from dotenv import load_dotenv

# TAC SDK — uses twilio-innovation/ private beta with full connector support
from tac import TAC, TACConfig
from tac.channels.voice import VoiceChannelConfig
from tac.models.session import ConversationSession
from tac.server import TACFastAPIServer
from tac.server.config import TACServerConfig
from tac.session import ThreadSafeSessionManager

# Bedrock AgentCore Runtime — presigned WebSocket URLs to deployed agents
# Reference: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-invoke.html
from bedrock_agentcore.runtime import AgentCoreRuntimeClient

# tac-aws connector — handles WebSocket pooling, streaming, callbacks, memory formatting
# Reference: aws-twilio-agent-connect-python/src/tac_aws/connectors/bedrock_agentcore/
from tac_aws.connectors import BedrockAgentCoreConnector
from tac_aws.connectors.bedrock_agentcore.config import RuntimeConfig, WebSocketConfig

from tac_server.cr_config import WELCOME_GREETING

if TYPE_CHECKING:
    import boto3
    from mypy_boto3_bedrock_agentcore.type_defs import InvokeAgentRuntimeResponseTypeDef
    from websockets.client import WebSocketClientProtocol

load_dotenv()

logger = logging.getLogger(__name__)
logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# Bedrock AgentCore Runtime — set by `make setup-agentcore`
AGENTCORE_RUNTIME_ARN = os.environ.get("SUPPORT_AGENT_RUNTIME_ARN") or exit(
    "SUPPORT_AGENT_RUNTIME_ARN not set. Run: make setup-agentcore"
)
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")

# TAC — reads TWILIO_TAC_* env vars
# Reference: twilio-agent-connect-python/README.md#configuration
tac = TAC(config=TACConfig.from_env())


# ═══════════════════════════════════════════════════════════════════════════
# 1. WebSocket Factory — HOW to connect to Bedrock AgentCore (called once per session)
# ═══════════════════════════════════════════════════════════════════════════
# The connector pools connections per session and reuses them across turns.
# We control the session_id: profile_id provides cross-call continuity — a
# returning caller identified by Memora reconnects to the same Bedrock AgentCore
# microVM with full conversation history (within 15-min idle timeout).
# Reference: agents/support_agent/main.py for the agent-side WebSocket handler.
agentcore_client = AgentCoreRuntimeClient(region=AWS_REGION)


async def create_websocket(context: ConversationSession) -> "WebSocketClientProtocol":
    """Create WebSocket connection to Bedrock AgentCore agent.

    Uses profile_id (stable across calls via Memora identity) for session
    continuity. Falls back to conversation_id for new/unidentified callers.
    """
    session_id = context.profile_id or context.conversation_id
    start = time.time()
    try:
        presigned_url = agentcore_client.generate_presigned_url(
            runtime_arn=AGENTCORE_RUNTIME_ARN,
            session_id=session_id,
        )
        ws = await websockets.connect(presigned_url)
        logger.info(
            f"[{context.channel}] Bedrock AgentCore connected: session_id={session_id} "
            f"({(time.time() - start) * 1000:.0f}ms)"
        )
        return ws
    except Exception as e:
        logger.error(f"[{context.channel}] Bedrock AgentCore connection failed: session_id={session_id}, error={e}")
        raise


# ═══════════════════════════════════════════════════════════════════════════
# 2. Payload Builder — WHAT to send to the agent (called every turn)
# ═══════════════════════════════════════════════════════════════════════════
# Wire protocol matches agents/support_agent/main.py expectations:
#   {"type": "prompt", "voicePrompt": "...", "memoryContext": "..."}
# The agent enriches its system_prompt with memoryContext (not message history)
# to avoid polluting downstream memory systems.


def build_websocket_payload(
    context: ConversationSession,
    user_message: str,
    memory_context: str | None,
) -> dict[str, Any]:
    """Build WebSocket message payload for the Bedrock AgentCore agent."""
    if not user_message or len(user_message) > 10000:
        raise ValueError("user_message must be a non-empty string under 10000 characters")
    session_id = context.profile_id or context.conversation_id
    logger.info(
        f"[{context.channel}] Message: session_id={session_id}, message={user_message[:100]}"
    )
    logger.info(f"[{context.channel}] Memora context: {len(memory_context or '')} chars")

    payload: dict[str, Any] = {
        "type": "prompt",
        "voicePrompt": user_message,
    }
    if memory_context:
        payload["memoryContext"] = memory_context
    return payload


# ═══════════════════════════════════════════════════════════════════════════
# 3. HTTP Invoke — SMS channel and voice fallback (called per message)
# ═══════════════════════════════════════════════════════════════════════════
# Uses boto3 invoke_agent_runtime() for channels that don't need WebSocket
# streaming. The connector parses the SSE response and routes to the channel.
import boto3  # noqa: E402

agentcore_http_client: Any = boto3.client("bedrock-agentcore", region_name=AWS_REGION)


def invoke_agent_http(
    context: ConversationSession,
    user_message: str,
    memory_context: str | None,
) -> Any:
    """HTTP invocation for SMS channel and voice fallback.

    Sends structured payload: {prompt, channel, memoryContext} so the agent's
    @app.entrypoint handler can enrich system_prompt with channel rules and
    Memora context (same pattern as the @app.websocket handler).
    """
    if not user_message or len(user_message) > 10000:
        raise ValueError("user_message must be a non-empty string under 10000 characters")
    session_id = context.profile_id or context.conversation_id
    logger.info(
        f"[{context.channel}] Message: session_id={session_id}, message={user_message[:100]}"
    )
    logger.info(f"[{context.channel}] Memora context: {len(memory_context or '')} chars")

    full_prompt = user_message
    if memory_context:
        full_prompt = f"{memory_context}\n\nUser: {user_message}"

    payload = json.dumps({"prompt": full_prompt}).encode("utf-8")

    return agentcore_http_client.invoke_agent_runtime(
        agentRuntimeArn=AGENTCORE_RUNTIME_ARN,
        runtimeSessionId=session_id,
        payload=payload,
    )


# ═══════════════════════════════════════════════════════════════════════════
# 4. Connector — wires everything together
# ═══════════════════════════════════════════════════════════════════════════
# The connector:
#   - Creates VoiceChannel and SMSChannel internally
#   - Registers on_message_ready, on_conversation_ended, on_interrupt callbacks
#   - Routes voice messages via WebSocket (low latency) or HTTP (fallback)
#   - Routes SMS messages via HTTP with buffered response
#   - Handles WebSocket pooling, streaming, interrupt forwarding, memory injection
# Reference: aws-twilio-agent-connect-python/src/tac_aws/connectors/bedrock_agentcore/
#
# Observability trade-off: The connector handles streaming internally, so we lose
# TTFT (time-to-first-token) and E2E latency measurement on the TAC server side.
# We also lose visibility into tool_start / tool_result agent messages — the
# connector's stream_from_websocket() only processes "text" and "error" types.
# These metrics are still available in the agent-side CloudWatch logs.
# Filed as feedback items #3 and #4 for Twilio to add timing hooks and message
# type visibility to the connector.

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
)


# ═══════════════════════════════════════════════════════════════════════════
# 5. Server
# ═══════════════════════════════════════════════════════════════════════════
# TACFastAPIServer creates all routes: /twiml, /ws, /conversation-relay-callback.
# Note: /health endpoint is not yet supported by TACFastAPIServer.
# Filed as feedback item — Twilio to add /health support for ALB deployments.
# Reference: twilio-agent-connect-python/src/tac/server/server.py

server = TACFastAPIServer(
    tac=tac,
    voice_channel=connector.voice,
    messaging_channels=[connector.sms],
    config=TACServerConfig(
        welcome_greeting=WELCOME_GREETING,
        public_domain=os.environ.get("TWILIO_TAC_VOICE_PUBLIC_DOMAIN", ""),
        port=int(os.environ.get("TWILIO_TAC_SERVER_PORT", "8000")),
    ),
)

# Use _create_app() so we can add /health for ALB health checks.
# TACFastAPIServer.start() calls _create_app() + uvicorn.run() internally;
# we do the same but add /health before starting uvicorn.
app = server._create_app()


@app.get("/health")
async def health():
    """ALB health check. Required for ECS Fargate deployments."""
    return {"status": "healthy"}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("TWILIO_TAC_SERVER_PORT", "8000"))
    logger.info(f"Domain from env for /twiml /ws: TWILIO_TAC_VOICE_PUBLIC_DOMAIN={os.environ.get('TWILIO_TAC_VOICE_PUBLIC_DOMAIN', '')}")
    logger.info("SkyOwl TAC Server (aws-tac agentcore connector) starting")
    # Security — Network Configuration (Shared Responsibility):
    # Binds to 0.0.0.0 for Amazon ECS Fargate container networking.
    # AWS Responsibility: Fargate host networking, VPC isolation, network interfaces.
    # Customer Responsibility: Security group configuration, ALB listener rules, HTTPS/TLS termination.
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")  # nosec B104
