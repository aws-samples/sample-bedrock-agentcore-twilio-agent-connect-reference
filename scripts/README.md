# Scripts

Setup, deploy, and utility scripts. All called via Makefile targets.

| Script | Make Target | Purpose |
|--------|-------------|---------|
| `setup.sh` | `make setup` | Check prerequisites, validate `.env`, install Python deps |
| `setup-agentcore.sh` | `make setup-agentcore` | Create AgentCore project, add BYO agents, deploy, sync ARNs |
| `setup-twilio-tac.sh` | `make setup-twilio-tac` | Create Twilio resources (API Key, Memory, CI, Maestro) |
| `sync-agentcore-env.py` | (called by setup-agentcore) | Extract deployed ARNs from `deployed-state.json` → `.env` |
| `seed_data.py` | (called by deploy-application) | Seed DynamoDB with test reservation + flight data |
| `build-wheels.sh` | (called by deploy-image) | Build TAC SDK wheel for Docker (private repo workaround) |
| `push-image.sh` | (called by deploy-image) | Docker build + push to ECR + optional ECS force-deploy |
