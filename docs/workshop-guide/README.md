# Workshop Guide: Build an Omni-Channel AI Agent

Build a live AI agent that handles voice calls and SMS with cross-channel memory — in under 50 minutes.

For architecture and full project details, see the [main README](../../README.md).

---

## What You'll Build

A production-staged omni-channel AI agent deployed on Amazon Bedrock AgentCore, connected to Twilio for voice and SMS. The agent uses conversation memory to maintain context across channels — text it first, then call, and it remembers.

---

## Pre-requisites (~5 min)

### AWS Account

1. **IAM Permissions** — Your AWS role needs permissions for CloudFormation, DynamoDB, Lambda, Bedrock AgentCore, CloudWatch, and IAM. See [infra/README.md — IAM Permissions](../../infra/README.md#iam-permissions) for the complete policy.

2. **Bedrock Model Access** — Enable Claude Haiku 4.5 in your region:
   - AWS Console → Amazon Bedrock → Model Access → Enable `us.anthropic.claude-haiku-4-5-20251001-v1:0`

> **Important:** Without model access enabled, the agent deploys successfully but invocations fail at runtime.

### Environment: Cloud9 IDE (Recommended)

1. AWS Console → Cloud9 → **Create Environment**
   - Instance type: `t3.small`
   - Timeout: `1 hour`
   - Leave rest as defaults → Create

2. Click **Open** on "Cloud9 IDE". Dismiss the welcome screen. Enlarge the terminal (drag from bottom).

3. **Increase disk size** — The default 10GB is insufficient for this project. Follow the [AWS Cloud9 resize guide](https://docs.aws.amazon.com/cloud9/latest/user-guide/move-environment-resize.html) to expand to 20GB.

4. **Verify IAM role:**
   ```bash
   aws sts get-caller-identity
   ```
   The `Arn` field shows your role. Ensure it has the [required permissions](../../infra/README.md#iam-permissions).

### Environment: Personal Laptop (Alternative)

- AWS CLI installed + credentials configured (`aws sts get-caller-identity` works)
- Node.js >= 18
- [ngrok](https://ngrok.com/) account (free tier works)

### Twilio Account

- **Account SID** and **Auth Token** (Twilio Console → Account Info)
- **Phone Number** with voice + SMS enabled (format: `+1XXXXXXXXXX`)

---

## Build (~15 min)

### Step 1: Clone and Configure

```bash
git clone https://github.com/aws-samples/sample-bedrock-agentcore-twilio-agent-connect-reference.git
cd sample-bedrock-agentcore-twilio-agent-connect-reference
cp .env.example .env
```

Edit `.env` — fill in Section 1 only (all other sections are auto-populated by `make` commands):

```bash
PROJECT_NAME=MyProject
AWS_REGION=us-east-1
DASHBOARD_PASSWORD=yourpassword

TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_AUTH_TOKEN=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_PHONE_NUMBER=+1XXXXXXXXXX
```

> **Note:** `PROJECT_NAME` must be letters and numbers only (no spaces, hyphens, or underscores). It's used as a prefix for all AWS and Twilio resources.

### Step 2: Run Setup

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

### Architecture

See the [Architecture Diagram](../../README.md#architecture) in the main README for the full system view.

### Call Flow

When a caller dials your Twilio number:
1. Twilio POSTs to your `/twiml` endpoint
2. TAC server responds with TwiML containing a ConversationRelay WebSocket URL
3. ConversationRelay (handles STT/TTS) connects to your `/ws` endpoint
4. TAC server creates a SigV4-signed bidirectional WebSocket to AgentCore Runtime
5. User utterances flow as `type=prompt` messages; agent tokens stream back for real-time TTS

### SMS Flow

SMS messages are captured by Twilio Conversation Orchestrator via capture rules. Maestro sends JSON webhooks to `/webhook`. The TAC server invokes AgentCore Runtime via HTTP (`/invocations`). Responses are sent back via Twilio's Conversations API.

### Key Code: TAC Server

**Session affinity** — Same user across channels hits the same AgentCore microVM:
```python
# tac_server/main.py — session_id determines routing
session_id = context.profile_id or context.conversation_id
ws_url, headers = agentcore_client.generate_ws_connection(
    runtime_arn=AGENTCORE_RUNTIME_ARN,
    session_id=session_id,
)
```

**Memory hydration** — Twilio Memory context formatted and injected each turn:
```python
# TAC SDK retrieves memory via memory_mode="always" (options: "always", "never", "once")
# MemoryPromptBuilder formats profile + observations + summaries
# Injected into agent system prompt:
agent.system_prompt = _build_system_prompt(channel, memory_context)
```

### Key Code: Agent (Strands SDK)

**Agent instantiation** with model, tools, and observability:
```python
# agents/support_agent/main.py
model = BedrockModel(
    model_id="us.anthropic.claude-haiku-4-5-20251001-v1:0",
    region_name=os.environ.get("AWS_REGION", "us-east-1"),
)
agent = Agent(
    model=model, system_prompt=SYSTEM_PROMPT, tools=tools,
    trace_attributes={"agent.name": "support_agent", "project": PROJECT_NAME},
)
```

**Bidirectional streaming** — Tokens sent as they arrive for low-latency TTS:
```python
async for event in agent.stream_async(user_text):
    if "data" in event:
        await websocket.send_json({"type": "text", "token": event["data"], "last": False})
```

**Gateway tools** — Governed Lambda calls via MCP:
```python
_mcp_client = MCPClient(lambda: streamablehttp_client(gateway_url))
_mcp_client.start()
tools.extend(_mcp_client.list_tools_sync())
```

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
