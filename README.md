# Twilio Agent Connect + Amazon Bedrock AgentCore Reference Architecture

### Blueprint to build omni-channel AI agents with Twilio on AWS

> End-to-end reference for building production-ready omni-channel AI agents using Twilio's AWS-TAC connector SDK and Amazon Bedrock AgentCore: AWS's recommended, fully managed way to build, deploy, and scale AI agents on AWS. Demonstrated through SkyOwl Airlines — an omni-channel customer service agent with Twilio Conversation Memory, Conversation Orchestration, and real-time Conversation Intelligence.

## Architecture

```mermaid
graph LR
    classDef twilio fill:#FFF,stroke:#F22F46,stroke-width:2px,color:#121C2D
    classDef aws fill:#FFF,stroke:#FF9900,stroke-width:2px,color:#121C2D
    classDef awsSub fill:#FFF,stroke:#FF9900,stroke-width:1.5px,color:#606B85,stroke-dasharray:4 2
    classDef caller fill:#F5F5F5,stroke:#8891AA,stroke-width:1.5px,color:#121C2D

    Caller((Caller<br/>Voice / SMS)):::caller

    subgraph TwilioRegion[" Twilio "]
        direction TB
        CR[ConversationRelay<br/>STT / TTS]:::twilio
        CO[Conversation Orchestrator]:::twilio
        CM[Conversation Memory]:::twilio
        CI[Conversation Intelligence]:::twilio
    end

    subgraph AWSRegion[" AWS "]
        direction TB

        subgraph Endpoint["Public Endpoint Domain"]
            direction LR
            CFD["Amazon CloudFront<br/>make run-cloudfront"]:::aws
            R53["Amazon Route 53 + ACM<br/>make run-custom-domain"]:::aws
            NGR["ngrok + Local TAC Server<br/>make run-ngrok"]:::aws
        end

        subgraph Server["Amazon ECS on Fargate"]
            direction LR
            ALB[Application Load Balancer]:::aws
            TAC[TAC Server<br/>AWS-TAC Connector]:::aws
        end

        subgraph AC["Amazon Bedrock AgentCore"]
            direction LR
            RT[AgentCore Runtime<br/>support_agent]:::aws
            ACMEM[Bedrock AgentCore Memory<br/>STM / LTM]:::awsSub
            GW[Bedrock AgentCore Gateway<br/>MCP Tools]:::awsSub
        end

        DDB[(Amazon DynamoDB)]:::aws
    end

    Caller -->|Voice / SMS| CR
    CR -.->|WSS| CFD
    CR -.->|WSS| R53
    CR -.->|WSS| NGR
    CFD --> ALB
    R53 --> ALB
    ALB --> TAC
    TAC -.->|"WSS SigV4"| RT
    NGR -.->|"WSS SigV4"| RT
    TAC -->|HTTPS| CO
    TAC -->|HTTPS| CM
    CO -->|HTTPS| CI
    RT --> ACMEM
    RT -.-> GW
    RT --> DDB

    style TwilioRegion fill:#FEF2F3,stroke:#F22F46,stroke-width:1.5px,color:#F22F46
    style AWSRegion fill:#FFF8F0,stroke:#FF9900,stroke-width:1.5px,color:#FF9900
    style Endpoint fill:#FFF5E6,stroke:#FF9900,stroke-width:1px,stroke-dasharray:4 2,color:#FF9900
    style Server fill:#FFF5E6,stroke:#FF9900,stroke-width:1px,stroke-dasharray:4 2,color:#FF9900
    style AC fill:#FFF5E6,stroke:#FF9900,stroke-width:1px,stroke-dasharray:4 2,color:#FF9900
```

**Arrows:** Solid = HTTP/HTTPS | Dotted = WebSocket

Hello World agents are simple. Building low-latency, production-scale, customer-facing agents is hard. Twilio makes building omni-channel conversational agents easy — the AWS-TAC connector SDK provides a unified way to interact with multiple communication channels, protocol handling, STT/TTS choices via ConversationRelay with interrupt handling, and user traits via Conversation Memory. Amazon Bedrock AgentCore is a fully managed agentic platform for building, deploying, and operating agents securely at scale with no infrastructure management needed — enterprise-grade security, dynamic scaling, monitoring, policy guardrails, and gateway tools via Lambda or MCP, with any framework and model.

This repository shows integration patterns for Twilio + AWS: customer memory handling, deploying agents on managed Amazon Bedrock AgentCore, use of the Bedrock AgentCore CLI, local and gateway tool use, CDK stacks for all AWS resources, and documented architectural decisions that developers can reason through in code.

For detailed call flow and infrastructure diagrams, see [docs/architecture.md](docs/architecture.md).

## ⚠️ Security & Production Readiness

This is a reference architecture for developer education, not production-hardened infrastructure. All publicly-accessible endpoints are protected: inbound Twilio webhooks (`/twiml`, `/webhook`, `/conversation-relay-callback`) require valid `X-Twilio-Signature` HMAC — forged requests are rejected with 403 before any LLM invocation occurs. The dashboard requires HTTP Basic Auth (set `DASHBOARD_PASSWORD` in `.env`, falls back to `TWILIO_API_KEY`). AWS WAF rate limiting (200 requests per 5 minutes per IP) is enforced on both CloudFront and ALB to prevent volumetric attacks.

For production deployments: restrict WAF source IPs to [Twilio's published IP ranges](https://www.twilio.com/docs/sip-trunking/ip-addresses), configure Amazon Bedrock Guardrails for content filtering, and migrate secrets to AWS Secrets Manager. See [SECURITY.md](SECURITY.md) for the full threat model, shared responsibility breakdown, and production recommendations.

## Key Highlights

| # | Highlight | Description |
|---|-----------|-------------|
| 1 | **Twilio + AWS Integration Patterns** | Blueprint architecture with Twilio AWS-TAC connector SDK and Amazon Bedrock AgentCore. Usable as a starting point for building omni-channel agents. |
| 2 | **Amazon Bedrock AgentCore** | Bedrock AgentCore CLI for project creation, agent deployment, and management. Shows suggested directory structure, CDK auto-vending, local and gateway tool usage. Implements bidirectional WebSocket on Bedrock AgentCore for low-latency voice streaming. |
| 3 | **Twilio Agentic Products** | Uses Conversation Orchestration, Conversation Memory, Conversation Intelligence, and ConversationRelay. Shows recommended integration patterns for smoother integration with Amazon Bedrock AgentCore. See [docs/architecture.md](docs/architecture.md). |
| 4 | **Purpose-Built Agent** | Support agent (Claude Haiku + DynamoDB tools) for voice and SMS customer service, built on Strands Agents SDK. |
| 5 | **CDK-First Infrastructure** | Three development flows (ngrok, CloudFront, custom domain), each with complete CDK stacks. Deploy or destroy with a single command. |

## Prerequisites

- [AWS account](https://aws.amazon.com/) with [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/install-cliv2.html) installed
- [Twilio account](https://www.twilio.com/try-twilio) with a phone number for voice calls (and optionally SMS)
- Twilio [AWS-TAC connector SDK](https://github.com/twilio/aws-twilio-agent-connect-python) (private beta — requires access to twilio-innovation GitHub org)
- [Bedrock AgentCore CLI](https://github.com/aws/agentcore-cli) (>= 0.6.0)
- [Docker](https://docker.com) or [Finch](https://github.com/runfinch/finch) (for CloudFront and custom domain flows)
- [UV](https://docs.astral.sh/uv/) + Python >= 3.10
- [Node.js](https://nodejs.org/) >= 18
- [ngrok](https://ngrok.com/) (optional — for local development)

`make setup-environment` checks and attempts to install missing technical prerequisites.

## Quick Start

```bash
cp .env.example .env              # Fill in required env vars (Section 1)
make setup-environment             # Checks prerequisites, attempts to install missing tools
make setup-twilio                  # Creates Twilio resources via API. Auto-populates Twilio env vars
make setup-aws                     # Deploys Bedrock AgentCore agents + DynamoDB. Auto-populates AWS env vars

# Choose one development flow
make run-ngrok                     # Requires ngrok. Easiest. Generates ngrok domain
make run-cloudfront                # Requires Docker/Finch. Generates CloudFront domain
make run-custom-domain             # Requires Route 53 hosted zone. Registers custom domain with certs

# Cleanup
make destroy-aws                   # Tear down ALL AWS resources
make destroy-twilio                # Tear down Twilio resources

# Additional utilities
make destroy-cloudfront            # Remove only the CloudFront stack
make destroy-custom-domain         # Remove only the Custom Domain stack
```

## Demo Scenarios

### Seed Data

| Confirmation | Passenger | Flight | Route | Seat | Loyalty |
|-------------|-----------|--------|-------|------|---------|
| ABC123 | Jane Smith | OWL-101 (delayed) | SFO → JFK | 14A | Platinum |
| DEF456 | Alice Williams | OWL-101 (delayed) | SFO → JFK | 7C | Gold |
| PQR789 | Bob Johnson | OWL-101 (delayed) | SFO → JFK | 22B | Guest |

OWL-202 (SFO → JFK, on time) is the same route the following week — available for rebooking.

### Suggested Demo Flow

1. "My confirmation is ABC123, last name Smith" — looks up reservation
2. "What seats are available?" — queries available seats on the flight
3. "Change my seat to 14B" — updates the reservation
4. "What's the status of flight OWL-101?" — returns delayed flight status

### Cross-Channel Demo (SMS → Voice)

1. **SMS**: "Hi, can you check my reservation? Smith, ABC123"
2. **SMS**: "What seats are available? I'd like a window." — agent lists options
3. **SMS**: "Let me call you to decide."
4. **Voice**: Call the same number — agent recalls SMS context via Conversation Memory
5. **Voice**: "I was texting about changing my seat" — agent picks up where SMS left off
6. **Voice**: "Put me in 22A" — agent changes seat

### Dashboard

![SkyOwl Airlines Dashboard](docs/SkyOwl%20Airlines%20Twilio%20AWS%20Dashboard.png)

See [dashboard/README.md](dashboard/README.md) for details.

## Project Structure

```
agents/
  support_agent/            Customer service agent (Strands + Claude Haiku)
tac_server/                 TAC server — dual-runtime (WebSocket + HTTP), channel-aware
dashboard/                  Demo dashboard (DynamoDB viewer, CloudWatch logs, Twilio data)
infra/
  platform/                 CDK stacks (Data, ServerCloudFront, ServerCustomDomain)
scripts/                    Setup, deploy, and teardown scripts
docs/                       Architecture documentation
.env.example                Environment template (4 sections)
Makefile                    Developer entrypoint — all make targets
SECURITY.md                 Security documentation + production considerations
COMPLIANCE.md               GenAI compliance + third-party licenses
AGENTS.md                   Developer workspace guide
LICENSE                     MIT-0
```

## References

- [Amazon Bedrock AgentCore Developer Guide](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/)
- [Bedrock AgentCore CLI](https://github.com/aws/agentcore-cli)
- [Strands Agents SDK](https://github.com/strands-agents/sdk-python)
- [Twilio Agent Connect SDK](https://github.com/twilio/twilio-agent-connect-python) (private beta)
- [Twilio AWS-TAC Connector SDK](https://github.com/twilio/aws-twilio-agent-connect-python) (private beta)
- [Twilio ConversationRelay](https://www.twilio.com/docs/voice/twiml/connect/conversationrelay)
- [SECURITY.md](SECURITY.md) | [COMPLIANCE.md](COMPLIANCE.md) | [docs/architecture.md](docs/architecture.md)

## License

This library is licensed under the MIT-0 License. See the [LICENSE](LICENSE) file.
