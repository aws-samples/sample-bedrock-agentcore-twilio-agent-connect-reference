# SkyOwl Airlines — Twilio TAC + AWS AgentCore

Build production-ready voice AI agents with [Twilio Agent Connect (TAC)](https://github.com/twilio/twilio-agent-connect-python) and [AWS Bedrock AgentCore](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/). This reference architecture demonstrates low-latency, WebSocket-based bidirectional voice streaming with customer memory, conversation orchestration, and real-time intelligence.

## Prerequisites

- [Python >= 3.10](https://python.org) + [UV](https://docs.astral.sh/uv/) — `curl -LsSf https://astral.sh/uv/install.sh | sh`
- [Node.js >= 18](https://nodejs.org) + npm
- [AgentCore CLI v0.6.0+](https://github.com/aws/agentcore-cli) — `npm install -g @aws/agentcore@0.6.0`
- [AWS CLI](https://aws.amazon.com/cli/) configured with credentials
- Git access to [TAC Python SDK](https://github.com/twilio/twilio-agent-connect-python) (private beta)
- [Docker](https://docker.com) or [Finch](https://github.com/runfinch/finch) — only for PROD flow

`make setup` will auto-install UV and AgentCore CLI if missing.

## Quick Start

```bash
cp .env.example .env              # Fill in Section 1 (Twilio creds, project name)
make setup                        # Check prereqs + install dependencies
make setup-agentcore              # Deploy agents to AgentCore Runtime
make setup-twilio-tac             # Create Twilio resources (Memory, CI, Maestro)
make deploy-application           # DynamoDB tables + IAM + seed data

# Choose how to run:
make dev-all                      # DEV-local: agent + TAC server + test client
make prod-ngrok                   # PROD-ngrok: real Twilio calls via ngrok
make prod                         # PROD: full production (ECS + ALB + Route53)
```

Run `make help` for all available targets.

## Try It Out

The demo comes seeded with 3 passengers on a delayed SkyOwl Airlines flight:

| Passenger | Confirmation | Loyalty | Flight |
|-----------|-------------|---------|--------|
| Richard Hendricks | SKY111 | Platinum | OWL-101 (SFO → JFK, delayed) |
| Monica Hall | SKY222 | Gold | OWL-101 (SFO → JFK, delayed) |
| Erlich Bachman | SKY333 | Guest | OWL-101 (SFO → JFK, delayed) |

OWL-202 flies the same route next week — the rebooking option.

**Things to try:**

- "Hi, I'd like to check my reservation. Confirmation code SKY111, last name Hendricks."
- "What's the status of flight OWL-101?"
- "What seats are available on my flight?"
- "Can you change my seat to 14B?"

See [agents/README.md](agents/README.md#demo-scenarios) for more scenarios.

## Architecture

```
Phone ←—— voice ——→ Twilio ConversationRelay ←—— ws ——→ TAC Server ←—— ws ——→ AgentCore Runtime ←——→ Agent
```

**Twilio ConversationRelay**
- STT/TTS (speech-to-text, text-to-speech)
- WebSocket lifecycle management

**TAC Server** — Voice channel (WebSocket handling) between Twilio and AgentCore
- Includes
    - Conversation Memory (Memora) — customer recall across calls
    - Conversation Orchestrator (Maestro) — conversation lifecycle
    - Conversation Intelligence — real-time sentiment + summaries
- Deploy
    - ECS Fargate behind ALB (PROD)
    - Local machine via ngrok (PROD-ngrok)
    - Local machine with test client (DEV-local)

**AgentCore Runtime** — Hosts Strands AI agents on AWS
- Agents
    - Voice Concierge — front-door customer service (lookup, seat change, flight status)
    - Refund Manager — backend refund processing (coming soon)
- Tools
    - Local tools (DynamoDB — reservations, flights)
    - Gateway tools (coming soon)
- Deploy
    - AWS Bedrock AgentCore Runtime (PROD, PROD-ngrok)
    - Local via `agentcore dev` (DEV-local)

## Development Flows

Three independent ways to run. Can use any or all simultaneously.

- **DEV-local** (`make dev-all`) — Agent + TAC server locally on port 8010. Test client in browser. Fastest iteration.
- **PROD-ngrok** (`make prod-ngrok`) — Real Twilio calls via ngrok on port 8000. Server runs locally. Ideal for workshops.
- **PROD** (`make prod`) — Full production on ECS Fargate behind ALB + Route53.

See [AGENTS.md](AGENTS.md#development-flows) for the full comparison table.

## Project Structure

```
agents/              Agent source code (voice_concierge, refund_manager)
tac_server/          Production TAC server + Dockerfile
local_dev/           Test client + local TAC server (DEV-local flow)
infra/platform/      CDK stacks (DynamoDB, ECR, ECS + ALB + R53)
scripts/             Setup, deploy, and utility scripts
```

See each folder's README for details, or [AGENTS.md](AGENTS.md) for the complete workspace guide.

## Make Targets

```
make help             Show all targets

Setup:    setup → setup-agentcore → setup-twilio-tac → deploy-application
Run:      dev-all | prod-ngrok | prod
Utilities: deploy-image, deploy-custom-domain, destroy
```

## Useful Commands

```bash
# Check agent deployment status
cd infra/{PROJECT_NAME} && agentcore status

# Invoke deployed agent
cd infra/{PROJECT_NAME} && agentcore invoke "Hello" --runtime voice_concierge --stream

# Redeploy after agent code changes
cd infra/{PROJECT_NAME} && agentcore deploy -y

# PROD-ngrok manual flow (without make prod-ngrok):
# Terminal 1 — start ngrok first to get the public URL
ngrok http 8000
# Note the forwarding URL, e.g.: https://a1b2c3d4.ngrok-free.app

# Terminal 2 — start TAC server with the ngrok domain (strip https://)
TWILIO_TAC_VOICE_PUBLIC_DOMAIN=a1b2c3d4.ngrok-free.app uv run python -m tac_server.main

# Local testing (no real Twilio calls)
TWILIO_TAC_VOICE_PUBLIC_DOMAIN=localhost:8000 uv run python -m tac_server.main
```
