<!-- Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved. -->
<!-- SPDX-License-Identifier: MIT-0 -->

# Agents

Strands AI agents deployed to [AWS Bedrock AgentCore Runtime](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/).

## Voice Concierge (`voice_concierge/`)

Front-door agent for SkyOwl Airlines customer service. Handles:
- Reservation lookup (confirmation code + last name verification)
- Seat changes (checks availability, updates reservation)
- Flight status and available seats
- Handoff to refund_manager for refund requests

## Refund Manager (`refund_manager/`)

Backend agent for refund processing. Invoked by voice_concierge via agent-to-agent handoff. (Coming soon)

## How It Works

Agent code lives here in `agents/`. When you run `make setup-agentcore`, the [AgentCore CLI](https://github.com/aws/agentcore-cli) creates a project at `infra/{PROJECT_NAME}/` and references agent code via relative paths (`../../agents/voice_concierge/`).

Key commands (run from `infra/{PROJECT_NAME}/`):

```bash
agentcore dev --runtime voice_concierge --logs    # Run agent locally
agentcore deploy -y                                # Deploy to AWS
agentcore status                                   # Check deployment
agentcore invoke "Hello" --runtime voice_concierge --stream
```

See [AgentCore CLI docs](https://github.com/aws/agentcore-cli) for full command reference.

## Modifying Agents

- `prompts.py` — System prompt (personality, instructions, constraints)
- `local_tools.py` — DynamoDB tools (lookup, seat change, flight status)
- `pyproject.toml` — Python dependencies
- After changes: `agentcore deploy -y` to redeploy, or `make dev-all` for local testing

## Demo Scenarios

Seed data: 3 passengers on delayed OWL-101 (SFO → JFK, May 15). OWL-202 is the same route following week (May 22).

**Reservation lookup + seat change:**
- "My confirmation is SKY111, last name Hendricks"
- "What seats are available?" → "Change my seat to 14B"

**Flight status:**
- "What's the status of flight OWL-101?"

**Error handling:**
- Wrong confirmation code → "No reservation found"
- Wrong last name → "Last name does not match"

**Loyalty tiers:**
- Richard Hendricks (SKY111) — Platinum
- Monica Hall (SKY222) — Gold
- Erlich Bachman (SKY333) — Guest

**Not yet available:**
- Refund requests (coming soon — refund_manager agent)
- Rebooking to OWL-202 (coming soon)
