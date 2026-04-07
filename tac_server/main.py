"""
SkyOwl Airlines TAC Server — Production.

Voice-only TAC server deployed to ECS Fargate behind ALB. Connects to the
AgentCore-deployed voice_concierge agent via SigV4-presigned WebSocket URL.

Architecture:
  Twilio ConversationRelay → ALB (HTTPS/WSS) → ECS Fargate → TAC Server
    → AgentCore Runtime (presigned WebSocket) → voice_concierge agent

Endpoints (manual FastAPI, following TAC SDK channel examples):
  POST /twiml                       — TwiML generation for incoming voice calls
  WS   /ws                          — ConversationRelay WebSocket (voice streaming)
  POST /conversation-relay-callback — call end webhook
  GET  /health                      — ALB health check

Based on: twilio-agent-connect-python/examples/channels/voice_escalation.py
Agent protocol: agents/voice_concierge/main.py
Local dev version: tac_server/main-local.py

Differences from main-local.py:
  - Agent connection via AgentCoreRuntimeClient.generate_presigned_url()
    (instead of websockets.connect(localhost:8080))
  - No CORS (Twilio calls server directly, no browser involved)
  - /health endpoint for ALB health checks
  - PUBLIC_DOMAIN required (no localhost fallback)
  - Webhook signature validation on /twiml and /conversation-relay-callback
"""

import tac_server._version_patch  # noqa: F401 — must run before tac imports

# ---------------------------------------------------------------------------
# Imports
# ---------------------------------------------------------------------------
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
from fastapi.responses import JSONResponse, Response

# TAC SDK imports — follows examples/channels/voice_escalation.py pattern
from tac import TAC, TACConfig
from tac.channels.voice import VoiceChannel
from tac.models.session import ConversationSession
from tac.models.tac import TACMemoryResponse
from tac.server import FastAPIWebSocketAdapter
from tac.server.webhook import validate_twilio_webhook
from tac.session import ThreadSafeSessionManager

# AgentCore Runtime — for SigV4-presigned WebSocket URLs to deployed agents
# Reference: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-invoke.html
from bedrock_agentcore.runtime import AgentCoreRuntimeClient

from tac_server.cr_config import WELCOME_GREETING

load_dotenv()

logger = logging.getLogger(__name__)
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))

# ---------------------------------------------------------------------------
# AgentCore Runtime config — set by `make setup-agentcore`
# ---------------------------------------------------------------------------
try:
    AGENTCORE_RUNTIME_ARN = os.environ["VOICE_CONCIERGE_RUNTIME_ARN"]
except KeyError:
    raise SystemExit(
        "VOICE_CONCIERGE_RUNTIME_ARN not set. "
        "Run `make setup-agentcore` to deploy agents and sync ARNs to .env."
    )
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")

agentcore_client = AgentCoreRuntimeClient(region=AWS_REGION)

# ---------------------------------------------------------------------------
# Memora injection — forwards Memora context (observations, summaries) to
# the agent's system prompt. Set MEMORA_INJECT=false to disable.
# See voice_concierge/main.py for agent side, and
# notes/decisions/memora-injection-approach.md for design rationale.
# ---------------------------------------------------------------------------
MEMORA_INJECT = os.environ.get("MEMORA_INJECT", "true").lower() == "true"

# ---------------------------------------------------------------------------
# TAC initialization — TACConfig.from_env() reads all TWILIO_TAC_* env vars
# Reference: twilio-agent-connect-python/README.md#configuration
# ---------------------------------------------------------------------------
tac = TAC(config=TACConfig.from_env())

# ---------------------------------------------------------------------------
# VoiceChannel with ThreadSafeSessionManager for interrupt handling
# Reference: twilio-agent-connect-python/examples/channels/voice_streaming.py
# ---------------------------------------------------------------------------
session_manager = ThreadSafeSessionManager()
voice_channel = VoiceChannel(tac=tac, session_manager=session_manager)

# ---------------------------------------------------------------------------
# Public domain — the ALB/Route53 domain or ngrok domain.
# Used in TwiML to tell Twilio where to connect back.
# Must be set before deploying. See .env.example for options.
# ---------------------------------------------------------------------------
try:
    PUBLIC_DOMAIN = os.environ["TWILIO_TAC_VOICE_PUBLIC_DOMAIN"]
except KeyError:
    raise SystemExit(
        "TWILIO_TAC_VOICE_PUBLIC_DOMAIN not set. "
        "Run `make setup` and provide your ngrok domain or custom domain."
    )

# ---------------------------------------------------------------------------
# Persistent agent WebSocket connections — one per session (profile_id).
# Uses profile_id for cross-call continuity: same customer reconnecting
# within the AgentCore idle timeout (15 min) gets the same agent instance.
# Falls back to conversation_id if profile_id is unavailable.
# ---------------------------------------------------------------------------
agent_connections: dict[str, websockets.ClientConnection] = {}


async def get_or_create_agent_ws(
    session_id: str,
) -> Optional[websockets.ClientConnection]:
    """Get existing agent WebSocket or create via presigned URL.

    Uses AgentCoreRuntimeClient.generate_presigned_url() to connect
    to the deployed agent. Each session_id maps to a dedicated microVM
    in AgentCore Runtime.

    Reference: bedrock_agentcore.runtime.AgentCoreRuntimeClient
    """
    if session_id in agent_connections:
        ws = agent_connections[session_id]
        if ws.state.name == "OPEN":
            return ws
        else:
            logger.warning(f"Agent WebSocket stale for {session_id}, reconnecting...")
            del agent_connections[session_id]

    try:
        connect_start = time.time()
        logger.info(f"Connecting to AgentCore: session_id={session_id}")

        presign_start = time.time()
        presigned_url = agentcore_client.generate_presigned_url(
            runtime_arn=AGENTCORE_RUNTIME_ARN,
            session_id=session_id,
        )
        presign_ms = (time.time() - presign_start) * 1000
        logger.info(f"Presigned URL generated: {presign_ms:.0f}ms")

        ws_start = time.time()
        ws = await websockets.connect(presigned_url)
        ws_ms = (time.time() - ws_start) * 1000
        logger.info(f"WebSocket connect: {ws_ms:.0f}ms")

        agent_connections[session_id] = ws
        connect_ms = (time.time() - connect_start) * 1000
        logger.info(
            f"Agent WebSocket connected: session_id={session_id} ({connect_ms:.0f}ms total)"
        )
        return ws
    except Exception as e:
        logger.error(f"Failed to connect to AgentCore Runtime: {e}")
        return None


# ---------------------------------------------------------------------------
# Memora context formatter — builds a readable string from TACMemoryResponse.
# This string is sent to the agent and appended to its system prompt.
# Reference: twilio-agent-connect-python/examples/exec_demo/llm_service.py
# ---------------------------------------------------------------------------


def _format_memora_context(
    memory_response: TACMemoryResponse,
) -> Optional[str]:
    """Format Memora data into a context string for the agent's system prompt.

    Includes observations and summaries. To include communications
    (verbose transcript excerpts), uncomment the section below.
    """
    sections = []

    if memory_response.observations:
        lines = [f"- {obs.content}" for obs in memory_response.observations]
        sections.append("### Previous Observations\n" + "\n".join(lines))

    if memory_response.summaries:
        lines = [f"- {s.content}" for s in memory_response.summaries]
        sections.append("### Previous Summaries\n" + "\n".join(lines))

    # To include raw conversation excerpts, uncomment:
    # if memory_response.communications:
    #     lines = [f"- {c.author_name}: {c.body[:200]}"
    #              for c in memory_response.communications]
    #     sections.append("### Previous Communications\n" + "\n".join(lines))

    if not sections:
        return None

    preamble = "The following is from previous interactions with this customer.\n"
    return preamble + "\n" + "\n\n".join(sections)


# ===========================================================================
# TAC callback — on_message_ready
#
# Note: Unlike the OpenAI examples (voice_streaming.py, voice.py), we do not
# maintain a conversation_messages dict here. The Strands Agent manages its
# own message history in-memory via agent.messages automatically.
# For persisted short-term history across reconnects, wire up
# AgentCoreMemorySessionManager in the agent (configured in agentcore.json,
# not yet connected — see notes/decisions/agent-session-scope.md).
# ===========================================================================


async def handle_message_ready(
    user_message: str,
    context: ConversationSession,
    memory_response: Optional[TACMemoryResponse],
) -> None:
    """Callback invoked when a voice message is ready to be processed.

    Uses a persistent WebSocket to the AgentCore agent (one per session).
    The connection is opened on first prompt via presigned URL and reused
    for all subsequent prompts. Closed in handle_conversation_ended.

    Agent WebSocket protocol (from voice_concierge/main.py):
      Send:    {"type": "prompt", "voicePrompt": "...", "memoryContext": "..."}
      Receive: {"type": "text", "token": "...", "last": false/true}
               {"type": "tool_start", "tool": "lookup_reservation"}
               {"type": "tool_result", "toolUseId": "...", "status": "success"}
    """
    request_start = time.time()
    conv_id = context.conversation_id
    session_id = context.profile_id or conv_id
    logger.info(
        f"Message ready: conv_id={conv_id}, session_id={session_id}, message={user_message[:60]}..."
    )

    if memory_response:
        logger.info(
            f"Retrieved memories: "
            f"{len(memory_response.observations)} observations, "
            f"{len(memory_response.summaries)} summaries, "
            f"{len(memory_response.communications)} communications"
        )

    # Get or create persistent agent WebSocket for this session
    agent_ws = await get_or_create_agent_ws(session_id)
    if not agent_ws:
        await voice_channel.send_response(
            conv_id,
            "I'm sorry, I can't reach the agent right now. Please try again.",
            role="assistant",
        )
        return

    try:
        # Build agent message — include Memora context if enabled
        agent_msg: dict = {
            "type": "prompt",
            "voicePrompt": user_message,
        }

        # Format and inject Memora context for agent system prompt enrichment
        if MEMORA_INJECT and memory_response:
            memora_context = _format_memora_context(memory_response)
            if memora_context:
                agent_msg["memoryContext"] = memora_context
                agent_msg["memoryCounts"] = {
                    "observations": len(memory_response.observations or []),
                    "summaries": len(memory_response.summaries or []),
                }
                logger.info(
                    f"Memora context sent to agent: "
                    f"{agent_msg['memoryCounts']['observations']} observations, "
                    f"{agent_msg['memoryCounts']['summaries']} summaries "
                    f"(conv_id={conv_id})"
                )

        # Send to agent — Protocol: voice_concierge/main.py websocket_handler
        send_start = time.time()
        await agent_ws.send(json.dumps(agent_msg))
        logger.info(f"Agent prompt sent: {(time.time() - send_start) * 1000:.0f}ms")

        # Stream response tokens back through VoiceChannel.
        # Tool events (tool_start, tool_result) are logged but not
        # yielded — ConversationRelay only understands text tokens.
        async def stream_from_agent() -> AsyncGenerator[str, None]:
            """Yield text tokens from the agent WebSocket."""
            first_token_logged = False
            tool_start_times: dict[str, float] = {}
            try:
                async for message in agent_ws:
                    data = json.loads(message)
                    msg_type = data.get("type", "")

                    if msg_type == "text":
                        token = data.get("token", "")
                        if token:
                            if not first_token_logged:
                                ttft_ms = (time.time() - request_start) * 1000
                                logger.info(
                                    f"Time-to-first-token (TTFT): {ttft_ms:.0f}ms (conv_id={conv_id})"
                                )
                                first_token_logged = True
                            yield token
                        if data.get("last", False):
                            stream_ms = (time.time() - request_start) * 1000
                            logger.info(
                                f"Agent stream complete: {stream_ms:.0f}ms (conv_id={conv_id})"
                            )
                            break
                    elif msg_type == "tool_start":
                        tool_name = data.get("tool", "unknown")
                        tool_start_times[tool_name] = time.time()
                        logger.info(f"Tool call: {tool_name} (conv_id={conv_id})")
                    elif msg_type == "tool_result":
                        tool_name = data.get("tool", "unknown")
                        tool_ms = (
                            time.time() - tool_start_times.pop(tool_name, time.time())
                        ) * 1000
                        logger.info(
                            f"Tool result: {tool_name} status={data.get('status')} ({tool_ms:.0f}ms) (conv_id={conv_id})"
                        )
            except websockets.exceptions.ConnectionClosed:
                logger.warning(f"Agent WebSocket closed mid-stream: session_id={session_id}")
                agent_connections.pop(session_id, None)
            except Exception as e:
                logger.error(f"Error streaming from agent: {e}")
                yield "I'm sorry, something went wrong."

        relay_start = time.time()
        await voice_channel.send_response(conv_id, stream_from_agent(), role="assistant")
        logger.info(
            f"Response relayed to Twilio: {(time.time() - relay_start) * 1000:.0f}ms (conv_id={conv_id})"
        )

    except websockets.exceptions.ConnectionClosed:
        logger.warning(f"Agent WebSocket closed, removing: session_id={session_id}")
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
        f"End-to-end response time (handle_message_ready): "
        f"{time.time() - request_start:.1f}s (conv_id={conv_id})"
    )


# Register TAC callback
# Reference: twilio-agent-connect-python/README.md#how-it-works
tac.on_message_ready(handle_message_ready)


# Clean up when voice session ends. Maestro closure is normally handled
# automatically by /conversation-relay-callback (via handle_conversation_relay_callback),
# but this covers abnormal disconnects where the CR callback never arrives.
@tac.on_conversation_ended
async def handle_conversation_ended(context: ConversationSession) -> None:
    """Clean up agent WebSocket and close Maestro conversation."""
    conv_id = context.conversation_id
    session_id = context.profile_id or conv_id

    # Close persistent agent WebSocket for this session
    agent_ws = agent_connections.pop(session_id, None)
    if agent_ws:
        try:
            await agent_ws.close()
            logger.info(f"Agent WebSocket closed: session_id={session_id}")
        except Exception:
            pass

    # Safety net: close Maestro conversation if not already closed
    try:
        await tac.maestro_client.update_conversation(conv_id, status="CLOSED")
        logger.info(f"Maestro conversation closed: {conv_id}")
    except Exception as e:
        logger.warning(f"Failed to close Maestro conversation {conv_id}: {e}")


# VoiceChannel handles interrupt mechanics automatically:
#   - Cancels the local streaming task (via SessionManager)
#   - Sends {"last": true} ack to ConversationRelay
# This callback forwards the interrupt to the remote agent so it can
# stop generating tokens. Without this, the agent keeps generating
# into the void until stream_async() completes naturally.
# Agent-side handler: agents/voice_concierge/main.py (TODO)
@tac.on_interrupt
async def handle_interrupt(context: ConversationSession, interrupt_data) -> None:
    """Forward interrupt signal to the agent WebSocket."""
    conv_id = context.conversation_id
    session_id = context.profile_id or conv_id
    utterance = getattr(interrupt_data, "utterance_until_interrupt", None) or ""

    agent_ws = agent_connections.get(session_id)
    if agent_ws:
        try:
            await agent_ws.send(
                json.dumps(
                    {
                        "type": "interrupt",
                        "utterance_until_interrupt": utterance,
                    }
                )
            )
            logger.info(
                f"Interrupt forwarded to agent: session_id={session_id}, "
                f"utterance={utterance[:40]}..."
            )
        except Exception as e:
            logger.warning(f"Failed to forward interrupt to agent: {e}")
    else:
        logger.debug(f"No agent WebSocket for interrupt: session_id={session_id}")


# ===========================================================================
# FastAPI app — manual setup with standard TAC route handlers.
# Each endpoint delegates to a public VoiceChannel SDK method.
# Reference: twilio-agent-connect-python/examples/channels/voice_escalation.py
# Reference: twilio-agent-connect-python/examples/exec_demo/server.py
# ===========================================================================

app = FastAPI(title="SkyOwl TAC Server")


@app.post("/twiml")
async def post_twiml(request: Request) -> Response:
    """Generate TwiML for incoming voice calls.

    Creates a Maestro conversation + participants, returns ConversationRelay
    TwiML. Validates Twilio webhook signature for security.

    Reference: twilio-agent-connect-python/src/tac/channels/voice.py
    """
    form_data = await request.form()
    form_dict = {key: str(value) for key, value in form_data.items()}

    # Validate Twilio webhook signature
    if not validate_twilio_webhook(request, tac.config.twilio_auth_token, form_dict):
        logger.warning("Invalid Twilio webhook signature for /twiml")
        return Response(content="Invalid signature", status_code=403)

    from_number = form_dict.get("From", "")
    to_number = form_dict.get("To", "")
    call_sid = form_dict.get("CallSid", "")

    twiml_start = time.time()
    twiml = await voice_channel.handle_incoming_call(
        to_number=to_number,
        from_number=from_number,
        options={
            "websocket_url": f"wss://{PUBLIC_DOMAIN}/ws",
            "action_url": f"https://{PUBLIC_DOMAIN}/conversation-relay-callback",
            "welcome_greeting": WELCOME_GREETING,
        },
        call_sid=call_sid,
    )
    twiml_ms = (time.time() - twiml_start) * 1000

    logger.info(f"TwiML generated: from={from_number}, call_sid={call_sid} ({twiml_ms:.0f}ms)")
    return Response(content=twiml, media_type="application/xml")


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """ConversationRelay WebSocket — voice streaming.

    Bridges Twilio ConversationRelay to VoiceChannel, which manages the
    CR protocol (setup, prompt, interrupt, end) and triggers the
    on_message_ready callback.

    Reference: twilio-agent-connect-python/src/tac/server/server.py
    """
    adapter = FastAPIWebSocketAdapter(websocket)
    await voice_channel.handle_websocket(adapter)


@app.post("/conversation-relay-callback")
async def conversation_relay_callback(request: Request) -> Response:
    """ConversationRelay end-of-call callback.

    Twilio sends this when the call ends, is handed off, or encounters
    an error. Validates webhook signature, then delegates to VoiceChannel.

    Reference: twilio-agent-connect-python/src/tac/channels/voice.py
    """
    form_data = await request.form()
    form_dict = {key: str(value) for key, value in form_data.items()}

    # Validate Twilio webhook signature
    if not validate_twilio_webhook(request, tac.config.twilio_auth_token, form_dict):
        logger.warning("Invalid Twilio webhook signature for /conversation-relay-callback")
        return Response(content="Invalid signature", status_code=403)

    try:
        result = await voice_channel.handle_conversation_relay_callback(form_dict)
        if result is not None:
            return Response(content=result, media_type="text/xml")
        return Response(content="OK", media_type="text/plain")
    except Exception as e:
        logger.error(f"Callback error: {e}", exc_info=True)
        return Response(content=str(e), media_type="text/plain", status_code=400)


@app.get("/health")
async def health_check() -> JSONResponse:
    """Health check endpoint for ALB."""
    return JSONResponse(
        content={
            "status": "healthy",
            "service": "skyowl-tac-server",
            "agentcore_configured": bool(AGENTCORE_RUNTIME_ARN),
        }
    )


# NOTE: CI webhook endpoint (/ci-webhook) is not yet implemented.
# Conversation Intelligence posts sentiment and summary results to this URL
# (configured in setup-twilio-tac.sh). Results are stored in Twilio regardless.
# The 404 responses are harmless — Twilio retries then stops.
# To receive CI push notifications, add:
#
#   @app.post("/ci-webhook")
#   async def ci_webhook(request: Request):
#       data = await request.json()
#       logger.info(f"CI result: {data}")
#       return Response(content="OK")


# ===========================================================================
# Entry point
# ===========================================================================

if __name__ == "__main__":
    server_port = int(os.environ.get("TWILIO_TAC_SERVER_PORT", "8000"))
    logger.info(f"Starting SkyOwl TAC Server — domain: {PUBLIC_DOMAIN}, port: {server_port}")
    logger.info(f"AgentCore Runtime ARN: {AGENTCORE_RUNTIME_ARN[:60]}...")
    uvicorn.run(app, host="0.0.0.0", port=server_port, log_config=None, log_level="info")
