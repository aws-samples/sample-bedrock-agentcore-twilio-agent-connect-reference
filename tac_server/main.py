"""
SkyOwl Airlines TAC Server.

Bridges Twilio ConversationRelay to AgentCore-deployed Strands agents via
WebSocket. Handles Conversation Memory (Memora), Orchestration (Maestro),
and Conversation Intelligence through the TAC SDK.

Endpoints:
  POST /twiml                       — TwiML for incoming voice calls
  WS   /ws                          — ConversationRelay voice streaming
  POST /conversation-relay-callback — Call end webhook
  GET  /health                      — ALB health check

Reference: twilio-agent-connect-python/examples/channels/voice_escalation.py
"""

import tac_server._version_patch  # noqa: F401 — must run before tac imports

import json
import logging
import os
import time
from collections.abc import AsyncGenerator
from typing import Optional

import websockets
from dotenv import load_dotenv

import uvicorn
from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import Response

# TAC SDK — follows examples/channels/voice_escalation.py pattern
from tac import TAC, TACConfig
from tac.channels.voice import VoiceChannel
from tac.models.session import ConversationSession
from tac.models.tac import TACMemoryResponse
from tac.server import FastAPIWebSocketAdapter
from tac.server.webhook import validate_twilio_webhook
from tac.session import ThreadSafeSessionManager

# AgentCore Runtime — presigned WebSocket URLs to deployed agents
# Reference: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-invoke.html
from bedrock_agentcore.runtime import AgentCoreRuntimeClient

from tac_server.cr_config import WELCOME_GREETING

load_dotenv()

logger = logging.getLogger(__name__)
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# AgentCore Runtime — set by `make setup-agentcore`
AGENTCORE_RUNTIME_ARN = os.environ.get("VOICE_CONCIERGE_RUNTIME_ARN") or exit(
    "VOICE_CONCIERGE_RUNTIME_ARN not set. Run: make setup-agentcore"
)
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
agentcore_client = AgentCoreRuntimeClient(region=AWS_REGION)

# TAC + VoiceChannel
# Reference: twilio-agent-connect-python/README.md#configuration
tac = TAC(config=TACConfig.from_env())
session_manager = ThreadSafeSessionManager()
voice_channel = VoiceChannel(tac=tac, session_manager=session_manager)

# Public domain — ALB/Route53 domain or ngrok domain for TwiML callbacks
PUBLIC_DOMAIN = os.environ.get("TWILIO_TAC_VOICE_PUBLIC_DOMAIN") or exit(
    "TWILIO_TAC_VOICE_PUBLIC_DOMAIN not set. Run: make setup"
)


# Persistent WebSocket to AgentCore Runtime — first turn connects, subsequent
# turns reuse. Recreates on expiry for re-auth (same session_id, same microVM).
agent_connections: dict[str, websockets.ClientConnection] = {}


async def get_or_create_agent_ws(session_id: str) -> Optional[websockets.ClientConnection]:
    """Get existing or create new WebSocket to the AgentCore agent."""
    if session_id in agent_connections:
        ws = agent_connections[session_id]
        # Reuse if still open; reconnect if expired (idle timeout, network drop)
        if ws.state.name == "OPEN":
            return ws
        del agent_connections[session_id]

    try:
        start = time.time()
        presigned_url = agentcore_client.generate_presigned_url(
            runtime_arn=AGENTCORE_RUNTIME_ARN,
            session_id=session_id,
        )
        ws = await websockets.connect(presigned_url)
        agent_connections[session_id] = ws
        logger.info(
            f"AgentCore connected: session_id={session_id} ({(time.time() - start) * 1000:.0f}ms)"
        )
        return ws
    except Exception as e:
        logger.error(f"AgentCore connection failed: {e}")
        return None


# ---------------------------------------------------------------------------
# Memora context formatter — builds a readable string from TACMemoryResponse
# and sends it to the agent for system prompt enrichment.
# Reference: twilio-agent-connect-python/examples/exec_demo/llm_service.py
# ---------------------------------------------------------------------------


def _format_memora_context(memory_response: TACMemoryResponse) -> Optional[str]:
    """Format Memora data into a context string for the agent's system prompt."""
    sections = []

    if memory_response.observations:
        lines = [f"- {obs.content}" for obs in memory_response.observations]
        sections.append("### Previous Observations\n" + "\n".join(lines))

    if memory_response.summaries:
        lines = [f"- {s.content}" for s in memory_response.summaries]
        sections.append("### Previous Summaries\n" + "\n".join(lines))

    if not sections:
        return None

    return "The following is from previous interactions with this customer.\n\n" + "\n\n".join(
        sections
    )


# ---------------------------------------------------------------------------
# TAC callbacks
# ---------------------------------------------------------------------------


async def handle_message_ready(
    user_message: str,
    context: ConversationSession,
    memory_response: Optional[TACMemoryResponse],
) -> None:
    """Process a voice message: send to AgentCore agent, stream response back.

    Agent WebSocket protocol (from voice_concierge/main.py):
      Send:    {"type": "prompt", "voicePrompt": "...", "memoryContext": "..."}
      Receive: {"type": "text", "token": "...", "last": false/true}
               {"type": "tool_start", "tool": "lookup_reservation"}
               {"type": "tool_result", "toolUseId": "...", "status": "success"}
    """
    request_start = time.time()
    conv_id = context.conversation_id

    # profile_id provides cross-call continuity: same customer calling back
    # within AgentCore's idle timeout (15 min) reconnects to the same agent
    # with full conversation history. Falls back to conversation_id for
    # new or unidentified callers.
    session_id = context.profile_id or conv_id

    logger.info(f"Message ready: session_id={session_id}, message={user_message[:60]}...")

    if memory_response:
        logger.info(
            f"Memora recall: {len(memory_response.observations)} observations, "
            f"{len(memory_response.summaries)} summaries"
        )

    # Connects to AgentCore on first turn (presigned URL), reuses on subsequent turns
    agent_ws = await get_or_create_agent_ws(session_id)
    if not agent_ws:
        await voice_channel.send_response(
            conv_id,
            "I'm sorry, I can't reach the agent right now. Please try again.",
            role="assistant",
        )
        return

    try:
        # Build agent message — include Memora context if available
        agent_msg: dict = {"type": "prompt", "voicePrompt": user_message}

        if memory_response:
            memora_context = _format_memora_context(memory_response)
            if memora_context:
                agent_msg["memoryContext"] = memora_context

        await agent_ws.send(json.dumps(agent_msg))

        # Stream response tokens back through VoiceChannel
        async def stream_from_agent() -> AsyncGenerator[str, None]:
            """Yield text tokens from the agent WebSocket."""
            first_token_logged = False
            try:
                async for message in agent_ws:
                    data = json.loads(message)
                    msg_type = data.get("type", "")

                    if msg_type == "text":
                        token = data.get("token", "")
                        if token:
                            if not first_token_logged:
                                logger.info(f"TTFT: {(time.time() - request_start) * 1000:.0f}ms")
                                first_token_logged = True
                            yield token
                        if data.get("last", False):
                            break

                    elif msg_type == "tool_start":
                        logger.info(f"Tool call: {data.get('tool', 'unknown')}")
                    elif msg_type == "tool_result":
                        logger.info(
                            f"Tool result: {data.get('tool', 'unknown')} status={data.get('status')}"
                        )

            except websockets.exceptions.ConnectionClosed:
                logger.warning(f"Agent WebSocket closed mid-stream: session_id={session_id}")
                agent_connections.pop(session_id, None)
            except Exception as e:
                logger.error(f"Error streaming from agent: {e}")
                yield "I'm sorry, something went wrong."

        await voice_channel.send_response(conv_id, stream_from_agent(), role="assistant")

    except websockets.exceptions.ConnectionClosed:
        agent_connections.pop(session_id, None)
        await voice_channel.send_response(
            conv_id,
            "I'm sorry, the connection was lost. Please try again.",
            role="assistant",
        )
    except Exception as e:
        logger.error(f"Voice message error: {e}", exc_info=True)
        await voice_channel.send_response(
            conv_id,
            "I'm sorry, something went wrong. Please try again.",
            role="assistant",
        )

    logger.info(
        f"End-to-end: {(time.time() - request_start) * 1000:.0f}ms (session_id={session_id})"
    )


async def handle_conversation_ended(context: ConversationSession) -> None:
    """Clean up agent WebSocket and close Maestro conversation."""
    conv_id = context.conversation_id
    session_id = context.profile_id or conv_id

    agent_ws = agent_connections.pop(session_id, None)
    if agent_ws:
        try:
            await agent_ws.close()
        except Exception:
            pass

    try:
        await tac.maestro_client.update_conversation(conv_id, status="CLOSED")
    except Exception as e:
        logger.warning(f"Failed to close Maestro conversation {conv_id}: {e}")


async def handle_interrupt(context: ConversationSession, interrupt_data) -> None:
    """Forward interrupt to agent so it stops generating tokens. Sends utterance until interrupt for agent context."""
    session_id = context.profile_id or context.conversation_id
    agent_ws = agent_connections.get(session_id)
    if agent_ws:
        try:
            utterance = getattr(interrupt_data, "utterance_until_interrupt", "") or ""
            await agent_ws.send(
                json.dumps({"type": "interrupt", "utterance_until_interrupt": utterance})
            )
        except Exception:
            pass


# Register TAC callbacks
# Reference: twilio-agent-connect-python/README.md#how-it-works
tac.on_message_ready(handle_message_ready)
tac.on_conversation_ended(handle_conversation_ended)
tac.on_interrupt(handle_interrupt)


# ---------------------------------------------------------------------------
# FastAPI app — manual setup instead of TACServer for webhook signature
# validation and /health (ALB). See TACServer for simpler setups.
# Reference: twilio-agent-connect-python/examples/channels/voice_escalation.py
# ---------------------------------------------------------------------------

app = FastAPI()


@app.post("/twiml")
async def post_twiml(request: Request) -> Response:
    """Generate TwiML for incoming voice calls (Maestro conversation + ConversationRelay)."""
    form = {k: str(v) for k, v in (await request.form()).items()}

    if not validate_twilio_webhook(request, tac.config.twilio_auth_token, form):
        return Response(content="Invalid signature", status_code=403)

    twiml = await voice_channel.handle_incoming_call(
        to_number=form.get("To", ""),
        from_number=form.get("From", ""),
        options={
            "websocket_url": f"wss://{PUBLIC_DOMAIN}/ws",
            "action_url": f"https://{PUBLIC_DOMAIN}/conversation-relay-callback",
            "welcome_greeting": WELCOME_GREETING,
        },
        call_sid=form.get("CallSid", ""),
    )
    return Response(content=twiml, media_type="application/xml")


@app.websocket("/ws")
async def ws_endpoint(websocket: WebSocket) -> None:
    """ConversationRelay WebSocket — bridges Twilio voice streaming to VoiceChannel."""
    await voice_channel.handle_websocket(FastAPIWebSocketAdapter(websocket))


@app.post("/conversation-relay-callback")
async def cr_callback(request: Request) -> Response:
    """ConversationRelay end-of-call callback — cleanup and Maestro closure."""
    form = {k: str(v) for k, v in (await request.form()).items()}

    if not validate_twilio_webhook(request, tac.config.twilio_auth_token, form):
        return Response(content="Invalid signature", status_code=403)

    result = await voice_channel.handle_conversation_relay_callback(form)
    return Response(
        content=result or "OK",
        media_type="text/xml" if result else "text/plain",
    )


@app.get("/health")
async def health() -> dict:
    """ALB health check."""
    return {"status": "healthy"}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    port = int(os.environ.get("TWILIO_TAC_SERVER_PORT", "8000"))
    logger.info(f"SkyOwl TAC Server starting — {PUBLIC_DOMAIN}:{port}")
    uvicorn.run(app, host="0.0.0.0", port=port, log_config=None, log_level="info")
