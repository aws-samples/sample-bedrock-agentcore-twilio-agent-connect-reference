# Twilio Agent Connect + Amazon Bedrock AgentCore Reference Architecture

**Blueprint to build omni-channel AI agents with Twilio on AWS**

> End-to-end reference for building production-ready omni-channel AI agents
> using Twilio's TAC (Sierra) platform and Amazon Bedrock AgentCore: AWS's recommended,
> fully managed way to build, deploy, and scale AI agents on AWS. Demonstrated
> through SkyOwl Airlines — a voice-first customer service agent with Twilio
> Conversation Memory, Conversation Orchestration, and real-time Conversation
> Intelligence.

## Reference Architecture

Hello World agents are simple. Building low-latency, production-scale,
customer-facing agents is hard. Twilio makes building omni-channel
conversational agents easy — the TAC SDK provides a unified way to interact
with multiple communication channels, protocol handling, STT/TTS choices via
ConversationRelay with interrupt handling, and user traits via Conversation
Memory. Amazon Bedrock AgentCore is a fully managed agentic platform for
building, deploying, and operating agents securely at scale with no
infrastructure management needed — enterprise-grade security, dynamic scaling,
monitoring, policy guardrails, and gateway tools via Lambda or MCP, with any
framework and model.

This repository shows production patterns for Twilio + AWS integration:
customer memory handling, deploying agents on managed Bedrock AgentCore, use of
the AgentCore CLI, local and gateway tool use, CDK stacks for all AWS
resources, and documented architectural decisions that developers can reason
through in code.

Built for Twilio and AWS customers evaluating these platforms, or starting with
their first voice AI agent. Simple `make` commands to run agents locally for
fast development, a complete production-ready setup on AWS, or a simpler ngrok
setup to iterate with real Twilio phone calls.

## Key Highlights

1. **Twilio + AWS Integration Patterns** — Production-ready patterns for connecting Twilio Sierra with Amazon Bedrock AgentCore, usable as a starting point for your own agents.
2. **Low-Latency Bidirectional Voice Streaming** — WebSocket-based streaming from ConversationRelay through TAC to AgentCore Runtime, optimized for voice-first interactions.
3. **Conversation Lifecycle Orchestration** — Maestro manages the full conversation lifecycle with a single `conversation_id` across any channel.
4. **Customer Memory Across Calls** — Memora recalls observations and summaries from previous interactions, injected into the agent's context automatically.
5. **Two Purpose-Built Agents** — Voice concierge (front-door, Claude Haiku + DynamoDB tools) and refund manager (backend policy engine), built on Strands Agents SDK.
6. **Three Development Flows** — Local browser testing, ngrok with real Twilio calls, and full production on ECS Fargate — all via simple `make` commands.
7. **Infrastructure as Code** — CDK stacks for DynamoDB, ECR, ECS, ALB, Route 53, and ACM. Deploy or tear down with one command.

## Prerequisites

**Required:**

- AWS account with [AWS CLI](https://aws.amazon.com/cli/) configured
- Twilio account with a phone number and TAC access (private beta)
- [Python >= 3.10](https://python.org) + [UV](https://docs.astral.sh/uv/)
- [AgentCore CLI v0.6.0+](https://github.com/aws/agentcore-cli)
- Git access to [TAC Python SDK](https://github.com/twilio/twilio-agent-connect-python) (private beta)

`make setup` will auto-install UV and AgentCore CLI if missing. AgentCore CLI requires Node.js >= 18.

**Optional:**

- [ngrok](https://ngrok.com) — for the PROD-ngrok development flow (real Twilio calls without full infrastructure)
- Custom domain (Route 53 hosted zone) + [Docker](https://docker.com) or [Finch](https://github.com/runfinch/finch) — for full production deployment

## Quick Start

```bash
git clone https://github.com/twilio/twilio-tac-agentcore-reference.git
cd twilio-tac-agentcore-reference
cp .env.example .env              # Fill in your Twilio + AWS credentials

make setup                        # Check prereqs, install dependencies
make setup-agentcore              # Deploy agents to AgentCore Runtime
make setup-twilio-tac             # Create Twilio resources (Memory, CI, Maestro)
make deploy-application           # DynamoDB tables + IAM + seed data

# Run (pick one — choose prod-ngrok if ngrok is available):
make dev-all                      # Local: agent + TAC server + browser test client
make prod-ngrok                   # Real Twilio calls, server runs locally via ngrok, auto-installs if needed
make prod                         # Production: ECS Fargate + ALB + Route 53
```

## Demo Scenarios

The demo is seeded with 3 passengers on a delayed SkyOwl Airlines flight:

| Passenger | Code | Loyalty | Flight |
|-----------|------|---------|--------|
| Richard Hendricks | SKY111 | Platinum | OWL-101 (SFO → JFK, delayed) |
| Monica Hall | SKY222 | Gold | OWL-101 (SFO → JFK, delayed) |
| Erlich Bachman | SKY333 | Guest | OWL-101 (SFO → JFK, delayed) |

OWL-202 flies the same route next week — the rebooking option.

**Try these:**

- "Confirmation code SKY111, last name Hendricks" — looks up reservation
- "What's the status of flight OWL-101?" — checks flight status (delayed)
- "What seats are available?" — lists open seats
- "Change my seat to 14B" — updates reservation and flight availability
- Call back again as the same number — Memora recognizes you from the previous call

## Project Structure

```
agents/                    Agent source code
  voice_concierge/         Front-door voice agent (Claude Haiku + DynamoDB tools)
  refund_manager/          Backend refund processor (coming soon)
tac_server/                TAC server + Dockerfile
  main.py                  FastAPI server — voice channel, Memora, Maestro, CI
  cr_config.py             ConversationRelay settings (TTS/STT, greeting)
local_dev/                 Local development tools
  local_tac_server/        Local TAC server for DEV-local flow
  test_client/             Browser-based voice test UI (Web Speech API)
infra/platform/            CDK stacks (DynamoDB, ECR, ECS + ALB + Route 53)
scripts/                   Setup, deploy, and utility scripts
```

See each folder's README for details.

## Useful Commands

```bash
$ make help
```

```
Twilio TAC + AgentCore Reference Architecture

  Setup (run once, in order):
    setup                Check prerequisites, configure .env, install dependencies
    setup-agentcore      Create AgentCore project, deploy agents, sync ARNs
    setup-twilio-tac     Create Twilio resources (Memory + CI + Maestro)
    deploy-application   DynamoDB tables + IAM policies + seed test data

  Run (choose one or any/all):
    dev-all              DEV-local: agent + TAC server locally (port 8010) + test client
    prod-ngrok           PROD-ngrok: TAC server locally (port 8000) + ngrok + deployed agents
    prod                 PROD: full production (ECS Fargate + ALB + Route 53)

  Utilities:
    deploy-image         Build + push Docker image to ECR
    deploy-custom-domain Deploy ECS + ALB + Route 53
    destroy              Tear down all AWS resources
    help                 Show all targets
```

```bash
# Check agent deployment status
cd infra/{PROJECT_NAME} && agentcore status

# Invoke deployed agent directly
cd infra/{PROJECT_NAME} && agentcore invoke "Hello" --runtime voice_concierge --stream

# Redeploy after agent code changes
cd infra/{PROJECT_NAME} && agentcore deploy -y
```

## Architecture

```
                            ┌──────────────────── Twilio ───────────────────────┐
                            │                                                   │
               voice        │  ┌─────────────────────────────────────────────┐  │
 ┌────────┐  ◄───────────►  │  │ ConversationRelay                          │  │
 │ Phone  │                 │  │  TTS: Google, Amazon Polly, ElevenLabs     │  │
 └────────┘                 │  │  STT: Google, Deepgram                     │  │
                            │  │  Interrupt handling                        │  │
                            │  └────────────────────┬────────────────────────┘  │
                            │                       │                           │
                            └───────────────────────┼───────────────────────────┘
                                                    │ ws
┌───────────────────────────────────────────────────┼────────────────────── AWS ─┐
│                                                   │                            │
│  ┌────────────────────────────────────────────────┼─────────────────────────┐  │
│  │ TAC Server (local / ngrok / ECS Fargate)       │                         │  │
│  │  · VoiceChannel (TAC SDK)                    ◄─┘                         │  │
│  │  · Conversation Memory (Memora)                                          │  │
│  │  · Conversation Orchestrator (Maestro)                                   │  │
│  │  · Conversation Intelligence                                             │  │
│  └─────────────────────────────┬────────────────────────────────────────────┘  │
│                                │ ws (presigned URL)                            │
│  ┌─────────────────────────────┼────────────────────────────────────────────┐  │
│  │ AgentCore                   ▼                                            │  │
│  │  Runtime: voice_concierge (Strands, Claude Haiku for fast responses)     │  │
│  │  Runtime: refund_manager (Nova Pro for thinking, coming soon)            │  │
│  │  Tools: lookup_reservation, lookup_available_seats, change_seat          │  │
│  │  Gateway: MCP tools (coming soon)                                        │  │
│  └─────────────────────────────┬────────────────────────────────────────────┘  │
│                                │                                               │
│  ┌─────────────────────────────┼────────────────────────────────────────────┐  │
│  │ DynamoDB                    ▼                                            │  │
│  │  · Reservations table    · Flights table                                 │  │
│  └──────────────────────────────────────────────────────────────────────────┘  │
│                                                                                │
└────────────────────────────────────────────────────────────────────────────────┘
```

See [SECURITY.md](SECURITY.md) for the security architecture, threat model, and data residency details.

### Components

| Component | What It Does | Provided By |
|-----------|-------------|-------------|
| ConversationRelay | STT/TTS bridge, WebSocket lifecycle, interrupt detection | Twilio |
| TAC (Agent Connect) | Omni-channel SDK — voice, SMS, WhatsApp channel handling | Twilio Sierra |
| Maestro | Conversation orchestrator — links Memory + CI, manages lifecycle | Twilio Sierra |
| Memora | Customer memory — observations and summaries persisted across calls | Twilio Sierra |
| Conversation Intelligence | Real-time sentiment analysis, post-call summaries | Twilio Sierra |
| AgentCore Runtime | Fully managed agent hosting, presigned WebSocket connections | AWS Bedrock |
| voice_concierge | Front-door voice agent — Claude Haiku with DynamoDB tools | Strands Agents SDK |
| refund_manager | Backend refund processor, policy engine (coming soon) | Strands Agents SDK |

## References

**AWS**
- [Amazon Bedrock AgentCore Developer Guide](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/)
- [AgentCore CLI](https://github.com/aws/agentcore-cli)
- [AgentCore CDK Construct](https://constructs.dev/packages/@aws/agentcore-cdk)
- [Strands Agents SDK](https://github.com/strands-agents/sdk-python)

**Twilio**
- [TAC Python SDK](https://github.com/twilio/twilio-agent-connect-python)
- [Conversation Memory API](https://www.twilio.com/docs/api/memory/v1)
- [Conversation Orchestrator API](https://www.twilio.com/docs/api/conversations/v2)
- [Conversation Intelligence API](https://www.twilio.com/docs/api/intelligence/v3)
- [ConversationRelay](https://www.twilio.com/docs/voice/twiml/connect/conversationrelay)

**This Repository**
- [Security & Architecture](SECURITY.md) | [Compliance](COMPLIANCE.md)
- [Agents](agents/README.md) | [TAC Server](tac_server/README.md) | [Infrastructure](infra/platform/README.md)

## License

This library is licensed under the MIT-0 License. See the [LICENSE](LICENSE) file.
