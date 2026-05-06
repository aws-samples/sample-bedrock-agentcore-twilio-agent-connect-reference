# Workshop Guide: Build an Omni-Channel AI Agent

Build a live AI agent that handles voice calls and SMS with cross-channel memory — in under 50 minutes.

For architecture and full project details, see the [main README](../../README.md).

---

## What You'll Build

A production-staged omni-channel AI agent deployed on Amazon Bedrock AgentCore, connected to Twilio for voice and SMS. The agent uses conversation memory to maintain context across channels — text it first, then call, and it remembers.

---

## Pre-requisites (~5 min)

### Environment: Personal Laptop

Minimum requirements:
- **Python** >= 3.10 + **[uv](https://docs.astral.sh/uv/)** (setup script attempts to auto-install)
- **Node.js** >= 18 + **npm**
- **AWS CLI** installed + credentials configured (`aws sts get-caller-identity` works)
- **[Bedrock AgentCore CLI](https://github.com/aws/agentcore-cli)** — `npm install -g @aws/agentcore@0.13.0` (setup script attempts to auto-install)
- **[ngrok](https://ngrok.com/)** — Required for local development. Creates a public tunnel to your local server so Twilio can reach it.
- **Docker** or [Finch](https://github.com/runfinch/finch) [optional] — Only needed for CloudFront/custom domain deployments

> **Note:** `make setup-environment` checks and attempts to install missing tools (uv, AgentCore CLI) automatically.

**Install ngrok:**
```bash
# macOS
brew install ngrok

# Linux
wget https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-linux-amd64.tgz
sudo tar xvzf ngrok-v3-stable-linux-amd64.tgz -C /usr/local/bin

# All platforms: https://ngrok.com/download
```

**Authenticate ngrok** (free account required — [sign up](https://dashboard.ngrok.com/signup)):
```bash
ngrok config add-authtoken <your-token>
```
Get your token at: https://dashboard.ngrok.com/get-started/your-authtoken

### Environment: Cloud9 IDE (Alternative — recommended for workshop, easy ngrok access)

If you don't have ngrok or prefer a cloud-based environment:

1. AWS Console → Cloud9 → **Create Environment**
   - Instance type: `t3.small`
   - Timeout: `1 hour`
   - Leave rest as defaults → Create

2. Click **Open** on "Cloud9 IDE". Dismiss the welcome screen. Enlarge the terminal (drag from bottom).

3. **Increase disk size** — The default 10GB is insufficient for this project. Expand to 20GB following the [AWS Cloud9 resize guide](https://docs.aws.amazon.com/cloud9/latest/user-guide/move-environment-resize.html).

4. **Verify IAM role:**
   ```bash
   aws sts get-caller-identity
   ```

5. **Install ngrok** — Follow the [install instructions above](#environment-personal-laptop) (Linux commands), then authenticate with your token.

> **Note:** Cloud9 uses temporary session credentials that expire. Refresh by running `aws sts get-caller-identity` before long-running commands. If you experience `ExpiredToken` errors during CDK deploys, configure static credentials via `aws configure`.

### Twilio Account

- **Account SID** and **Auth Token** — Twilio Console → Account Info
- **Phone Number** with voice + SMS enabled (format: `+1XXXXXXXXXX`)

> **Tip:** If you only have voice enabled, SMS features will still deploy but texts won't be delivered.

### AWS Account

1. **IAM Permissions** — Your AWS role needs permissions for CloudFormation, DynamoDB, Lambda, Bedrock AgentCore, CloudWatch, and IAM. See [infra/README.md — IAM Permissions](../../infra/README.md#iam-permissions) for the complete policy.

2. **Bedrock Model Access** — This reference architecture uses Claude Haiku 4.5 (`us.anthropic.claude-haiku-4-5-20251001-v1:0`).

   As of October 2025, Amazon Bedrock [automatically enables access](https://aws.amazon.com/about-aws/whats-new/2025/10/amazon-bedrock-automatic-enablement-serverless-foundation-models/) to serverless foundation models. However, **Anthropic models require a one-time usage form submission** before first use:
   - AWS Console → Amazon Bedrock → Model Access → Submit use case form for Anthropic models
   - Once submitted in your organization's management account, access is enabled across all member accounts

   If your account already has Anthropic model access enabled, no action is needed.

> **Important:** Without model access enabled, the agent deploys successfully but invocations fail at runtime with AccessDeniedException.

---

## Build (~15 min)

### Step 1: Clone and Configure

```bash
git clone https://github.com/aws-samples/sample-bedrock-agentcore-twilio-agent-connect-reference.git
cd sample-bedrock-agentcore-twilio-agent-connect-reference
cp .env.example .env
```

**Project structure:**
```
├── agents/support_agent/        Strands agent (deployed to AgentCore Runtime)
│   ├── main.py                  Agent entrypoint — @app.entrypoint + @app.websocket handlers
│   ├── prompts.py               System prompt — personality, rules, voice/SMS formatting
│   └── local_tools.py           DynamoDB tools — lookup_reservation, change_seat, etc.
├── tac_server/                  TAC server (connects Twilio ↔ AgentCore)
│   ├── main.py                  Server entrypoint — 6 sections, ~220 lines
│   ├── cr_config.py             ConversationRelay config — greeting, TTS/STT settings
│   └── Dockerfile               Production container image
├── dashboard/                   Demo dashboard (real-time monitoring)
├── infra/platform/              CDK stacks (DynamoDB, ECS, CloudFront)
├── scripts/                     Setup automation
├── Makefile                     All commands: make setup, make run-*, make destroy
└── .env.example                 Configuration template
```

- **`agents/support_agent/`** — Your AI agent. Runs on Bedrock AgentCore in an isolated microVM. `prompts.py` defines the agent's personality and behavioral rules. `local_tools.py` contains DynamoDB tools the agent can call. `main.py` registers the agent with AgentCore's runtime hooks.
- **`tac_server/`** — Bridges Twilio and AgentCore using TAC-AWS connector SDK. Handles webhooks, WebSocket streaming, memory injection. `cr_config.py` defines the voice greeting and ConversationRelay parameters (TTS provider, voice, speech model).
- **`infra/`** — Infrastructure as code. CDK stacks + AgentCore CLI project (generated by `make setup-aws`).

Edit `.env` — fill in Section 1 only (all other sections are auto-populated by `make` commands):

```bash
PROJECT_NAME=MyProject
AWS_REGION=us-east-1

TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_AUTH_TOKEN=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_PHONE_NUMBER=+1XXXXXXXXXX

DASHBOARD_PASSWORD=yourpassword
```

> **Note:** `PROJECT_NAME` must be letters and numbers only (no spaces, hyphens, or underscores). It's used as a prefix for all AWS and Twilio resources.

### Step 2: Run Setup

> **Cloud9 users:** Refresh your session credentials before long-running commands:
> ```bash
> aws sts get-caller-identity
> ```
> If this fails, your session has expired. Open a new Cloud9 terminal to refresh.

```bash
make setup
```

This runs three phases in sequence. You may also run them individually: `make setup-environment`, `make setup-twilio`, `make setup-aws`.

**Phase 1: `make setup-environment`** — Checks and installs prerequisites (uv, agentcore CLI via npm), validates `.env` fields, installs Python dependencies via `uv sync`.

**Phase 2: `make setup-twilio`** — Creates Twilio resources via API:
- **API Key** — TAC SDK runtime authentication
- **Memory Store** — Conversation Memory for profile traits and observations
- **Intelligence Configuration** — Real-time sentiment analysis + post-call summaries
- **Conversation Configuration** — Orchestrates Memory + Intelligence + channel capture rules

**Phase 3: `make setup-aws`** — Deploys AWS infrastructure:
- **DynamoDB tables** (Reservations + Flights) via CDK
- **Lambda function** — AgentCore Gateway tool for refund eligibility checks
- **Bedrock AgentCore Runtime** — Agent + Memory + Gateway deployed via AgentCore CLI
- **IAM policies** scoped to the agent role for DynamoDB access
- **Seeds DynamoDB** with test reservation and flight data

Expected output (key success indicators):
```
[INFO]   agentcore CLI installed: 0.13.0
[INFO] Memory Store created: mem_store_xxxxx
[INFO] Conversation Configuration created: conv_configuration_xxxxx
 ✅  MyProject-Data
✓ Deployed to 'default' (stack: AgentCore-MyProject-default)
Agents
  support_agent: Deployed - Runtime: READY
[INFO] AWS setup complete.
[INFO] Next: make run-ngrok (or make run-cloudfront / make run-custom-domain)
```

> **Note:** All `make` commands are idempotent — safe to re-run if interrupted.

**Verify AgentCore deployment:**
```bash
cd infra/YOUR_PROJECT_NAME/
agentcore status
cd ../..
```

Expected:
```
Agents
  support_agent: Deployed - Runtime: READY
Memories
  shared: Deployed
Gateways
  gateway: Deployed (1 target)
```

---

## Verify (~3 min)

### Step 3: Check Status

**Check `.env`** — Sections 2 and 3 should now have resource ARNs and IDs populated.

**AWS Console** — Navigate to CloudFormation → see your stacks. Check the Resources tab for each.

**AgentCore CLI:**
```bash
cd infra/YOUR_PROJECT_NAME/
agentcore status
```

Expected:
```
Agents
  support_agent: Deployed - Runtime: READY

Memories
  shared: Deployed

Gateways
  gateway: Deployed (1 target)
```

**Twilio Console** — Log in and check Conversation Orchestration to see your configurations created.

---

## Run (~7 min)

### Step 4: Start the Server

> **Cloud9 users:** Refresh credentials if your session has been idle:
> ```bash
> aws sts get-caller-identity
> ```

```bash
make run-ngrok
```

If ngrok is not installed, the command shows install instructions. Follow them, then re-run.

Once running:
```
##############################################################
#  SkyOwl Airlines - Voice AI Demo
##############################################################
#
#  TAC Server (ngrok):  https://xxxx.ngrok-free.app
#
#  Voice: Automatically configured
#  SMS:   Automatically configured
#
#  Call or text +1XXXXXXXXXX to start a conversation!
##############################################################
```

**Dashboard access** — In a separate terminal:
```bash
ngrok http 8899
```
Then access: `https://<dashboard-ngrok-url>/dashboard`

Login: username = `admin`, password = `DASHBOARD_PASSWORD` from your `.env`

> **Note:** The free version of ngrok has limited domain lifetime. If the domain expires, `Ctrl+C` and re-run `make run-ngrok`.

> **Note:** CloudWatch logs in the dashboard are only available when running via `make run-cloudfront` or `make run-custom-domain` (ECS deployment). With ngrok, the server runs locally.

---

## Demo (~10 min)

### Step 5: Try the Demo Flow

Follow the **Demo Scenario** tab on your dashboard. It has a QR code for instant SMS and step-by-step instructions for the cross-channel demo.

The key moment: text the agent first (verify identity, change a seat), then **call the same number** — the agent remembers your entire SMS conversation without re-verification.

See [Demo Scenarios](../../README.md#demo-scenarios) in the main README for seed data and conversation flow.

<!-- Screenshot: Dashboard Demo Scenario tab -->

---

## Explore (~10 min)

### Step 6: Inside the Wonder

**AWS Infrastructure tab** — View live AgentCore logs with color-coded categories:
- Turn Start/Complete with timing
- Tool calls and Bedrock invocation metadata
- TTFT (Time To First Token)

<!-- Screenshot: Dashboard AWS Infrastructure tab with colored logs -->

**Twilio Products tab** — Copy a Profile ID from the Active Conversations banner, then explore:
- Conversation Memory (traits, observations, summaries)
- Conversation Intelligence (sentiment, post-call summaries)
- Orchestration (conversation history, participants, channels)

**GenAI Observability** — Click the "GenAI Observability" button to open the CloudWatch GenAI dashboard with traces, latency distributions, and token usage metrics.

<!-- Screenshot: Dashboard Twilio Products tab -->

---

## Clean Up

```bash
make destroy
```

Destroys all created resources (Twilio first, then AWS). Confirms before deleting.

To destroy individually:
```bash
make destroy-twilio    # Twilio resources only
make destroy-aws       # All AWS resources (auto-detects what was created)
```

---

## How It Works

For the complete architecture diagram, see the [main README](../../README.md#architecture).

### Request Flow

```mermaid
sequenceDiagram
    participant User
    participant Twilio as Twilio Platform
    participant TAC as TAC Server
    participant AC as AgentCore Runtime
    participant Mem as Twilio Conversation Orchestration/Memory

    Note over User,AC: Voice Call
    User->>Twilio: Dials phone number
    Twilio->>TAC: POST /twiml
    TAC-->>Twilio: TwiML → ConversationRelay wss://.../ws
    Twilio->>TAC: WSS /ws (bidirectional audio stream)
    TAC->>Mem: Retrieve memory (profile_id)
    Mem-->>TAC: Profile traits + observations + summaries
    TAC->>AC: WSS SigV4 (session_id = profile_id)
    AC-->>TAC: Streaming tokens
    TAC-->>Twilio: Tokens → real-time TTS
    Twilio-->>User: Voice response

    Note over User,AC: SMS
    User->>Twilio: Sends SMS
    Twilio->>TAC: POST /webhook (JSON via Orchestrator)
    TAC->>Mem: Retrieve memory (profile_id)
    Mem-->>TAC: Same profile context
    TAC->>AC: HTTP /invocations (session_id = profile_id)
    AC-->>TAC: Buffered response
    TAC-->>User: SMS reply via Conversations API
```

### 1. Connection — How Twilio Reaches Your Agent

When a customer calls your Twilio phone number, Twilio sends an HTTP POST to a `/twiml` endpoint you configure. This endpoint must be publicly accessible — Twilio's servers need to reach it over the internet.

Our TAC server (`tac_server/main.py`) exposes three endpoints:
- **`/twiml`** — Returns TwiML instructing Twilio to start a ConversationRelay session
- **`/ws`** — WebSocket endpoint where ConversationRelay connects for bidirectional audio streaming (STT/TTS handled by Twilio)
- **`/webhook`** — Receives SMS and messaging events from Conversation Orchestrator

We make these endpoints publicly accessible in three ways (choose one):
- **`make run-ngrok`** — Runs the server locally, uses ngrok as a global reverse proxy (easiest for development)
- **`make run-cloudfront`** — Deploys to ECS Fargate behind an ALB with Amazon CloudFront (no custom domain needed)
- **`make run-custom-domain`** — Same as CloudFront but with your own domain via Route 53 + ACM certificates

All three `make run-*` commands automatically configure Twilio's webhooks to point at the deployed domain — no manual Twilio Console steps needed.

**For SMS:** Twilio's Conversation Orchestrator captures inbound messages based on your Conversation Configuration capture rules and sends them as JSON webhooks to your `/webhook` endpoint. The TAC SDK handles this routing transparently.

### 2. Validation — Ensuring Requests Are Legitimate

Every request from Twilio includes an `X-Twilio-Signature` header — an HMAC-SHA1 signature computed over the request URL and body using your Auth Token as the key. This prevents forged requests from triggering LLM invocations.

The TAC SDK validates signatures automatically on all webhook routes (`/twiml`, `/webhook`, `/ws`). Behind CloudFront or an ALB, proxy headers (`X-Forwarded-Host`, `X-Forwarded-Proto`) can be incorrect, causing validation to fail. The `ALBForwardedHeadersMiddleware` (from `twilio-agent-connect-aws`) fixes these headers before validation runs:

```python
from tac_aws.server.middleware import ALBForwardedHeadersMiddleware
server.app.add_middleware(ALBForwardedHeadersMiddleware, public_domain=PUBLIC_DOMAIN)
```

This single line ensures webhook validation works correctly across all deployment modes (ngrok, CloudFront, custom domain).

### 3. AgentCore Runtime — One MicroVM Per Session

Once a valid request arrives, the TAC server invokes Amazon Bedrock AgentCore Runtime. Each unique `session_id` creates a new **isolated microVM instance** — your agent code runs in its own sandboxed environment with a 15-minute idle timeout.

**Dual-runtime pattern** — The TAC server uses two invocation paths, each optimized for its channel:

| Channel | Runtime | Why |
|---------|---------|-----|
| **Voice** | WebSocket (bidirectional streaming) | Tokens stream as they're generated → real-time TTS. ~50ms perceived latency. Interrupts supported. |
| **SMS** | HTTP (`/invocations`) | Buffered response. Reliability over speed — SMS doesn't need token streaming. |

Voice demands low latency because the user is waiting in real-time — silence feels unnatural. SMS is asynchronous by nature — the user doesn't hear silence while waiting. The dual-runtime pattern optimizes for both without compromise.

```python
# Voice: WebSocket factory — creates a SigV4-signed persistent connection (pooled per session)
async def create_websocket(context: ConversationSession):
    ws_url, headers = agentcore_client.generate_ws_connection(
        runtime_arn=AGENTCORE_RUNTIME_ARN,
        session_id=context.profile_id or context.conversation_id,
    )
    return await websockets.connect(ws_url, extra_headers=headers)

# SMS: HTTP invocation — buffered response via boto3
def invoke_agent_http(context, user_message, memory_context):
    return agentcore_http_client.invoke_agent_runtime(
        agentRuntimeArn=AGENTCORE_RUNTIME_ARN,
        runtimeSessionId=context.profile_id or context.conversation_id,
        payload=json.dumps({"prompt": user_message, "channel": context.channel}).encode(),
    )
```

The TAC connector routes automatically: voice messages go over WebSocket, SMS goes over HTTP. Both paths use the same `session_id` — so switching channels mid-conversation connects to the same agent instance.

### 4. Session Pinning with Profile ID

The `session_id` determines which microVM instance handles the request:

```python
session_id = context.profile_id or context.conversation_id
```

**Why `profile_id`?** Twilio's Conversation Memory identifies callers by phone number and assigns a persistent `profile_id`. The same person calling or texting — regardless of channel — gets the same `profile_id`. This means:

- **Same user, same microVM** — Voice call and SMS from the same phone number route to the same agent instance
- **Cross-channel continuity** — Text the agent, verify your identity, change a seat. Then call — the agent already knows who you are
- **Isolated sessions** — Different users never share an agent instance, even if they call simultaneously

The fallback to `conversation_id` handles edge cases where profile lookup hasn't resolved yet (first message from an unknown number).

### 5. Memory — Cross-Channel Context

The TAC SDK retrieves memory from Twilio's Conversation Memory API based on the `memory_mode` configuration:

```python
voice_config=VoiceChannelConfig(memory_mode="always")
sms_config=SMSChannelConfig(memory_mode="always")
```

`memory_mode` options:
- `"always"` — Retrieve memory every turn (recommended for context-rich agents)
- `"once"` — Retrieve memory at conversation start, cache for the session
- `"never"` — Skip memory retrieval

**What's retrieved each turn:**
- **Profile traits** — Name, loyalty status, preferences (e.g., "prefers window seats")
- **Observations** — Facts extracted from past conversations (e.g., "allergic to peanuts")
- **Summaries** — Condensed history of prior interactions

The TAC SDK's MemoryPromptBuilder formats this into structured context and passes it to your agent. The agent injects it into its system prompt each turn — so the LLM always has the customer's full history available.

**Memory grows automatically:** After each conversation, Twilio's Conversation Intelligence analyzes the transcript, extracts new observations, and writes them back to Conversation Memory. The next time that customer calls, the agent has richer context.

### 6. Observability — Built-in with AgentCore

Amazon Bedrock AgentCore provides production observability out of the box:

- **Structured logs** — Agent turn start/complete, tool calls, model invocations (CloudWatch Logs)
- **Distributed traces** — End-to-end request tracing with OpenTelemetry (CloudWatch GenAI Dashboard)
- **Metrics** — TTFT (Time To First Token), token usage, latency distributions

On the Twilio side, Conversation Intelligence provides:
- **Real-time sentiment** — Positive/negative/neutral detected during the call
- **Post-call summaries** — Automated conversation summaries written to Memory

Access observability via the demo dashboard's **AWS Infrastructure** tab, which shows color-coded CloudWatch logs with Turn Start/Complete timing, TTFT, and Bedrock invocation metadata.

### 7. Tool Calls — Local and Gateway

The agent has two types of tools:

**Local tools** — Defined with `@tool` decorator, run inside the agent's microVM with direct DynamoDB access:
```python
@tool
def lookup_reservation(confirmation_code: str) -> dict:
    """Look up a reservation by confirmation code."""
    response = table.get_item(Key={"confirmation_code": confirmation_code})
    return response.get("Item", {})
```

**AgentCore Gateway tools** — Governed Lambda calls via MCP (Model Context Protocol). The Gateway provides IAM policy enforcement, audit trails, and shared tool access across agents:
```python
_mcp_client = MCPClient(lambda: streamablehttp_client(gateway_url))
_mcp_client.start()
tools.extend(_mcp_client.list_tools_sync())  # Adds check_refund_eligibility
```

**When to use which:**
| Type | Use Case | Example |
|------|----------|---------|
| **Local tools** | Agent-specific, fast, direct data access | `lookup_reservation`, `change_seat` |
| **Gateway tools** | Governed logic, audit trail, shared across agents | `check_refund_eligibility` |

### AgentCore CLI

The [Bedrock AgentCore CLI](https://github.com/aws/agentcore-cli) manages the agent lifecycle. The project lives at `infra/{PROJECT_NAME}/` (generated by `make setup-aws`). Useful commands:

```bash
cd infra/YOUR_PROJECT_NAME/
agentcore status                        # Deployment status
agentcore logs --runtime support_agent  # Stream live logs
agentcore deploy                        # Redeploy after code changes
agentcore traces                        # View execution traces
```

---

## Troubleshooting

| Issue | Fix |
|-------|-----|
| `agentcore CLI installation failed` | Run manually: `sudo npm install -g @aws/agentcore@0.13.0` |
| Bedrock invocation fails (AccessDenied) | Enable model access: Bedrock Console → Model Access → Claude Haiku 4.5 |
| Dashboard returns 403 | WAF rate limit — wait 5 minutes, then refresh |
| Expired AWS credentials (Cloud9) | Restart `make run-ngrok` (picks up fresh credentials) |
| ngrok domain expired | `Ctrl+C` and re-run `make run-ngrok` (gets new domain) |
| Disk space full (Cloud9) | Expand EBS: [resize guide](https://docs.aws.amazon.com/cloud9/latest/user-guide/move-environment-resize.html) |
| `CDK synth failed` | Delete and recreate: `rm -rf infra/PROJECT_NAME/ && make setup-aws` |
| DynamoDB access denied at runtime | Run `make setup-aws` again (re-applies IAM policy in Step 4) |
