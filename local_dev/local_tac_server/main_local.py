"""
SkyOwl Airlines TAC Server — Local Development.

Voice-only TAC server for local testing. Connects to the AgentCore agent
running locally on port 8080 (via agentcore dev).

Architecture:
  Test Client / Twilio (via ngrok) → TAC Server (port 8010) → Agent (port 8080)

Endpoints (manual FastAPI, following TAC SDK channel examples):
  POST /twiml     — TwiML generation for incoming voice calls
  WS   /ws        — ConversationRelay WebSocket (voice streaming)
  POST /conversation-relay-callback — call end webhook

Set TWILIO_TAC_VOICE_PUBLIC_DOMAIN to an ngrok domain to test with real Twilio
calls. Defaults to localhost:8010 for the browser test client.

Based on: twilio-agent-connect-python/examples/channels/voice_escalation.py
Agent protocol: agents/voice_concierge/main.py

Usage (from project root):
  1. Start the agent:  make dev
  2. Start TAC server: uv run python local_dev/local_tac_server/main_local.py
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
from pathlib import Path
from typing import Optional

import websockets
from dotenv import load_dotenv

import uvicorn
from fastapi import FastAPI, Request, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

# TAC SDK imports — follows examples/channels/voice_escalation.py pattern
from tac import TAC, TACConfig
from tac.channels.voice import VoiceChannel
from tac.models.session import ConversationSession
from tac.models.tac import TACMemoryResponse
from tac.server import FastAPIWebSocketAdapter
from tac.session import ThreadSafeSessionManager

from tac_server.cr_config import WELCOME_GREETING

# Load .env from project root (3 levels up: local_tac_server/ → local_dev/ → root)
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(_PROJECT_ROOT / ".env")

logger = logging.getLogger(__name__)
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))

# ---------------------------------------------------------------------------
# Local agent config — agentcore dev runs on localhost:8080
# ---------------------------------------------------------------------------
AGENT_URL = os.environ.get("AGENT_LOCAL_URL", "http://localhost:8080")
AGENT_WS_URL = AGENT_URL.replace("http", "ws") + "/ws"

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
# Public domain — used in TwiML to tell Twilio where to connect back.
# Set TWILIO_TAC_VOICE_PUBLIC_DOMAIN to an ngrok/tunnel domain to test with
# real Twilio calls locally. Defaults to localhost for test-client usage.
# Reference: twilio-agent-connect-python/examples/exec_demo/server.py
# ---------------------------------------------------------------------------
PUBLIC_DOMAIN = os.environ.get("TWILIO_TAC_VOICE_PUBLIC_DOMAIN", "localhost:8010")
_secure = not PUBLIC_DOMAIN.startswith("localhost")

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
    """Get existing agent WebSocket for this session, or create a new one."""
    if session_id in agent_connections:
        ws = agent_connections[session_id]
        if ws.state.name == "OPEN":
            return ws
        else:
            logger.warning(f"Agent WebSocket stale for {session_id}, reconnecting...")
            del agent_connections[session_id]

    try:
        connect_start = time.time()
        logger.info(f"Connecting to agent: session_id={session_id}")
        ws = await websockets.connect(AGENT_WS_URL)
        agent_connections[session_id] = ws
        connect_ms = (time.time() - connect_start) * 1000
        logger.info(f"Agent WebSocket connected: session_id={session_id} ({connect_ms:.0f}ms)")
        return ws
    except Exception as e:
        logger.error(f"Failed to connect to agent at {AGENT_WS_URL}: {e}")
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

    Uses a persistent WebSocket to the local agent (one per session).
    The connection is opened on first prompt and reused for all subsequent
    prompts in the same session. Closed in handle_conversation_ended.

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
        # Send to agent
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
# but this covers abnormal disconnects (e.g., browser closed, network drop)
# where the CR callback never arrives.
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

    # Safety net: close Maestro conversation if not already closed by callback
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

app = FastAPI(title="SkyOwl TAC Server (local)")

# CORS — required for test client running from file:// or localhost origin.
# Not needed in production (Twilio calls server directly, no browser involved).
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.post("/twiml")
async def post_twiml(request: Request) -> Response:
    """Generate TwiML for incoming voice calls.

    Creates a Maestro conversation + participants, returns ConversationRelay TwiML.
    Called by Twilio on incoming call (production/ngrok) or by test client (local).

    Reference: twilio-agent-connect-python/src/tac/channels/voice.py — handle_incoming_call()
    """
    form_data = await request.form()
    form_dict = {key: str(value) for key, value in form_data.items()}

    from_number = form_dict.get("From", "")
    to_number = form_dict.get("To", "")
    call_sid = form_dict.get("CallSid", "")

    ws_scheme = "wss" if _secure else "ws"
    http_scheme = "https" if _secure else "http"

    twiml_start = time.time()
    twiml = await voice_channel.handle_incoming_call(
        to_number=to_number,
        from_number=from_number,
        options={
            "websocket_url": f"{ws_scheme}://{PUBLIC_DOMAIN}/ws",
            "action_url": f"{http_scheme}://{PUBLIC_DOMAIN}/conversation-relay-callback",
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

    Bridges Twilio ConversationRelay (or test client) to VoiceChannel, which
    manages the CR protocol (setup, prompt, interrupt, end) and triggers
    the on_message_ready callback.

    Reference: twilio-agent-connect-python/src/tac/server/server.py — FastAPIWebSocketAdapter
    """
    adapter = FastAPIWebSocketAdapter(websocket)
    await voice_channel.handle_websocket(adapter)


@app.post("/conversation-relay-callback")
async def conversation_relay_callback(request: Request) -> Response:
    """ConversationRelay end-of-call callback.

    Twilio sends this when the call ends, is handed off, or encounters an error.
    Delegates to VoiceChannel which handles cleanup and triggers on_conversation_ended.

    Reference: twilio-agent-connect-python/src/tac/channels/voice.py
        — handle_conversation_relay_callback()
    """
    form_data = await request.form()
    form_dict = {key: str(value) for key, value in form_data.items()}

    try:
        result = await voice_channel.handle_conversation_relay_callback(form_dict)
        if result is not None:
            return Response(content=result, media_type="text/xml")
        return Response(content="OK", media_type="text/plain")
    except Exception as e:
        logger.error(f"Callback error: {e}", exc_info=True)
        return Response(content=str(e), media_type="text/plain", status_code=400)


# NOTE: CI webhook endpoint (/ci-webhook) is not yet implemented.
# In DEV-local flow, CI doesn't fire (no real Twilio calls), so this is not needed.
# See tac_server/main.py for the production TODO.


# Provides environment config to the browser test client so the correct
# Twilio phone number is used for ConversationRelay calls without
# hardcoding it in app.js. Each developer has their own number in .env.
@app.get("/local-config")
async def local_config():
    return {"phone_number": os.environ.get("TWILIO_TAC_PHONE_NUMBER", "")}


# ===========================================================================
# Entry point
# ===========================================================================

if __name__ == "__main__":
    server_port = int(os.environ.get("TWILIO_TAC_SERVER_PORT", "8010"))
    logger.info(f"Starting SkyOwl TAC Server (local) — agent at {AGENT_URL}, port: {server_port}")
    logger.info(f"Public domain: {PUBLIC_DOMAIN} (secure={_secure})")
    uvicorn.run(app, host="0.0.0.0", port=server_port, log_level="info")
