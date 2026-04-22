# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""
SkyOwl Airlines Support Agent.

Strands Agent hosted on Bedrock AgentCore Runtime. Handles customer service
interactions over voice (WebSocket) and SMS/WhatsApp (HTTP entrypoint).

Local tools: lookup_reservation, lookup_available_seats, change_seat
Gateway tools: check_flight_status (via Bedrock AgentCore Gateway MCP, added later)

References:
- BedrockAgentCoreApp: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-toolkit.html
- @app.websocket: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-websocket.html
- @app.entrypoint: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/using-any-agent-framework.html
- Strands Agent: https://strandsagents.com/docs/user-guide/concepts/agents/agent-loop/
- agentcore-cli local dev: https://github.com/aws/agentcore-cli/blob/main/docs/local-development.md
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

# AI security and compliance: See COMPLIANCE.md for input validation controls, legal approvals, and bias documentation.

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Tools — local tools only for now, gateway tools added after agentcore deploy
# ---------------------------------------------------------------------------
tools = [lookup_reservation, lookup_available_seats, change_seat]

# ---------------------------------------------------------------------------
# Strands Agent — Claude Haiku 4.5 for low-latency voice and SMS interactions
# Reference: https://strandsagents.com/docs/user-guide/concepts/agents/agent-loop/
# ---------------------------------------------------------------------------
model = BedrockModel(
    model_id="us.anthropic.claude-haiku-4-5-20251001-v1:0",
    region_name=os.environ.get("AWS_REGION", "us-east-1"),
)

agent = Agent(model=model, system_prompt=SYSTEM_PROMPT, tools=tools)


def _sanitize_prompt(prompt: str) -> str:
    """Validate and sanitize user prompt input.

    For production, configure Amazon Bedrock Guardrails for content filtering,
    PII detection, and prompt attack prevention.
    """
    if not prompt or not isinstance(prompt, str):
        raise ValueError("Prompt must be a non-empty string")
    if len(prompt) > 10000:
        raise ValueError("Prompt exceeds 10000 character limit")
    return prompt.strip()


# ---------------------------------------------------------------------------
# BedrockAgentCoreApp
# Reference: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-toolkit.html
# ---------------------------------------------------------------------------
app = BedrockAgentCoreApp()


@app.websocket
async def websocket_handler(websocket, context):
    """Bidirectional streaming handler for voice calls via ConversationRelay.

    WebSocket protocol (ConversationRelay ↔ Agent):
      Client sends:
        {"type": "setup", "callSid": "...", "from": "+1...", "to": "+1..."}
        {"type": "prompt", "voicePrompt": "user speech text"}
        {"type": "interrupt"}
        {"type": "end"}
      Agent responds:
        {"type": "text", "token": "partial text", "last": false}  ← streaming tokens
        {"type": "text", "token": "final text",   "last": true}   ← end of response

    Streaming: uses agent.stream_async() to yield tokens as they arrive from Bedrock.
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
            logger.info(f"WS message: type={msg_type}, keys={list(data.keys())}")

            if msg_type == "prompt":
                raw_text = data.get("voicePrompt", "") or data.get("text", "")
                try:
                    user_text = _sanitize_prompt(raw_text)
                except ValueError:
                    continue

                # Channel context — explicit from TAC server payload, defaults to voice.
                # The system prompt includes both Voice and SMS channel rules;
                # "Current channel" tells the model which rules to follow.
                channel = data.get("channel", "voice")
                logger.info(f"[{channel}] prompt received, length={len(user_text)}")

                # Enrich system prompt with channel + Conversation Memory context.
                # memoryContext is sent by the TAC server from Conversation Memory Recall.
                # Setting agent.system_prompt (not agent.messages) avoids
                # polluting conversation history or downstream memory systems.
                agent.system_prompt = SYSTEM_PROMPT + f"\n\nCurrent channel: {channel}"
                memory_context = data.get("memoryContext")
                if memory_context:
                    agent.system_prompt += "\n\n" + memory_context
                    logger.info(f"Memory context: {len(memory_context)} chars")

                # Stream tokens as they arrive from Bedrock via agent.stream_async()
                # Reference: https://strandsagents.com/docs/user-guide/concepts/streaming/async-iterators/
                stream_start = time.time()
                first_token_time = None

                try:
                    async for event in agent.stream_async(user_text):
                        if "data" in event:
                            token = event["data"]
                            if first_token_time is None:
                                first_token_time = time.time()
                                ttft = first_token_time - stream_start
                                logger.info(f"TTFT (time to first token): {ttft:.2f}s")
                            await websocket.send_json({"type": "text", "token": token, "last": False})

                        # Tool call started — first chunk only (input == "")
                        elif event.get("type") == "tool_use_stream":
                            tool = event.get("current_tool_use", {})
                            if tool.get("input") == "":
                                tool_name = tool.get("name", "unknown")
                                logger.info(f"Tool call: {tool_name}")
                                await websocket.send_json({"type": "tool_start", "tool": tool_name})

                        # Tool result returned
                        elif "message" in event:
                            msg = event["message"]
                            if msg.get("role") == "user":
                                for block in msg.get("content", []):
                                    if "toolResult" in block:
                                        tr = block["toolResult"]
                                        status = tr.get("status", "success")
                                        tool_id = tr.get("toolUseId", "")
                                        logger.info(
                                            f"Tool result: toolUseId={tool_id}, status={status}"
                                        )
                                        await websocket.send_json(
                                            {
                                                "type": "tool_result",
                                                "toolUseId": tool_id,
                                                "status": status,
                                            }
                                        )

                        # Bedrock invocation metadata (latency + token usage)
                        elif "event" in event:
                            chunk = event["event"]
                            if "metadata" in chunk:
                                logger.info(f"Bedrock invocation: {chunk['metadata']}")

                        # Final result — total agent response time
                        elif "result" in event:
                            total_time = time.time() - stream_start
                            logger.info(f"Agent total response time: {total_time:.1f}s")
                except Exception as e:
                    logger.error(f"Agent streaming error: {e}", exc_info=True)
                    await websocket.send_json({"type": "text", "token": "I'm sorry, I encountered an error. Please try again.", "last": True})
                    continue

                # Signal end of response — browser TTS starts speaking on last=true
                await websocket.send_json({"type": "text", "token": "", "last": True})

            elif msg_type == "setup":
                logger.info(f"Setup: from={data.get('from', 'unknown')}")

            elif msg_type == "interrupt":
                # Known limitation: Interrupt handling.
                # The TAC server (tac_server/main-local.py) forwards interrupts with:
                #   {"type": "interrupt", "utterance_until_interrupt": "..."}
                #
                # Current limitation: this message sits in the WebSocket buffer
                # until stream_async() finishes because the while-loop is blocked
                # on the async-for. To fix this, the prompt handler needs to run
                # streaming and WebSocket-receive concurrently using asyncio.wait()
                # so the interrupt can cancel the stream_async() task.
                #
                # This will be addressed in the main.py rewrite alongside session
                # isolation (per-connection agent instances).
                utterance = data.get("utterance_until_interrupt", "")
                logger.info(f"Interrupt received: utterance_length={len(utterance)}")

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

    # Channel context — explicit from TAC server payload, defaults to sms (HTTP = SMS path).
    channel = payload.get("channel", "sms")

    # Enrich system prompt with channel + Conversation Memory context (same pattern as @app.websocket).
    agent.system_prompt = SYSTEM_PROMPT + f"\n\nCurrent channel: {channel}"
    memory_context = payload.get("memoryContext")
    if memory_context:
        agent.system_prompt += "\n\n" + memory_context
        logger.info(f"Memory context: {len(memory_context)} chars")

    logger.info(f"Entrypoint [{channel}]: prompt received, length={len(prompt)}")

    result = await asyncio.to_thread(agent, prompt)
    response_text = str(result) if result else ""

    return {"response": response_text}


if __name__ == "__main__":
    app.run(log_level="info")
