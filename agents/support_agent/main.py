# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""
SkyOwl Airlines Support Agent.

Strands Agent hosted on Bedrock AgentCore Runtime. Handles customer service
interactions over voice (WebSocket) and SMS/WhatsApp (HTTP entrypoint).

Local tools: lookup_reservation, lookup_available_seats, change_seat

References:
- BedrockAgentCoreApp: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-toolkit.html
- @app.websocket: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-websocket.html
- @app.entrypoint: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/using-any-agent-framework.html
- Strands Agent: https://strandsagents.com/docs/user-guide/concepts/agents/agent-loop/
- Strands stream_async: https://strandsagents.com/docs/user-guide/concepts/streaming/async-iterators/
"""

import asyncio
import logging
import os
import time

from strands import Agent
from strands.models.bedrock import BedrockModel
from bedrock_agentcore.runtime import BedrockAgentCoreApp
from starlette.websockets import WebSocketDisconnect

from local_tools import lookup_reservation, lookup_available_seats, change_seat
from prompts import SYSTEM_PROMPT

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════
# 1. Configuration — Model, tools, agent instance, BedrockAgentCoreApp
# ═══════════════════════════════════════════════════════════════════════════

tools = [lookup_reservation, lookup_available_seats, change_seat]

# Gateway tools — accessed via Bedrock AgentCore Gateway MCP endpoint.
# Shows governed, auditable tool access separate from local in-process tools.
# Gateway auth: NONE for demo. Production: use IAM auth with SigV4 signing.
# Reference: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway.html
_gateway_url = os.environ.get("AGENTCORE_GATEWAY_URL")
if _gateway_url:
    from strands.tools.mcp import MCPClient
    from mcp.client.streamable_http import streamablehttp_client

    _mcp_client = MCPClient(lambda: streamablehttp_client(_gateway_url))
    _mcp_client.start()
    tools.extend(_mcp_client.list_tools_sync())
    logger.info(f"Gateway tools loaded: {_gateway_url}")

# Claude Haiku 4.5 — optimized for low-latency voice and SMS interactions.
# Latency-optimized inference (performanceConfig: {latency: "optimized"}) is available
# for Claude 3.5 Haiku in us-east-2/us-west-2 via cross-region inference profiles,
# but not yet supported for Haiku 4.5. Falls back gracefully to standard latency
# when quota exceeded. Monitor availability for newer models.
# Reference: https://docs.aws.amazon.com/bedrock/latest/userguide/latency-optimized-inference.html
model = BedrockModel(
    model_id="us.anthropic.claude-haiku-4-5-20251001-v1:0",
    region_name=os.environ.get("AWS_REGION", "us-east-1"),
    temperature=0.6,  # Default: 1.0. Recommended: 0.3 for consistency in support agent responses.
)

# Global agent instance — shared across voice and SMS for the same session.
# Each AgentCore Runtime microVM handles one session (one user), identified by
# profile_id or conversation_id. Session affinity ensures returning callers hit
# the same warm microVM (no cold start), with up to 8hr idle timeout.
# Reference: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-sessions.html
#
# Observability: strands-agents[otel] + aws-opentelemetry-distro emit GenAI traces
# (agent loop, model calls, tool calls, token counts). AgentCore Runtime auto-wraps
# with opentelemetry-instrument for CodeZip builds — no OTEL setup code needed.
# Reference: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/observability-get-started.html
_project_name = os.environ.get("PROJECT_NAME", "SkyOwlSierra")
agent = Agent(
    model=model,
    system_prompt=SYSTEM_PROMPT,
    tools=tools,
    trace_attributes={"agent.name": "support_agent", "project": _project_name},
)

app = BedrockAgentCoreApp()


# ═══════════════════════════════════════════════════════════════════════════
# 2. Helpers — Prompt enrichment, input validation
# ═══════════════════════════════════════════════════════════════════════════


def _build_system_prompt(channel: str, memory_context: str | None) -> str:
    """Enrich system prompt with channel context and Conversation Memory.

    Channel context tells the model which response rules to follow (voice vs SMS).
    memoryContext is populated by the TAC server from Twilio Conversation Memory
    (profile observations, summaries) — gives the agent context about returning callers.
    """
    prompt = SYSTEM_PROMPT + f"\n\nCurrent channel: {channel}"
    if memory_context:
        prompt += "\n\n" + memory_context
    return prompt


def _sanitize_prompt(prompt: str) -> str:
    """Validate and sanitize user prompt input.

    Defense-in-depth: TAC server validates at the network boundary; this validates
    at the model boundary. For production, configure Amazon Bedrock Guardrails for
    content filtering, PII detection, and prompt attack prevention via
    guardrailIdentifier and guardrailVersion on BedrockModel.
    Reference: https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails.html
    """
    if not prompt or not isinstance(prompt, str):
        raise ValueError("Prompt must be a non-empty string")
    if len(prompt) > 10000:
        raise ValueError("Prompt exceeds 10000 character limit")
    return prompt.strip()


# ═══════════════════════════════════════════════════════════════════════════
# 3. WebSocket Handler — Voice streaming via ConversationRelay
# ═══════════════════════════════════════════════════════════════════════════


@app.websocket
async def websocket_handler(websocket, context):
    """Bidirectional streaming handler for voice calls via ConversationRelay.

    WebSocket protocol (ConversationRelay <-> Agent):
      Client sends: {"type": "prompt", "voicePrompt": "user speech text"}
      Client sends: {"type": "interrupt"} | {"type": "setup"} | {"type": "end"}
      Agent responds: {"type": "text", "token": "...", "last": false|true}

    Uses agent.stream_async() to yield tokens as they arrive from Bedrock.
    Each token is sent immediately over WebSocket for low-latency voice TTS.

    Reference: https://strandsagents.com/docs/user-guide/concepts/streaming/async-iterators/
    Reference: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-websocket.html
    """
    await websocket.accept()
    logger.info("WebSocket connected")

    try:
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type", "")
            logger.info(f"WebSocket ConversationRelay message received on /ws: type={msg_type}")

            if msg_type == "prompt":
                raw_text = data.get("voicePrompt", "") or data.get("text", "")
                try:
                    user_text = _sanitize_prompt(raw_text)
                except ValueError:
                    continue

                channel = data.get("channel", "voice")
                memory_context = data.get("memoryContext")
                logger.info(f"[{channel}] Turn Start: prompt={len(user_text)} Twilio Memory={len(memory_context or '')} | Agent message history={len(agent.messages)}")

                # Set system prompt with channel + memory context for this turn.
                agent.system_prompt = _build_system_prompt(channel, memory_context)

                # Stream tokens to WebSocket as they arrive from Bedrock.
                stream_start = time.time()
                first_token_time = None

                try:
                    async for event in agent.stream_async(user_text):
                        # Text token — send immediately for low-latency TTS
                        if "data" in event:
                            token = event["data"]
                            if first_token_time is None:
                                first_token_time = time.time()
                                logger.info(f"[{channel}] Turn Streaming Response: TTFT: {first_token_time - stream_start:.2f}s")
                            await websocket.send_json({"type": "text", "token": token, "last": False})

                        # Tool call started
                        elif event.get("type") == "tool_use_stream":
                            tool = event.get("current_tool_use", {})
                            if tool.get("input") == "":
                                tool_name = tool.get("name", "unknown")
                                logger.info(f"[{channel}] Tool call: {tool_name}")
                                await websocket.send_json({"type": "tool_start", "tool": tool_name})

                        # Tool result returned
                        elif "message" in event:
                            msg = event["message"]
                            if msg.get("role") == "user":
                                for block in msg.get("content", []):
                                    if "toolResult" in block:
                                        tr = block["toolResult"]
                                        logger.info(f"[{channel}] Tool result: status={tr.get('status', 'success')}")

                        # Bedrock invocation metadata
                        elif "event" in event and "metadata" in event.get("event", {}):
                            logger.info(f"[{channel}] Bedrock Invocation Metadata: {event['event']['metadata']}")

                        # Final result
                        elif "result" in event:
                            logger.info(f"[{channel}] Turn Complete: {time.time() - stream_start:.1f}s (including tool calls)")

                except WebSocketDisconnect:
                    # Caller hung up or call disconnected while agent was still responding.
                    logger.info(f"[{channel}] WebSocket closed during streaming — caller disconnected")
                    break
                except Exception as e:
                    logger.error(f"Agent streaming error: {e}", exc_info=True)
                    try:
                        await websocket.send_json({
                            "type": "text",
                            "token": "I'm sorry, I encountered an error. Please try again.",
                            "last": True,
                        })
                    except Exception:
                        pass
                    continue

                # Signal end of response — ConversationRelay starts TTS on last=true
                await websocket.send_json({"type": "text", "token": "", "last": True})

            elif msg_type == "setup":
                logger.info(f"Setup: from={data.get('from', 'unknown')}")

            elif msg_type == "interrupt":
                # TAC server already handles the critical path: stops TTS playback and
                # cancels the streaming relay task. This log is informational only.
                # Enhancement: Cancel stream_async() via asyncio.Task to save Bedrock compute.
                # Requires running stream and WS receive concurrently (asyncio.wait).
                logger.info(f"Interrupt: utterance_len={len(data.get('utterance_until_interrupt', ''))}")

            elif msg_type == "end":
                logger.info("Call ended")
                break

    except WebSocketDisconnect:
        logger.debug("WebSocket closed normally")
    except Exception as e:
        logger.error(f"WebSocket error: {e}", exc_info=True)
    finally:
        try:
            await websocket.close()
        except Exception:
            pass


# ═══════════════════════════════════════════════════════════════════════════
# 4. HTTP Handler — SMS/WhatsApp via TAC
# ═══════════════════════════════════════════════════════════════════════════


@app.entrypoint
async def handler(payload, context):
    """HTTP entrypoint for SMS/WhatsApp (via TAC) and local testing (agentcore invoke).

    Payload: {"prompt": "...", "channel": "sms"|"voice", "memoryContext": "..."}
    The TAC server's invoke_agent_http() builds this payload from the ConversationSession.

    Reference: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/using-any-agent-framework.html
    """
    try:
        prompt = _sanitize_prompt(payload.get("prompt", ""))
    except ValueError as e:
        return {"error": str(e)}

    channel = payload.get("channel", "sms")
    memory_context = payload.get("memoryContext")
    logger.info(f"[{channel}] Turn Start: prompt={len(prompt)} Twilio Memory={len(memory_context or '')} | Agent message history={len(agent.messages)}")

    agent.system_prompt = _build_system_prompt(channel, memory_context)

    start = time.time()
    result = await asyncio.to_thread(agent, prompt)
    logger.info(f"[{channel}] Turn Complete: {time.time() - start:.1f}s (including tool calls)")
    response_text = str(result) if result else ""

    return {"response": response_text}


if __name__ == "__main__":
    app.run(log_level="info")
