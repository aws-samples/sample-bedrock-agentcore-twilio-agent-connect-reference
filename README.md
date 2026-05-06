# Twilio Agent Connect + Amazon Bedrock AgentCore Reference Architecture

### Blueprint to build omni-channel AI agents with Twilio on AWS

> End-to-end reference for building production-ready omni-channel AI agents using Twilio's AWS-TAC connector SDK and Amazon Bedrock AgentCore: AWS's recommended, fully managed way to build, deploy, and scale AI agents on AWS. Demonstrated through SkyOwl Airlines — an omni-channel customer service agent with Twilio Conversation Memory, Conversation Orchestration, and real-time Conversation Intelligence.

## Workshop

Here for the guided workshop or looking for a quick start? Follow the **[self-paced workshop guide](docs/workshop-guide/README.md)** — build and deploy a working omni-channel AI agent in under 50 minutes, with step-by-step instructions and architecture explanations.

## Architecture

Hello World agents are simple. Building low-latency, production-scale, customer-facing agents is hard. Twilio makes building omni-channel conversational agents easy — the AWS-TAC connector SDK provides a unified way to interact with multiple communication channels, protocol handling, STT/TTS choices via Conversation Relay with interrupt handling, and user traits via Conversation Memory. [Amazon Bedrock AgentCore](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/) is a fully managed agentic platform for building, deploying, and operating agents securely at scale with no infrastructure management needed — enterprise-grade security, observability, dynamic scaling, monitoring, policy guardrails, and gateway tools via Lambda or MCP, with any framework and model.

This repository shows integration patterns for Twilio + AWS: customer memory handling, deploying agents on managed Amazon Bedrock AgentCore, use of the Bedrock AgentCore CLI, local and gateway tool use, CDK stacks for all AWS resources, and documented architectural decisions that developers can reason through in code.

For detailed call flow and infrastructure diagrams, see [docs/architecture.md](docs/architecture.md).

For detailed agent architectural and design decisions, see [agents/README.md](agents/README.md).

```mermaid
graph TB
    classDef twilio fill:#FFF,stroke:#F22F46,stroke-width:2px,color:#121C2D,font-size:14px
    classDef aws fill:#FFF,stroke:#FF9900,stroke-width:2px,color:#121C2D,font-size:14px
    classDef awsSub fill:#FFF,stroke:#FF9900,stroke-width:1.5px,color:#606B85,stroke-dasharray:4 2,font-size:14px
    classDef caller fill:#F5F5F5,stroke:#8891AA,stroke-width:1.5px,color:#121C2D,font-size:14px

    Caller((User<br/>Voice / SMS)):::caller

    subgraph TwilioRegion[" Twilio "]
        direction TB
        CR[Conversation Relay<br/>STT / TTS]:::twilio
        subgraph TwilioOrch[" "]
            direction LR
            CO[Conversation Orchestrator]:::twilio
            CI[Conversation Intelligence]:::twilio
        end
        subgraph TwilioMem[" "]
            CM[Conversation Memory]:::twilio
        end
    end

    subgraph AWSRegion[" AWS "]
        direction TB
        subgraph Endpoint["Public Endpoint Domain"]
            direction TB
            subgraph EndpointNodes[" "]
                direction LR
                CFD["Amazon CloudFront<br/>make run-cloudfront"]:::aws
                R53["Amazon Route 53 + ACM<br/>make run-custom-domain"]:::aws
                NGR["ngrok + Local TAC Server<br/>make run-ngrok"]:::aws
            end
            ALB[Application Load Balancer]:::aws
        end

        subgraph ECS["Amazon ECS on Fargate"]
            direction LR
            TAC[TAC Server — ECS Task<br/>AWS-TAC Connector]:::aws
            DASH[Demo Dashboard — ECS Task]:::aws
        end

        subgraph AC["Amazon Bedrock AgentCore"]
            direction LR
            RT[AgentCore Runtime<br/>support_agent]:::aws
            ACMEM[Bedrock AgentCore Memory<br/>STM / LTM]:::awsSub
            GW[Bedrock AgentCore Gateway<br/>MCP Tools]:::awsSub
        end

        LMB[AWS Lambda<br/>Gateway Tool]:::aws
        DDB[(Amazon DynamoDB)]:::aws
    end

    Caller -->|Voice| CR
    Caller -->|SMS| CO
    CR -.->|WSS| CFD
    CR -.->|WSS| R53
    CR -.->|WSS| NGR
    R53 --> ALB
    CFD --> ALB
    NGR --> ALB
    ALB -->|"/twiml, /ws, /webhook"| TAC
    ALB -->|"/dashboard"| DASH
    TAC -.->|"WSS SigV4 /ws"| RT
    TAC -->|"HTTP /invocations"| RT
    TAC -->|"TAC SDK API (HTTPS)"| CO
    TAC -->|"TAC SDK API (HTTPS)"| CM
    CO -->|"HTTPS webhook"| Endpoint
    CO -->|HTTPS| CI
    RT --> ACMEM
    RT --> GW
    RT --> DDB
    GW --> LMB
    LMB --> DDB

    style TwilioRegion fill:#FEF2F3,stroke:#F22F46,stroke-width:1.5px,color:#F22F46,font-weight:bold,font-size:16px
    style TwilioOrch fill:transparent,stroke:none
    style TwilioMem fill:transparent,stroke:none
    style AWSRegion fill:#FFF8F0,stroke:#FF9900,stroke-width:1.5px,color:#FF9900,font-weight:bold,font-size:16px
    style Endpoint fill:#FFF5E6,stroke:#FF9900,stroke-width:1px,stroke-dasharray:4 2,color:#FF9900
    style EndpointNodes fill:transparent,stroke:none
    style ECS fill:#FFF5E6,stroke:#FF9900,stroke-width:1px,stroke-dasharray:4 2,color:#FF9900
    style AC fill:#FFF5E6,stroke:#FF9900,stroke-width:1px,stroke-dasharray:4 2,color:#FF9900

    linkStyle default stroke:#333,stroke-width:2px
```

## ⚠️ Security & Production Readiness

This is a reference architecture demonstrating production-staged integration patterns and recommendations, however it is not a production-ready infrastructure with guardrails. Security controls are implemented for the demo environment (IAM least privilege, encryption at rest and in transit, container hardening, input validation, XSS protection, WAF rate-limiting). All publicly-accessible endpoints are protected: inbound Twilio webhooks (`/twiml`, `/webhook`, `/conversation-relay-callback`) require valid `X-Twilio-Signature` HMAC — forged requests are rejected with 403 before any LLM invocation occurs. The dashboard requires HTTP Basic Auth (set `DASHBOARD_PASSWORD` in `.env`, falls back to `TWILIO_API_KEY`). AWS WAF rate limiting (200 requests per 5 minutes per IP) is enforced on both CloudFront and ALB to prevent volumetric attacks.

For production deployments: restrict WAF source IPs to Twilio's published IP ranges, configure Amazon Bedrock Guardrails for content filtering, and migrate secrets to AWS Secrets Manager. See [SECURITY.md](SECURITY.md) for the full threat model, shared responsibility breakdown, and production recommendations.

## Key Highlights

| # | Highlight | Description |
|---|-----------|-------------|
| 1 | **Twilio + AWS Integration Patterns** | - Blueprint architecture with Twilio AWS-TAC connector SDK and Amazon Bedrock AgentCore.<br>- Usable as a starting point for building omni-channel agents with memory implementation.<br>- Demonstrates WebSocket + HTTP dual-runtime pattern, end-to-end omni-channel support with session affinity, memory prompt builder, Twilio signature validation. Same agent instance serves SMS → Voice with natural conversation continuity. |
| 2 | **Amazon Bedrock AgentCore** | - [Bedrock AgentCore CLI](https://github.com/aws/agentcore-cli) for project creation, agent deployment, agent management locally, and CDK support. Shows suggested directory structure, how to use CLI to deploy updated agents, and check complete logs.<br>- Implements bidirectional WebSocket on Bedrock AgentCore for low-latency voice streaming architecture (<600ms TTFT with tool calls). See [agents/README.md](agents/README.md) for complete implementation details. |
| 3 | **Twilio Agentic Products** | - Uses Conversation Orchestration, Conversation Memory, Conversation Intelligence, and Conversation Relay.<br>- Shows recommended integration patterns for smoother integration with Amazon Bedrock AgentCore. See [docs/architecture.md](docs/architecture.md). |
| 4 | **Purpose-Built Agent** | - [Strands Agents SDK](https://github.com/strands-agents/sdk-python) — open-source, feature-rich agent framework. Model provider agnostic (Amazon Bedrock, OpenAI, Anthropic, etc). [Strands Tools](https://strandsagents.com/docs/user-guide/concepts/tools/custom-tools/) — local tools with @tool decorator (lookup_reservation, lookup_available_seats, change_seat).<br>- [AgentCore Gateway](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-core-concepts.html) — governed Lambda tool calls via MCP (check_refund_eligibility).<br>- [AgentCore Observability](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/observability.html) — built-in logs, traces, and GenAI Dashboard. |
| 5 | **Demo Dashboard** | - Real-time conversation monitoring with CloudWatch log streaming for ECS and AgentCore.<br>- Twilio Memory, Intelligence, and Orchestration data explorer per profile.<br>- QR code for instant SMS demo, cross-channel flow guidance. |
| 6 | **CDK-First Infrastructure** | - Setup environment, Bedrock AgentCore components, DynamoDB, Lambda with CDK stacks.<br>- Three development flows (ngrok, CloudFront, custom domain), each with complete CDK.<br>- AgentCore CLI deploys and updates agents with CDK. All Twilio configuration via new APIs.<br>- Deploy or destroy with a single command. |

## Prerequisites

- [AWS account](https://aws.amazon.com/) with [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/install-cliv2.html) installed
- [Twilio account](https://www.twilio.com/try-twilio) with a phone number for voice calls (and optionally SMS)
- Twilio [Agent Connect AWS SDK](https://github.com/twilio/twilio-agent-connect-aws) — available on [PyPI](https://pypi.org/project/twilio-agent-connect-aws/)
- [Bedrock AgentCore CLI](https://github.com/aws/agentcore-cli) (>= 0.13.0)
- [Docker](https://docker.com) or [Finch](https://github.com/runfinch/finch) (for CloudFront and custom domain flows)
- [UV](https://docs.astral.sh/uv/) + Python >= 3.10
- [Node.js](https://nodejs.org/) >= 18
- [ngrok](https://ngrok.com/) (optional — for local development)

`make setup-environment` checks and attempts to install missing technical prerequisites.

## Quick Start

```bash
git clone https://github.com/aws-samples/sample-bedrock-agentcore-twilio-agent-connect-reference.git
cd sample-bedrock-agentcore-twilio-agent-connect-reference
cp .env.example .env               # Fill in required env vars (Section 1)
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
make setup                         # All setup steps: environment + Twilio + AWS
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

### Suggested Demo Flow

1. **SMS**: "Hi, can you check my reservation? Smith, ABC123"
2. **SMS**: "What seats are available? I'd like a window." — agent lists options
3. **SMS**: "Let me call you to decide."
4. **Voice**: Call the same number — agent recalls SMS context via Conversation Memory
5. **Voice**: "I was texting about changing my seat" — agent picks up where SMS left off
6. **Voice**: "Put me in 22A" — agent changes seat

### Demo Dashboard

Access the dashboard locally or on AWS infrastructure depending on the `make run-*` command used. Dashboard requires Basic Auth — username: `admin`, password: `$DASHBOARD_PASSWORD` (set in `.env`).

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
- [Twilio Agent Connect SDK](https://github.com/twilio/twilio-agent-connect-python) ([PyPI](https://pypi.org/project/twilio-agent-connect/))
- [Twilio Agent Connect AWS SDK](https://github.com/twilio/twilio-agent-connect-aws) ([PyPI](https://pypi.org/project/twilio-agent-connect-aws/))
- [Twilio Conversation Relay](https://www.twilio.com/docs/voice/twiml/connect/conversationrelay)
- [SECURITY.md](SECURITY.md) | [COMPLIANCE.md](COMPLIANCE.md) | [docs/architecture.md](docs/architecture.md)

## License

This library is licensed under the MIT-0 License. See the [LICENSE](LICENSE) file.
