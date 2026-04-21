<!-- Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved. -->
<!-- SPDX-License-Identifier: MIT-0 -->

# TAC Server

Production [Twilio Agent Connect (TAC)](https://github.com/twilio/twilio-agent-connect-python) server. Handles WebSocket connections from Twilio ConversationRelay and forwards voice interactions to the Bedrock AgentCore Runtime agent.

## Files

- `main.py` — Production entrypoint (PROD + PROD-ngrok flows, port 8000)
- `cr_config.py` — ConversationRelay configuration (welcome greeting, voice settings)
- `_version_patch.py` — TAC SDK version compatibility patch
- `Dockerfile` — Multi-stage Docker build using wheels for private TAC SDK

## How It Works

1. Twilio receives a phone call → sends to ConversationRelay
2. TAC server responds with TwiML pointing to `wss://{domain}/ws`
3. Twilio opens a WebSocket (ConversationRelay protocol)
4. TAC server creates a Maestro conversation + retrieves Conversation Memory
5. User speech (STT by Twilio) forwarded to Bedrock AgentCore agent via presigned WebSocket
6. Agent response tokens stream back through TAC server to Twilio (TTS)

## Running

```bash
# PROD-ngrok flow (local server + ngrok)
TWILIO_TAC_VOICE_PUBLIC_DOMAIN=your.ngrok.domain uv run python -m tac_server.main

# Or use make:
make prod-ngrok
```

## Docker

The Dockerfile uses a wheels approach for the private TAC SDK:

```bash
make deploy-image    # Builds wheels, exports deps, Docker build + push to ECR
```
