# Local Development

Tools for the DEV-local flow (`make dev-all`).

## Test Client (`test_client/`)

Browser-based voice test UI. Simulates ConversationRelay using Web Speech API for STT/TTS and connects to the agent via WebSocket.

Open `test_client/index.html` in Chrome (requires microphone access).

The "Via TAC" checkbox (default: checked) routes through the local TAC server. Unchecking connects directly to the agent WebSocket.

The Twilio phone number is fetched from the TAC server's `/local-config` endpoint (reads `TWILIO_TAC_PHONE_NUMBER` from `.env`), so no phone numbers are hardcoded.

## Local TAC Server (`local_tac_server/`)

`main_local.py` — local version of the TAC server that connects to `agentcore dev` on localhost:8080 instead of the deployed AgentCore Runtime.

Runs on port 8010 (separate from production port 8000).

## Port Conventions

```
8010 — local TAC server (main_local.py, DEV-local flow)
8000 — production TAC server (main.py, PROD + PROD-ngrok flows)
8080 — agentcore dev (local agent)
```
