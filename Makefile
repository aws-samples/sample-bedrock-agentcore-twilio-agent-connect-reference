# =============================================================================
# Twilio TAC + AgentCore Reference Architecture
# =============================================================================
# Single entrypoint for all developer operations.
# Run `make help` for available targets and workflow guidance.

# ---------------------------------------------------------------------------
# Load .env
# ---------------------------------------------------------------------------
ifneq (,$(wildcard .env))
    include .env
    export
endif

PROJECT_NAME  ?= SkyOwlTac
AWS_REGION    ?= us-east-1
AC_DIR        := $(CURDIR)/infra/$(PROJECT_NAME)
CDK_DIR       := $(CURDIR)/infra/platform

.PHONY: setup setup-agentcore setup-twilio-tac deploy-application \
        dev-all prod-ngrok prod \
        deploy-image deploy-custom-domain destroy help

.DEFAULT_GOAL := help

# =============================================================================
# Setup (run once, in order)
# =============================================================================

setup: ## Check prerequisites, configure .env, install dependencies
	@bash scripts/setup.sh

setup-agentcore: ## Create AgentCore project, deploy agents, sync ARNs to .env
	@bash scripts/setup-agentcore.sh

setup-twilio-tac: ## Create Twilio resources (Memory + CI + Maestro) and update .env
	@bash scripts/setup-twilio-tac.sh

deploy-application: ## Deploy DynamoDB tables + IAM policies + seed test data
	@echo "[INFO] Deploying Data stack: $(PROJECT_NAME)-Data"
	@cd $(CDK_DIR) && npm install --silent && npx cdk deploy $(PROJECT_NAME)-Data --require-approval never
	@echo ""
	@echo "[INFO] Seeding DynamoDB with test data..."
	@uv run python scripts/seed_data.py
	@echo ""
	@echo "[INFO] Application deployed."
	@echo "[INFO]   DynamoDB: $(PROJECT_NAME)Reservations, $(PROJECT_NAME)Flights"
	@echo ""
	@echo "[INFO] Next steps:"
	@echo "[INFO]   DEV-local flow:  make dev-all"
	@echo "[INFO]   PROD-ngrok flow: make prod-ngrok"
	@echo "[INFO]   PROD flow:       make prod"

# =============================================================================
# Run (choose one or any/all options)
# =============================================================================

dev-all: ## DEV-local: agent + TAC server locally (port 8010) + test client
	@if [ -z "$(TWILIO_TAC_CONVERSATION_SERVICE_SID)" ]; then \
		echo "[ERROR] TWILIO_TAC_CONVERSATION_SERVICE_SID is empty."; \
		echo "[ERROR] Run 'make setup-twilio-tac' first to create Twilio resources."; \
		exit 1; \
	fi
	@echo "[INFO] Starting DEV-local flow..."
	@echo "[INFO]   Agent:      http://localhost:8080 (agentcore dev)"
	@echo "[INFO]   TAC Server: http://localhost:8010 (main_local.py)"
	@echo "[INFO]   Test Client: opening local_dev/test_client/index.html"
	@echo ""
	@echo "[INFO] Press Ctrl+C to stop all processes."
	@echo ""
	@bash -c '\
		cd $(AC_DIR) && agentcore dev --runtime voice_concierge --logs & \
		AGENT_PID=$$!; \
		trap "kill $$AGENT_PID 2>/dev/null; wait $$AGENT_PID 2>/dev/null; echo; echo \"[INFO] All processes stopped.\"" EXIT INT TERM; \
		sleep 15; \
		open local_dev/test_client/index.html 2>/dev/null || true; \
		TWILIO_TAC_VOICE_PUBLIC_DOMAIN=localhost:8010 uv run python local_dev/local_tac_server/main_local.py; \
	'

prod-ngrok: ## PROD-ngrok: TAC server locally (port 8000) + ngrok + deployed agents
	@if [ -z "$(TWILIO_TAC_CONVERSATION_SERVICE_SID)" ]; then \
		echo "[ERROR] TWILIO_TAC_CONVERSATION_SERVICE_SID is empty."; \
		echo "[ERROR] Run 'make setup-twilio-tac' first to create Twilio resources."; \
		exit 1; \
	fi
	@if [ -z "$(VOICE_CONCIERGE_RUNTIME_ARN)" ]; then \
		echo "[ERROR] VOICE_CONCIERGE_RUNTIME_ARN is empty."; \
		echo "[ERROR] Run 'make setup-agentcore' first to deploy agents."; \
		exit 1; \
	fi
	@bash -c '\
		if ! command -v ngrok &>/dev/null; then \
			echo "[INFO] ngrok not found. Attempting install..."; \
			if command -v brew &>/dev/null; then \
				brew install ngrok 2>/dev/null; \
			fi; \
			if ! command -v ngrok &>/dev/null; then \
				echo "[INFO] Trying binary download for Linux..."; \
				curl -s https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-linux-amd64.tgz -o /tmp/ngrok.tgz && \
				(sudo tar xzf /tmp/ngrok.tgz -C /usr/local/bin 2>/dev/null || \
				 (mkdir -p $$HOME/.local/bin && tar xzf /tmp/ngrok.tgz -C $$HOME/.local/bin && export PATH=$$HOME/.local/bin:$$PATH)); \
				rm -f /tmp/ngrok.tgz; \
			fi; \
			if ! command -v ngrok &>/dev/null; then \
				echo "[ERROR] ngrok installation failed."; \
				echo "[ERROR] Install manually: https://ngrok.com/download"; \
				echo ""; \
				echo "[INFO] After installing ngrok, authenticate it:"; \
				echo "[INFO]   ngrok config add-authtoken <your-token>"; \
				echo "[INFO]   Get your token at: https://dashboard.ngrok.com/get-started/your-authtoken"; \
				exit 1; \
			fi; \
			echo "[INFO] ngrok installed."; \
			echo ""; \
			echo "[INFO] If not already authenticated, run:"; \
			echo "[INFO]   ngrok config add-authtoken <your-token>"; \
			echo "[INFO]   Get your token at: https://dashboard.ngrok.com/get-started/your-authtoken"; \
			echo ""; \
		fi; \
		echo "[INFO] Starting PROD-ngrok flow..."; \
		echo ""; \
		echo "[INFO] Starting ngrok tunnel on port 8000..."; \
		ngrok http 8000 --log=stdout > /tmp/ngrok.log 2>&1 & \
		NGROK_PID=$$!; \
		trap "kill $$NGROK_PID 2>/dev/null; echo; echo \"[INFO] ngrok + TAC server stopped.\"" EXIT INT TERM; \
		sleep 3; \
		NGROK_URL=$$(curl -s http://localhost:4040/api/tunnels 2>/dev/null | python3 -c "import sys,json; tunnels=json.load(sys.stdin).get(\"tunnels\",[]); print(tunnels[0][\"public_url\"].replace(\"https://\",\"\") if tunnels else \"\")" 2>/dev/null); \
		if [ -z "$$NGROK_URL" ]; then \
			echo "[ERROR] Could not get ngrok URL. Is ngrok authenticated?"; \
			echo ""; \
			echo "[INFO] Run: ngrok config add-authtoken <your-token>"; \
			echo "[INFO] Get your token at: https://dashboard.ngrok.com/get-started/your-authtoken"; \
			exit 1; \
		fi; \
		echo "[INFO] ngrok URL: https://$$NGROK_URL"; \
		echo ""; \
		echo "[INFO] Starting TAC server on http://0.0.0.0:8000..."; \
		echo "[INFO] Domain override: $$NGROK_URL"; \
		echo ""; \
		echo ""; \
		echo "[INFO] ========== Next Steps =========="; \
		echo "[INFO] 1. Configure Twilio Voice URL:"; \
		echo "[INFO]      https://$$NGROK_URL/twiml"; \
		echo "[INFO] 2. Make a phone call to your Twilio number"; \
		echo "[INFO] ================================"; \
		echo ""; \
		echo "[INFO] Press Ctrl+C to stop ngrok + TAC server."; \
		echo ""; \
		TWILIO_TAC_VOICE_PUBLIC_DOMAIN=$$NGROK_URL uv run python -m tac_server.main; \
	'

prod: ## PROD: full production deploy (runs deploy-image + deploy-custom-domain)
	@if [ -z "$(TWILIO_TAC_VOICE_PUBLIC_DOMAIN)" ]; then \
		echo "[ERROR] TWILIO_TAC_VOICE_PUBLIC_DOMAIN is empty in .env."; \
		echo "[ERROR] Set your custom domain (e.g., tac.skyowl.example.com) and re-run."; \
		exit 1; \
	fi
	@if [ -z "$(HOSTED_ZONE_ID)" ]; then \
		echo "[ERROR] HOSTED_ZONE_ID is empty in .env."; \
		echo "[ERROR] Set your Route53 hosted zone ID and re-run."; \
		exit 1; \
	fi
	@if [ -z "$(HOSTED_ZONE_NAME)" ]; then \
		echo "[ERROR] HOSTED_ZONE_NAME is empty in .env."; \
		echo "[ERROR] Set your Route53 hosted zone name and re-run."; \
		exit 1; \
	fi
	@echo "[INFO] Starting PROD deployment..."
	@echo "[INFO] Domain: $(TWILIO_TAC_VOICE_PUBLIC_DOMAIN)"
	@echo "[INFO] Hosted Zone: $(HOSTED_ZONE_NAME) ($(HOSTED_ZONE_ID))"
	@echo ""
	$(MAKE) deploy-image
	$(MAKE) deploy-custom-domain

# =============================================================================
# Utilities
# =============================================================================

deploy-image: ## Build + push Docker image to ECR (creates ECR repo on first run)
	@echo "[INFO] Deploying Container stack: $(PROJECT_NAME)-Container"
	@cd $(CDK_DIR) && npm install --silent && npx cdk deploy $(PROJECT_NAME)-Container --require-approval never
	@echo ""
	@echo "[INFO] Building TAC SDK wheel..."
	@bash scripts/build-wheels.sh
	@echo ""
	@echo "[INFO] Exporting dependencies..."
	@uv export --no-hashes --no-emit-project > requirements.txt
	@echo ""
	@echo "[INFO] Building + pushing Docker image..."
	@bash scripts/push-image.sh

deploy-custom-domain: ## Deploy ECS + ALB + Route53 (requires hosted zone + domain in .env)
	@if [ -z "$(HOSTED_ZONE_ID)" ] || [ -z "$(HOSTED_ZONE_NAME)" ]; then \
		echo "[ERROR] HOSTED_ZONE_ID or HOSTED_ZONE_NAME is empty in .env."; \
		echo "[ERROR] Fill in Section 2 of .env for custom domain deployment."; \
		exit 1; \
	fi
	@echo "[INFO] Deploying Custom Domain stack: $(PROJECT_NAME)-CustomDomain"
	@cd $(CDK_DIR) && npm install --silent && npx cdk deploy $(PROJECT_NAME)-CustomDomain --require-approval never
	@echo ""
	@echo "[INFO] Custom domain deployed: https://$(TWILIO_TAC_VOICE_PUBLIC_DOMAIN)"

destroy: ## Tear down all AWS resources (CloudFormation stacks)
	@echo "[INFO] Tearing down AWS resources..."
	@echo ""
	@# Custom Domain stack
	@if aws cloudformation describe-stacks --stack-name $(PROJECT_NAME)-CustomDomain --region $(AWS_REGION) &>/dev/null; then \
		echo "[INFO] Deleting $(PROJECT_NAME)-CustomDomain..."; \
		aws cloudformation delete-stack --stack-name $(PROJECT_NAME)-CustomDomain --region $(AWS_REGION); \
		aws cloudformation wait stack-delete-complete --stack-name $(PROJECT_NAME)-CustomDomain --region $(AWS_REGION); \
		echo "[INFO]   Deleted."; \
	else \
		echo "[INFO] $(PROJECT_NAME)-CustomDomain: not found, skipping."; \
	fi
	@# Container stack
	@if aws cloudformation describe-stacks --stack-name $(PROJECT_NAME)-Container --region $(AWS_REGION) &>/dev/null; then \
		echo "[INFO] Deleting $(PROJECT_NAME)-Container..."; \
		aws cloudformation delete-stack --stack-name $(PROJECT_NAME)-Container --region $(AWS_REGION); \
		aws cloudformation wait stack-delete-complete --stack-name $(PROJECT_NAME)-Container --region $(AWS_REGION); \
		echo "[INFO]   Deleted."; \
	else \
		echo "[INFO] $(PROJECT_NAME)-Container: not found, skipping."; \
	fi
	@# Data stack
	@if aws cloudformation describe-stacks --stack-name $(PROJECT_NAME)-Data --region $(AWS_REGION) &>/dev/null; then \
		echo "[INFO] Deleting $(PROJECT_NAME)-Data..."; \
		aws cloudformation delete-stack --stack-name $(PROJECT_NAME)-Data --region $(AWS_REGION); \
		aws cloudformation wait stack-delete-complete --stack-name $(PROJECT_NAME)-Data --region $(AWS_REGION); \
		echo "[INFO]   Deleted."; \
	else \
		echo "[INFO] $(PROJECT_NAME)-Data: not found, skipping."; \
	fi
	@# AgentCore stack
	@AGENTCORE_STACK=$$(cat "$(AC_DIR)/agentcore/.cli/deployed-state.json" 2>/dev/null | \
		python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('targets',{}).get('default',{}).get('resources',{}).get('stackName',''))" 2>/dev/null); \
	if [ -n "$$AGENTCORE_STACK" ]; then \
		echo "[INFO] Deleting AgentCore stack: $$AGENTCORE_STACK..."; \
		aws cloudformation delete-stack --stack-name "$$AGENTCORE_STACK" --region $(AWS_REGION); \
		aws cloudformation wait stack-delete-complete --stack-name "$$AGENTCORE_STACK" --region $(AWS_REGION); \
		echo "[INFO]   Deleted."; \
	else \
		echo "[INFO] AgentCore stack: not found, skipping."; \
	fi
	@echo ""
	@echo "[INFO] All AWS resources destroyed."
	@echo "[INFO]"
	@echo "[INFO] Note: Twilio resources are NOT deleted (Memory Store, CI, Maestro)."
	@echo "[INFO] To delete them, use the Twilio Console or API."
	@echo "[INFO] To remove local agentcore state: rm -rf infra/$(PROJECT_NAME)/"

help: ## Show all targets with workflow guidance
	@printf "\n"
	@printf "Twilio TAC + AgentCore Reference Architecture\n"
	@printf "\n"
	@printf "  Setup (run once, in order):\n"
	@printf "    \033[36m%-20s\033[0m %s\n" "setup"                "Check prerequisites, configure .env, install dependencies"
	@printf "    \033[36m%-20s\033[0m %s\n" "setup-agentcore"      "Create AgentCore project, deploy agents, sync ARNs"
	@printf "    \033[36m%-20s\033[0m %s\n" "setup-twilio-tac"     "Create Twilio resources (Memory + CI + Maestro)"
	@printf "    \033[36m%-20s\033[0m %s\n" "deploy-application"   "DynamoDB tables + IAM policies + seed test data"
	@printf "\n"
	@printf "  Run (choose one or any/all options):\n"
	@printf "    \033[36m%-20s\033[0m %s\n" "dev-all"              "DEV-local: agent + TAC server locally (port 8010) + test client"
	@printf "    \033[36m%-20s\033[0m %s\n" "prod-ngrok"           "PROD-ngrok: TAC server locally (port 8000) + ngrok + deployed agents"
	@printf "    \033[36m%-20s\033[0m %s\n" "prod"                 "PROD: full production deploy (runs deploy-image + deploy-custom-domain)"
	@printf "\n"
	@printf "  Utilities:\n"
	@printf "    \033[36m%-20s\033[0m %s\n" "deploy-image"         "Build + push Docker image to ECR (creates ECR on first run)"
	@printf "    \033[36m%-20s\033[0m %s\n" "deploy-custom-domain" "Deploy ECS + ALB + Route53 (requires hosted zone in .env)"
	@printf "    \033[36m%-20s\033[0m %s\n" "destroy"              "Tear down all AWS resources"
	@printf "    \033[36m%-20s\033[0m %s\n" "help"                 "Show this help"
	@printf "\n"
	@printf "  Note: dev-all, prod-ngrok, and prod are independent ways to run the project.\n"
	@printf "  Flows: DEV-local | PROD-ngrok | PROD — see README.md\n"
	@printf "\n"
