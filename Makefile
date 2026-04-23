# =============================================================================
# Twilio TAC + Bedrock AgentCore Reference Architecture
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

PROJECT_NAME       ?= SkyOwlTac
AWS_REGION         ?= us-east-1
AC_DIR             := $(CURDIR)/infra/$(PROJECT_NAME)
CDK_DIR            := $(CURDIR)/infra/platform
PROJECT_NAME_LOWER  = $(shell echo "$(PROJECT_NAME)" | tr '[:upper:]' '[:lower:]')
ECR_REPO_NAME       = $(PROJECT_NAME_LOWER)-repo

.PHONY: setup-environment setup-twilio setup-aws \
        run-ngrok run-cloudfront run-custom-domain \
        destroy-cloudfront destroy-custom-domain destroy-aws destroy-twilio \
        help

.DEFAULT_GOAL := help

# ---------------------------------------------------------------------------
# Helper: update a key=value in .env (creates key if missing)
# ---------------------------------------------------------------------------
define update_env
	@OLD_VAL=$$(grep "^$(1)=" .env 2>/dev/null | cut -d= -f2-); \
	if [ "$$OLD_VAL" = "$(2)" ]; then \
		echo "[INFO] .env: $(1) unchanged ($(2))"; \
	else \
		if grep -q "^$(1)=" .env 2>/dev/null; then \
			sed -i.bak "s|^$(1)=.*|$(1)=$(2)|" .env && rm -f .env.bak; \
		else \
			echo "$(1)=$(2)" >> .env; \
		fi; \
		echo "[INFO] .env: $(1): $$OLD_VAL -> $(2)"; \
	fi
endef

# =============================================================================
# Setup (run once)
# =============================================================================

setup-environment: ## Validate prereqs, install deps, check creds
	@bash scripts/setup.sh

setup-twilio: ## Create Twilio resources (Memory + CI + Orchestrator)
	@bash scripts/setup-twilio-tac.sh

setup-aws: ## Deploy Bedrock AgentCore agents + DynamoDB + seed data
	@echo ""
	@echo "[INFO] ============================================"
	@echo "[INFO] Setting up AWS resources"
	@echo "[INFO] ============================================"
	@echo ""
	@echo "[INFO] Step 1/3: Deploying Bedrock AgentCore agents..."
	@echo ""
	@bash scripts/setup-agentcore.sh
	@echo ""
	@echo "[INFO] Step 2/3: Deploying DynamoDB tables + IAM policies..."
	@echo ""
	@cd $(CDK_DIR) && npm install --silent && npx cdk deploy $(PROJECT_NAME)-Data --require-approval never
	@echo ""
	@echo "[INFO] Step 3/3: Seeding DynamoDB with test data..."
	@echo ""
	@uv run python scripts/seed_data.py
	@echo ""
	@echo "[INFO] ============================================"
	@echo "[INFO] AWS setup complete."
	@echo "[INFO]   Bedrock AgentCore agents deployed"
	@echo "[INFO]   DynamoDB: $(PROJECT_NAME)Reservations, $(PROJECT_NAME)Flights"
	@echo "[INFO] ============================================"
	@echo ""

# =============================================================================
# Run (choose one or both)
# =============================================================================

run-ngrok: ## TAC server + dashboard locally + ngrok tunnel
	@# --- Pre-checks ---
	@if ! command -v ngrok &>/dev/null; then \
		echo ""; \
		echo "[ERROR] ngrok is not installed."; \
		echo ""; \
		echo "[INFO] Install ngrok:"; \
		echo "[INFO]   macOS:  brew install ngrok"; \
		echo "[INFO]   Linux:  https://ngrok.com/download"; \
		echo ""; \
		echo "[INFO] Then authenticate:"; \
		echo "[INFO]   ngrok config add-authtoken <your-token>"; \
		echo "[INFO]   Get your token at: https://dashboard.ngrok.com/get-started/your-authtoken"; \
		echo ""; \
		exit 1; \
	fi
	@if [ -z "$(TWILIO_CONVERSATION_CONFIGURATION_ID)" ]; then \
		echo "[ERROR] TWILIO_CONVERSATION_CONFIGURATION_ID is empty."; \
		echo "[ERROR] Run 'make setup-twilio' first."; \
		exit 1; \
	fi
	@if [ -z "$(SUPPORT_AGENT_RUNTIME_ARN)" ]; then \
		echo "[ERROR] SUPPORT_AGENT_RUNTIME_ARN is empty."; \
		echo "[ERROR] Run 'make setup-aws' first."; \
		exit 1; \
	fi
	@bash -c '\
		echo ""; \
		\
		echo "[1/5] Starting dashboard on http://localhost:8899..."; \
		uv run python -m dashboard &>/dev/null & \
		DASHBOARD_PID=$$!; \
		\
		echo "[2/5] Starting ngrok tunnel on port 8000..."; \
		ngrok http 8000 --log=stdout > /tmp/ngrok.log 2>&1 & \
		NGROK_PID=$$!; \
		\
		trap "kill $$DASHBOARD_PID $$NGROK_PID 2>/dev/null; echo; echo \"[INFO] All processes stopped.\"; exit 0" EXIT INT TERM; \
		\
		sleep 3; \
		NGROK_URL=$$(curl -s http://localhost:4040/api/tunnels 2>/dev/null | \
			python3 -c "import sys,json; tunnels=json.load(sys.stdin).get(\"tunnels\",[]); print(tunnels[0][\"public_url\"].replace(\"https://\",\"\") if tunnels else \"\")" 2>/dev/null); \
		if [ -z "$$NGROK_URL" ]; then \
			echo "[ERROR] Could not get ngrok URL. Is ngrok authenticated?"; \
			echo ""; \
			echo "[INFO] Run: ngrok config add-authtoken <your-token>"; \
			exit 1; \
		fi; \
		\
		echo "[3/5] Updating .env with domain $$NGROK_URL..."; \
		OLD_DOMAIN=$$(grep "^TWILIO_VOICE_PUBLIC_DOMAIN=" .env 2>/dev/null | cut -d= -f2-); \
		sed -i.bak "s|^TWILIO_VOICE_PUBLIC_DOMAIN=.*|TWILIO_VOICE_PUBLIC_DOMAIN=$$NGROK_URL|" .env && rm -f .env.bak; \
		echo "[INFO] .env: TWILIO_VOICE_PUBLIC_DOMAIN: $$OLD_DOMAIN -> $$NGROK_URL"; \
		echo ""; \
		\
		echo "[4/5] Updating Twilio webhooks with domain $$NGROK_URL..."; \
		if [ -n "$(TWILIO_API_KEY)" ] && [ -n "$(TWILIO_API_SECRET)" ] && [ -n "$(TWILIO_CONVERSATION_CONFIGURATION_ID)" ]; then \
			curl -s -X PUT \
				"https://conversations.twilio.com/v2/ControlPlane/Configurations/$(TWILIO_CONVERSATION_CONFIGURATION_ID)" \
				-u "$(TWILIO_API_KEY):$(TWILIO_API_SECRET)" \
				-H "Content-Type: application/json" \
				-d "{\"statusCallbacks\": [{\"url\": \"https://$$NGROK_URL/webhook\", \"method\": \"POST\"}]}" > /dev/null 2>&1 \
				&& echo "[INFO] Maestro statusCallbacks updated: https://$$NGROK_URL/webhook" \
				|| echo "[WARN] Failed to update statusCallbacks."; \
			if [ -n "$(CONVERSATION_INTELLIGENCE_CONFIGURATION_ID)" ]; then \
				curl -s -X PUT \
					"https://intelligence.twilio.com/v3/ControlPlane/Configurations/$(CONVERSATION_INTELLIGENCE_CONFIGURATION_ID)" \
					-u "$(TWILIO_API_KEY):$(TWILIO_API_SECRET)" \
					-H "Content-Type: application/json" \
					-d "{\"rules\": [{\"displayName\": \"Real-time sentiment\", \"operators\": [{\"id\": \"intelligence_operator_01kcrvw16kfa88qvgrfmr7y151\"}], \"triggers\": [{\"on\": \"COMMUNICATION\"}], \"actions\": [{\"type\": \"WEBHOOK\", \"method\": \"POST\", \"url\": \"https://$$NGROK_URL/ci-webhook\"}]}, {\"displayName\": \"Post-conversation summary\", \"operators\": [{\"id\": \"intelligence_operator_01kcv35pnkeysaf6z6cqtbpegn\"}], \"triggers\": [{\"on\": \"CONVERSATION_END\"}], \"actions\": [{\"type\": \"WEBHOOK\", \"method\": \"POST\", \"url\": \"https://$$NGROK_URL/ci-webhook\"}]}]}" > /dev/null 2>&1 \
					&& echo "[INFO] CI webhook updated: https://$$NGROK_URL/ci-webhook" \
					|| echo "[WARN] Failed to update CI webhook."; \
			fi; \
			if [ -n "$(TWILIO_ACCOUNT_SID)" ] && [ -n "$(TWILIO_AUTH_TOKEN)" ] && [ -n "$(TWILIO_PHONE_NUMBER)" ]; then \
				PHONE_SID=$$(curl -s \
					"https://api.twilio.com/2010-04-01/Accounts/$(TWILIO_ACCOUNT_SID)/IncomingPhoneNumbers.json?PhoneNumber=$(TWILIO_PHONE_NUMBER)" \
					-u "$(TWILIO_ACCOUNT_SID):$(TWILIO_AUTH_TOKEN)" \
					| python3 -c "import sys,json; nums=json.load(sys.stdin).get(\"incoming_phone_numbers\",[]); print(nums[0][\"sid\"] if nums else \"\")" \
					2>/dev/null); \
				if [ -n "$$PHONE_SID" ]; then \
					curl -s -X POST \
						"https://api.twilio.com/2010-04-01/Accounts/$(TWILIO_ACCOUNT_SID)/IncomingPhoneNumbers/$$PHONE_SID.json" \
						--data-urlencode "VoiceUrl=https://$$NGROK_URL/twiml" \
						--data-urlencode "VoiceMethod=POST" \
						-u "$(TWILIO_ACCOUNT_SID):$(TWILIO_AUTH_TOKEN)" > /dev/null 2>&1 \
						&& echo "[INFO] Voice webhook updated: https://$$NGROK_URL/twiml" \
						|| echo "[WARN] Failed to update voice webhook. Set manually in Twilio Console."; \
				else \
					echo "[WARN] Could not find phone number SID. Set voice webhook manually."; \
				fi; \
			fi; \
		else \
			echo "[INFO] Twilio credentials not set — skipping webhook update. Run make setup-twilio first."; \
		fi; \
		echo ""; \
		\
		echo "##############################################################"; \
		echo "#  SkyOwl Airlines - Voice AI Demo"; \
		echo "##############################################################"; \
		echo "#"; \
		echo "#  TAC Server (ngrok):  https://$$NGROK_URL"; \
		echo "#  Dashboard (local):   http://localhost:8899/dashboard"; \
		echo "#"; \
		echo "#  Voice: Automatically configured (webhook: https://$$NGROK_URL/twiml)."; \
		echo "#  SMS:   Automatically configured (Maestro statusCallbacks)."; \
		echo "#"; \
		echo "#  Call or text $(TWILIO_PHONE_NUMBER) to start a conversation!"; \
		echo "#"; \
		echo "#  Note: If number is configured for TwiML APP, manually change domain to ngrok domain instead."; \
		echo "#  Note: If number is disabled for messaging, SMS will not work"; \
		echo "#"; \
		echo "#  Note: Want dashboard access? Run in a separate terminal: ngrok http 8899"; \
		echo "#    Then access: https://<dashboard-ngrok-url>/dashboard"; \
		echo "#"; \
		echo "#  Press Ctrl+C to stop all processes."; \
		echo "##############################################################"; \
		echo ""; \
		\
		echo "[5/5] Starting TAC server..."; \
		TWILIO_VOICE_PUBLIC_DOMAIN=$$NGROK_URL uv run python -m tac_server.main; \
	'

run-cloudfront: ## AWS deploy with CloudFront (no custom domain needed)
	@# --- Pre-checks ---
	@if ! command -v finch &>/dev/null && ! command -v docker &>/dev/null; then \
		echo "[ERROR] Docker or Finch is required. Install one and re-run."; \
		exit 1; \
	fi
	@if [ -z "$(SUPPORT_AGENT_RUNTIME_ARN)" ]; then \
		echo "[ERROR] SUPPORT_AGENT_RUNTIME_ARN is empty."; \
		echo "[ERROR] Run 'make setup-aws' first."; \
		exit 1; \
	fi
	@echo ""
	@echo "[INFO] ============================================"
	@echo "[INFO] Deploying with CloudFront"
	@echo "[INFO] ============================================"
	@echo ""
	@# --- Detect container runtime ---
	@if command -v finch &>/dev/null; then \
		CMD=finch; \
	else \
		CMD=docker; \
	fi; \
	echo "[INFO] Container runtime: $$CMD"; \
	echo ""; \
	\
	echo "[1/7] Creating ECR repo: $(ECR_REPO_NAME)"; \
	if aws ecr describe-repositories --repository-names $(ECR_REPO_NAME) --region $(AWS_REGION) >/dev/null 2>&1; then \
		echo "       Already exists."; \
	else \
		aws ecr create-repository \
			--repository-name $(ECR_REPO_NAME) \
			--region $(AWS_REGION) \
			--image-scanning-configuration scanOnPush=true \
			--image-tag-mutability MUTABLE \
			>/dev/null 2>&1; \
		echo "       Created (scanOnPush=true)."; \
		aws ecr put-lifecycle-policy \
			--repository-name $(ECR_REPO_NAME) \
			--region $(AWS_REGION) \
			--lifecycle-policy-text '{"rules":[{"rulePriority":1,"description":"Keep last 5 images","selection":{"tagStatus":"any","countType":"imageCountMoreThan","countNumber":5},"action":{"type":"expire"}}]}' \
			>/dev/null 2>&1; \
		echo "       Lifecycle policy applied."; \
	fi; \
	echo ""; \
	\
	AWS_ACCOUNT_ID=$$(aws sts get-caller-identity --query Account --output text); \
	ECR_URI="$$AWS_ACCOUNT_ID.dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME)"; \
	aws ecr get-login-password --region $(AWS_REGION) | $$CMD login --username AWS --password-stdin $$AWS_ACCOUNT_ID.dkr.ecr.$(AWS_REGION).amazonaws.com; \
	echo ""; \
	\
	echo "[2/7] Building + pushing TAC server image..."; \
	bash scripts/build-wheels.sh; \
	uv export --no-hashes --no-emit-project | grep -v "^tac-aws @" | grep -v "^twilio-agent-connect @" > requirements.txt; \
	$$CMD build --platform linux/amd64 -f tac_server/Dockerfile -t $(ECR_REPO_NAME):tac-server .; \
	$$CMD tag $(ECR_REPO_NAME):tac-server $$ECR_URI:tac-server; \
	$$CMD push $$ECR_URI:tac-server; \
	echo ""; \
	\
	echo "[3/7] Building + pushing dashboard image..."; \
	$$CMD build --platform linux/amd64 -t $(ECR_REPO_NAME):dashboard dashboard/; \
	$$CMD tag $(ECR_REPO_NAME):dashboard $$ECR_URI:dashboard; \
	$$CMD push $$ECR_URI:dashboard; \
	echo ""; \
	\
	echo "[4/7] Deploying ServerCloudFront stack..."; \
	echo "       (CloudFront creation may take 5-10 minutes on first deploy.)"; \
	cd $(CDK_DIR) && npm install --silent && npx cdk deploy $(PROJECT_NAME)-ServerCloudFront --require-approval never; \
	echo ""; \
	\
	echo "[4.5/7] Forcing ECS redeployment (pull latest images)..."; \
	echo "       ECS uses static image tags — force new deployment to pull updated images."; \
	CF_CLUSTER=$$(aws cloudformation describe-stacks \
		--stack-name $(PROJECT_NAME)-ServerCloudFront \
		--region $(AWS_REGION) \
		--query "Stacks[0].Outputs[?OutputKey=='ClusterName'].OutputValue | [0]" \
		--output text 2>/dev/null); \
	CF_TAC_SVC=$$(aws cloudformation describe-stacks \
		--stack-name $(PROJECT_NAME)-ServerCloudFront \
		--region $(AWS_REGION) \
		--query "Stacks[0].Outputs[?OutputKey=='TacServiceName'].OutputValue | [0]" \
		--output text 2>/dev/null); \
	CF_DASH_SVC=$$(aws cloudformation describe-stacks \
		--stack-name $(PROJECT_NAME)-ServerCloudFront \
		--region $(AWS_REGION) \
		--query "Stacks[0].Outputs[?OutputKey=='DashboardServiceName'].OutputValue | [0]" \
		--output text 2>/dev/null); \
	if [ -n "$$CF_CLUSTER" ] && [ -n "$$CF_TAC_SVC" ]; then \
		aws ecs update-service --cluster $$CF_CLUSTER --service $$CF_TAC_SVC --force-new-deployment --region $(AWS_REGION) --no-cli-pager > /dev/null 2>&1 || true; \
		aws ecs update-service --cluster $$CF_CLUSTER --service $$CF_DASH_SVC --force-new-deployment --region $(AWS_REGION) --no-cli-pager > /dev/null 2>&1 || true; \
		echo "[INFO] ECS services redeployed (cluster=$$CF_CLUSTER)."; \
	else \
		echo "[INFO] First deploy — ECS redeployment skipped (no existing cluster)."; \
	fi; \
	echo ""; \
	\
	echo "[5/7] Updating .env with CloudFront domain..."; \
	CF_DOMAIN=$$(aws cloudformation describe-stacks \
		--stack-name $(PROJECT_NAME)-ServerCloudFront \
		--region $(AWS_REGION) \
		--query "Stacks[0].Outputs[?OutputKey=='CloudFrontDomain'].OutputValue | [0]" \
		--output text 2>/dev/null); \
	OLD_DOMAIN=$$(grep "^TWILIO_VOICE_PUBLIC_DOMAIN=" $(CURDIR)/.env 2>/dev/null | cut -d= -f2-); \
	if grep -q "^TWILIO_VOICE_PUBLIC_DOMAIN=" $(CURDIR)/.env 2>/dev/null; then \
		sed -i.bak "s|^TWILIO_VOICE_PUBLIC_DOMAIN=.*|TWILIO_VOICE_PUBLIC_DOMAIN=$$CF_DOMAIN|" $(CURDIR)/.env && rm -f $(CURDIR)/.env.bak; \
	else \
		echo "TWILIO_VOICE_PUBLIC_DOMAIN=$$CF_DOMAIN" >> $(CURDIR)/.env; \
	fi; \
	echo "[INFO] .env: TWILIO_VOICE_PUBLIC_DOMAIN: $$OLD_DOMAIN -> $$CF_DOMAIN"; \
	echo ""; \
	\
	echo "[6/7] Updating Twilio webhooks with domain $$CF_DOMAIN..."; \
	if [ -n "$(TWILIO_API_KEY)" ] && [ -n "$(TWILIO_API_SECRET)" ] && [ -n "$(TWILIO_CONVERSATION_CONFIGURATION_ID)" ]; then \
		curl -s -X PUT \
			"https://conversations.twilio.com/v2/ControlPlane/Configurations/$(TWILIO_CONVERSATION_CONFIGURATION_ID)" \
			-u "$(TWILIO_API_KEY):$(TWILIO_API_SECRET)" \
			-H "Content-Type: application/json" \
			-d "{\"statusCallbacks\": [{\"url\": \"https://$$CF_DOMAIN/webhook\", \"method\": \"POST\"}]}" > /dev/null 2>&1 \
			&& echo "[INFO] Maestro statusCallbacks updated: https://$$CF_DOMAIN/webhook" \
			|| echo "[WARN] Failed to update statusCallbacks."; \
		if [ -n "$(CONVERSATION_INTELLIGENCE_CONFIGURATION_ID)" ]; then \
			curl -s -X PUT \
				"https://intelligence.twilio.com/v3/ControlPlane/Configurations/$(CONVERSATION_INTELLIGENCE_CONFIGURATION_ID)" \
				-u "$(TWILIO_API_KEY):$(TWILIO_API_SECRET)" \
				-H "Content-Type: application/json" \
				-d "{\"rules\": [{\"displayName\": \"Real-time sentiment\", \"operators\": [{\"id\": \"intelligence_operator_01kcrvw16kfa88qvgrfmr7y151\"}], \"triggers\": [{\"on\": \"COMMUNICATION\"}], \"actions\": [{\"type\": \"WEBHOOK\", \"method\": \"POST\", \"url\": \"https://$$CF_DOMAIN/ci-webhook\"}]}, {\"displayName\": \"Post-conversation summary\", \"operators\": [{\"id\": \"intelligence_operator_01kcv35pnkeysaf6z6cqtbpegn\"}], \"triggers\": [{\"on\": \"CONVERSATION_END\"}], \"actions\": [{\"type\": \"WEBHOOK\", \"method\": \"POST\", \"url\": \"https://$$CF_DOMAIN/ci-webhook\"}]}]}" > /dev/null 2>&1 \
				&& echo "[INFO] CI webhook updated: https://$$CF_DOMAIN/ci-webhook" \
				|| echo "[WARN] Failed to update CI webhook."; \
		fi; \
		if [ -n "$(TWILIO_ACCOUNT_SID)" ] && [ -n "$(TWILIO_AUTH_TOKEN)" ] && [ -n "$(TWILIO_PHONE_NUMBER)" ]; then \
			PHONE_SID=$$(curl -s \
				"https://api.twilio.com/2010-04-01/Accounts/$(TWILIO_ACCOUNT_SID)/IncomingPhoneNumbers.json?PhoneNumber=$(TWILIO_PHONE_NUMBER)" \
				-u "$(TWILIO_ACCOUNT_SID):$(TWILIO_AUTH_TOKEN)" \
				| python3 -c "import sys,json; nums=json.load(sys.stdin).get(\"incoming_phone_numbers\",[]); print(nums[0][\"sid\"] if nums else \"\")" \
				2>/dev/null); \
			if [ -n "$$PHONE_SID" ]; then \
				curl -s -X POST \
					"https://api.twilio.com/2010-04-01/Accounts/$(TWILIO_ACCOUNT_SID)/IncomingPhoneNumbers/$$PHONE_SID.json" \
					--data-urlencode "VoiceUrl=https://$$CF_DOMAIN/twiml" \
					--data-urlencode "VoiceMethod=POST" \
					-u "$(TWILIO_ACCOUNT_SID):$(TWILIO_AUTH_TOKEN)" > /dev/null 2>&1 \
					&& echo "[INFO] Voice webhook updated: https://$$CF_DOMAIN/twiml" \
					|| echo "[WARN] Failed to update voice webhook. Set manually in Twilio Console."; \
			else \
				echo "[WARN] Could not find phone number SID. Set voice webhook manually."; \
			fi; \
		fi; \
	else \
		echo "[INFO] Twilio credentials not set — skipping webhook update. Run 'make setup-twilio' first."; \
	fi; \
	echo ""; \
	\
	echo "##############################################################"; \
	echo "#  SkyOwl Airlines - CloudFront Deployment Complete"; \
	echo "##############################################################"; \
	echo "#"; \
	echo "#  TAC Server:  https://$$CF_DOMAIN"; \
	echo "#  Dashboard:   https://$$CF_DOMAIN/dashboard"; \
	echo "#"; \
	echo "#  Voice: Automatically configured (webhook: https://$$CF_DOMAIN/twiml)."; \
	echo "#  SMS:   Automatically configured (Maestro statusCallbacks)."; \
	echo "#"; \
	echo "#  Call or text $(TWILIO_PHONE_NUMBER) to start a conversation!"; \
	echo "#"; \
	echo "#  Note: If number is configured for TwiML APP, manually change domain instead."; \
	echo "#  Note: If number is disabled for messaging, SMS will not work"; \
	echo "#"; \
	echo "##############################################################"; \
	echo ""

run-custom-domain: ## AWS deploy with custom domain (Route53 + ACM)
	@# --- Pre-checks ---
	@if ! command -v finch &>/dev/null && ! command -v docker &>/dev/null; then \
		echo "[ERROR] Docker or Finch is required. Install one and re-run."; \
		exit 1; \
	fi
	@if [ -z "$(HOSTED_ZONE_ID)" ]; then \
		echo "[ERROR] HOSTED_ZONE_ID is empty in .env Section 2."; \
		exit 1; \
	fi
	@if [ -z "$(HOSTED_ZONE_NAME)" ]; then \
		echo "[ERROR] HOSTED_ZONE_NAME is empty in .env Section 2."; \
		exit 1; \
	fi
	@if [ -z "$(CUSTOM_DOMAIN_SUBDOMAIN)" ]; then \
		echo "[ERROR] CUSTOM_DOMAIN_SUBDOMAIN is empty in .env Section 2."; \
		echo "[ERROR] Set a subdomain prefix (e.g., tac, demo, my-app)."; \
		exit 1; \
	fi
	@if [ -z "$(SUPPORT_AGENT_RUNTIME_ARN)" ]; then \
		echo "[ERROR] SUPPORT_AGENT_RUNTIME_ARN is empty."; \
		echo "[ERROR] Run 'make setup-aws' first."; \
		exit 1; \
	fi
	@FULL_DOMAIN="$(CUSTOM_DOMAIN_SUBDOMAIN).$(HOSTED_ZONE_NAME)"; \
	echo ""; \
	echo "[INFO] ============================================"; \
	echo "[INFO] Deploying with custom domain"; \
	echo "[INFO]   Domain:      $$FULL_DOMAIN"; \
	echo "[INFO]   Hosted Zone: $(HOSTED_ZONE_NAME) ($(HOSTED_ZONE_ID))"; \
	echo "[INFO] ============================================"; \
	echo ""; \
	\
	echo "[1/8] Updating .env with domain..."; \
	OLD_DOMAIN=$$(grep "^TWILIO_VOICE_PUBLIC_DOMAIN=" $(CURDIR)/.env 2>/dev/null | cut -d= -f2-); \
	if grep -q "^TWILIO_VOICE_PUBLIC_DOMAIN=" $(CURDIR)/.env 2>/dev/null; then \
		sed -i.bak "s|^TWILIO_VOICE_PUBLIC_DOMAIN=.*|TWILIO_VOICE_PUBLIC_DOMAIN=$$FULL_DOMAIN|" $(CURDIR)/.env && rm -f $(CURDIR)/.env.bak; \
	else \
		echo "TWILIO_VOICE_PUBLIC_DOMAIN=$$FULL_DOMAIN" >> $(CURDIR)/.env; \
	fi; \
	echo "[INFO] .env: TWILIO_VOICE_PUBLIC_DOMAIN: $$OLD_DOMAIN -> $$FULL_DOMAIN"; \
	echo ""; \
	\
	if command -v finch &>/dev/null; then \
		CMD=finch; \
	else \
		CMD=docker; \
	fi; \
	echo "[INFO] Container runtime: $$CMD"; \
	echo ""; \
	\
	echo "[2/8] Creating ECR repo: $(ECR_REPO_NAME)"; \
	if aws ecr describe-repositories --repository-names $(ECR_REPO_NAME) --region $(AWS_REGION) >/dev/null 2>&1; then \
		echo "       Already exists."; \
	else \
		aws ecr create-repository \
			--repository-name $(ECR_REPO_NAME) \
			--region $(AWS_REGION) \
			--image-scanning-configuration scanOnPush=true \
			--image-tag-mutability MUTABLE \
			>/dev/null 2>&1; \
		echo "       Created (scanOnPush=true)."; \
		aws ecr put-lifecycle-policy \
			--repository-name $(ECR_REPO_NAME) \
			--region $(AWS_REGION) \
			--lifecycle-policy-text '{"rules":[{"rulePriority":1,"description":"Keep last 5 images","selection":{"tagStatus":"any","countType":"imageCountMoreThan","countNumber":5},"action":{"type":"expire"}}]}' \
			>/dev/null 2>&1; \
		echo "       Lifecycle policy applied."; \
	fi; \
	echo ""; \
	\
	AWS_ACCOUNT_ID=$$(aws sts get-caller-identity --query Account --output text); \
	ECR_URI="$$AWS_ACCOUNT_ID.dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME)"; \
	aws ecr get-login-password --region $(AWS_REGION) | $$CMD login --username AWS --password-stdin $$AWS_ACCOUNT_ID.dkr.ecr.$(AWS_REGION).amazonaws.com; \
	echo ""; \
	\
	echo "[3/8] Building + pushing TAC server image..."; \
	bash scripts/build-wheels.sh; \
	uv export --no-hashes --no-emit-project | grep -v "^tac-aws @" | grep -v "^twilio-agent-connect @" > requirements.txt; \
	$$CMD build --platform linux/amd64 -f tac_server/Dockerfile -t $(ECR_REPO_NAME):tac-server .; \
	$$CMD tag $(ECR_REPO_NAME):tac-server $$ECR_URI:tac-server; \
	$$CMD push $$ECR_URI:tac-server; \
	echo ""; \
	\
	echo "[4/8] Building + pushing dashboard image..."; \
	$$CMD build --platform linux/amd64 -t $(ECR_REPO_NAME):dashboard dashboard/; \
	$$CMD tag $(ECR_REPO_NAME):dashboard $$ECR_URI:dashboard; \
	$$CMD push $$ECR_URI:dashboard; \
	echo ""; \
	\
	echo "[5/8] Deploying ServerCustomDomain stack..."; \
	cd $(CDK_DIR) && npm install --silent && npx cdk deploy $(PROJECT_NAME)-ServerCustomDomain --require-approval never; \
	echo ""; \
	\
	echo "[5.5/8] Forcing ECS redeployment (pull latest images)..."; \
	echo "       ECS uses static image tags — force new deployment to pull updated images."; \
	CD_CLUSTER=$$(aws cloudformation describe-stacks \
		--stack-name $(PROJECT_NAME)-ServerCustomDomain \
		--region $(AWS_REGION) \
		--query "Stacks[0].Outputs[?OutputKey=='ClusterName'].OutputValue | [0]" \
		--output text 2>/dev/null); \
	CD_TAC_SVC=$$(aws cloudformation describe-stacks \
		--stack-name $(PROJECT_NAME)-ServerCustomDomain \
		--region $(AWS_REGION) \
		--query "Stacks[0].Outputs[?OutputKey=='TacServiceName'].OutputValue | [0]" \
		--output text 2>/dev/null); \
	CD_DASH_SVC=$$(aws cloudformation describe-stacks \
		--stack-name $(PROJECT_NAME)-ServerCustomDomain \
		--region $(AWS_REGION) \
		--query "Stacks[0].Outputs[?OutputKey=='DashboardServiceName'].OutputValue | [0]" \
		--output text 2>/dev/null); \
	if [ -n "$$CD_CLUSTER" ] && [ -n "$$CD_TAC_SVC" ]; then \
		aws ecs update-service --cluster $$CD_CLUSTER --service $$CD_TAC_SVC --force-new-deployment --region $(AWS_REGION) --no-cli-pager > /dev/null 2>&1 || true; \
		aws ecs update-service --cluster $$CD_CLUSTER --service $$CD_DASH_SVC --force-new-deployment --region $(AWS_REGION) --no-cli-pager > /dev/null 2>&1 || true; \
		echo "[INFO] ECS services redeployed (cluster=$$CD_CLUSTER)."; \
	else \
		echo "[INFO] First deploy — ECS redeployment skipped (no existing cluster)."; \
	fi; \
	echo ""; \
	\
	echo "[6/8] Updating Twilio webhooks with domain $$FULL_DOMAIN..."; \
	if [ -n "$(TWILIO_API_KEY)" ] && [ -n "$(TWILIO_API_SECRET)" ] && [ -n "$(TWILIO_CONVERSATION_CONFIGURATION_ID)" ]; then \
		curl -s -X PUT \
			"https://conversations.twilio.com/v2/ControlPlane/Configurations/$(TWILIO_CONVERSATION_CONFIGURATION_ID)" \
			-u "$(TWILIO_API_KEY):$(TWILIO_API_SECRET)" \
			-H "Content-Type: application/json" \
			-d "{\"statusCallbacks\": [{\"url\": \"https://$$FULL_DOMAIN/webhook\", \"method\": \"POST\"}]}" > /dev/null 2>&1 \
			&& echo "[INFO] Maestro statusCallbacks updated: https://$$FULL_DOMAIN/webhook" \
			|| echo "[WARN] Failed to update statusCallbacks."; \
		if [ -n "$(CONVERSATION_INTELLIGENCE_CONFIGURATION_ID)" ]; then \
			curl -s -X PUT \
				"https://intelligence.twilio.com/v3/ControlPlane/Configurations/$(CONVERSATION_INTELLIGENCE_CONFIGURATION_ID)" \
				-u "$(TWILIO_API_KEY):$(TWILIO_API_SECRET)" \
				-H "Content-Type: application/json" \
				-d "{\"rules\": [{\"displayName\": \"Real-time sentiment\", \"operators\": [{\"id\": \"intelligence_operator_01kcrvw16kfa88qvgrfmr7y151\"}], \"triggers\": [{\"on\": \"COMMUNICATION\"}], \"actions\": [{\"type\": \"WEBHOOK\", \"method\": \"POST\", \"url\": \"https://$$FULL_DOMAIN/ci-webhook\"}]}, {\"displayName\": \"Post-conversation summary\", \"operators\": [{\"id\": \"intelligence_operator_01kcv35pnkeysaf6z6cqtbpegn\"}], \"triggers\": [{\"on\": \"CONVERSATION_END\"}], \"actions\": [{\"type\": \"WEBHOOK\", \"method\": \"POST\", \"url\": \"https://$$FULL_DOMAIN/ci-webhook\"}]}]}" > /dev/null 2>&1 \
				&& echo "[INFO] CI webhook updated: https://$$FULL_DOMAIN/ci-webhook" \
				|| echo "[WARN] Failed to update CI webhook."; \
		fi; \
		if [ -n "$(TWILIO_ACCOUNT_SID)" ] && [ -n "$(TWILIO_AUTH_TOKEN)" ] && [ -n "$(TWILIO_PHONE_NUMBER)" ]; then \
			PHONE_SID=$$(curl -s \
				"https://api.twilio.com/2010-04-01/Accounts/$(TWILIO_ACCOUNT_SID)/IncomingPhoneNumbers.json?PhoneNumber=$(TWILIO_PHONE_NUMBER)" \
				-u "$(TWILIO_ACCOUNT_SID):$(TWILIO_AUTH_TOKEN)" \
				| python3 -c "import sys,json; nums=json.load(sys.stdin).get(\"incoming_phone_numbers\",[]); print(nums[0][\"sid\"] if nums else \"\")" \
				2>/dev/null); \
			if [ -n "$$PHONE_SID" ]; then \
				curl -s -X POST \
					"https://api.twilio.com/2010-04-01/Accounts/$(TWILIO_ACCOUNT_SID)/IncomingPhoneNumbers/$$PHONE_SID.json" \
					--data-urlencode "VoiceUrl=https://$$FULL_DOMAIN/twiml" \
					--data-urlencode "VoiceMethod=POST" \
					-u "$(TWILIO_ACCOUNT_SID):$(TWILIO_AUTH_TOKEN)" > /dev/null 2>&1 \
					&& echo "[INFO] Voice webhook updated: https://$$FULL_DOMAIN/twiml" \
					|| echo "[WARN] Failed to update voice webhook. Set manually in Twilio Console."; \
			else \
				echo "[WARN] Could not find phone number SID. Set voice webhook manually."; \
			fi; \
		fi; \
	else \
		echo "[INFO] Twilio credentials not set — skipping webhook update. Run 'make setup-twilio' first."; \
	fi; \
	echo ""; \
	\
	echo "##############################################################"; \
	echo "#  SkyOwl Airlines - Custom Domain Deployment Complete"; \
	echo "##############################################################"; \
	echo "#"; \
	echo "#  TAC Server:  https://$$FULL_DOMAIN"; \
	echo "#  Dashboard:   https://$$FULL_DOMAIN/dashboard"; \
	echo "#"; \
	echo "#  Voice: Automatically configured (webhook: https://$$FULL_DOMAIN/twiml)."; \
	echo "#  SMS:   Automatically configured (Maestro statusCallbacks)."; \
	echo "#"; \
	echo "#  Call or text $(TWILIO_PHONE_NUMBER) to start a conversation!"; \
	echo "#"; \
	echo "#  Note: If number is configured for TwiML APP, manually change domain instead."; \
	echo "#  Note: If number is disabled for messaging, SMS will not work"; \
	echo "#"; \
	echo "##############################################################"; \
	echo ""

# =============================================================================
# Destroy
# =============================================================================

destroy-cloudfront: ## Remove ServerCloudFront stack
	@echo ""
	@echo "[WARN] This will destroy:"
	@echo "         - $(PROJECT_NAME)-ServerCloudFront stack"
	@echo "           (ECS cluster + ALB + CloudFront + TAC server + Dashboard)"
	@echo ""
	@printf "Continue? [y/N]: " && read ans && [ "$$ans" = "y" ] || (echo "[INFO] Aborted."; exit 1)
	@echo ""
	@if aws cloudformation describe-stacks --stack-name $(PROJECT_NAME)-ServerCloudFront --region $(AWS_REGION) &>/dev/null; then \
		echo "[INFO] Deleting $(PROJECT_NAME)-ServerCloudFront..."; \
		echo "[INFO] CloudFront distributions take a few minutes to delete."; \
		aws cloudformation delete-stack --stack-name $(PROJECT_NAME)-ServerCloudFront --region $(AWS_REGION); \
		aws cloudformation wait stack-delete-complete --stack-name $(PROJECT_NAME)-ServerCloudFront --region $(AWS_REGION); \
		echo "[INFO] Deleted."; \
	else \
		echo "[INFO] $(PROJECT_NAME)-ServerCloudFront: not found, skipping."; \
	fi
	@echo ""

destroy-custom-domain: ## Remove ServerCustomDomain stack
	@echo ""
	@echo "[WARN] This will destroy:"
	@echo "         - $(PROJECT_NAME)-ServerCustomDomain stack"
	@echo "           (ECS cluster + ALB + Route53 + ACM + TAC server + Dashboard)"
	@echo ""
	@printf "Continue? [y/N]: " && read ans && [ "$$ans" = "y" ] || (echo "[INFO] Aborted."; exit 1)
	@echo ""
	@if aws cloudformation describe-stacks --stack-name $(PROJECT_NAME)-ServerCustomDomain --region $(AWS_REGION) &>/dev/null; then \
		echo "[INFO] Deleting $(PROJECT_NAME)-ServerCustomDomain..."; \
		aws cloudformation delete-stack --stack-name $(PROJECT_NAME)-ServerCustomDomain --region $(AWS_REGION); \
		aws cloudformation wait stack-delete-complete --stack-name $(PROJECT_NAME)-ServerCustomDomain --region $(AWS_REGION); \
		echo "[INFO] Deleted."; \
	else \
		echo "[INFO] $(PROJECT_NAME)-ServerCustomDomain: not found, skipping."; \
	fi
	@echo ""

destroy-aws: ## Tear down ALL AWS resources
	@echo ""
	@echo "[WARN] This will destroy the following AWS resources, if they exist:"
	@echo "         - $(PROJECT_NAME)-ServerCloudFront stack (ECS + ALB + CloudFront)"
	@echo "         - $(PROJECT_NAME)-ServerCustomDomain stack (ECS + ALB + Route53 + ACM)"
	@echo "         - $(ECR_REPO_NAME) ECR repository (all images)"
	@echo "         - $(PROJECT_NAME)-Data stack (DynamoDB tables + IAM)"
	@echo "         - Bedrock AgentCore stack (agent runtimes + memory)"
	@echo ""
	@printf "Continue? [y/N]: " && read ans && [ "$$ans" = "y" ] || (echo "[INFO] Aborted."; exit 1)
	@echo ""
	@echo "[INFO] Tearing down AWS resources..."
	@echo ""
	@# ServerCloudFront
	@if aws cloudformation describe-stacks --stack-name $(PROJECT_NAME)-ServerCloudFront --region $(AWS_REGION) &>/dev/null; then \
		echo "[INFO] Deleting $(PROJECT_NAME)-ServerCloudFront..."; \
		echo "[INFO] CloudFront distributions take a few minutes to delete."; \
		aws cloudformation delete-stack --stack-name $(PROJECT_NAME)-ServerCloudFront --region $(AWS_REGION); \
		aws cloudformation wait stack-delete-complete --stack-name $(PROJECT_NAME)-ServerCloudFront --region $(AWS_REGION); \
		echo "[INFO]   Deleted."; \
	else \
		echo "[INFO] $(PROJECT_NAME)-ServerCloudFront: not found, skipping."; \
	fi
	@# ServerCustomDomain
	@if aws cloudformation describe-stacks --stack-name $(PROJECT_NAME)-ServerCustomDomain --region $(AWS_REGION) &>/dev/null; then \
		echo "[INFO] Deleting $(PROJECT_NAME)-ServerCustomDomain..."; \
		aws cloudformation delete-stack --stack-name $(PROJECT_NAME)-ServerCustomDomain --region $(AWS_REGION); \
		aws cloudformation wait stack-delete-complete --stack-name $(PROJECT_NAME)-ServerCustomDomain --region $(AWS_REGION); \
		echo "[INFO]   Deleted."; \
	else \
		echo "[INFO] $(PROJECT_NAME)-ServerCustomDomain: not found, skipping."; \
	fi
	@# ECR repo
	@aws ecr delete-repository --repository-name $(ECR_REPO_NAME) --region $(AWS_REGION) --force >/dev/null 2>&1 \
		&& echo "[INFO] Deleted ECR repo: $(ECR_REPO_NAME)" || true
	@# Data stack
	@if aws cloudformation describe-stacks --stack-name $(PROJECT_NAME)-Data --region $(AWS_REGION) &>/dev/null; then \
		echo "[INFO] Deleting $(PROJECT_NAME)-Data..."; \
		aws cloudformation delete-stack --stack-name $(PROJECT_NAME)-Data --region $(AWS_REGION); \
		aws cloudformation wait stack-delete-complete --stack-name $(PROJECT_NAME)-Data --region $(AWS_REGION); \
		echo "[INFO]   Deleted."; \
	else \
		echo "[INFO] $(PROJECT_NAME)-Data: not found, skipping."; \
	fi
	@# Bedrock AgentCore stack
	@AGENTCORE_STACK=$$(cat "$(AC_DIR)/agentcore/.cli/deployed-state.json" 2>/dev/null | \
		python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('targets',{}).get('default',{}).get('resources',{}).get('stackName',''))" 2>/dev/null); \
	if [ -n "$$AGENTCORE_STACK" ]; then \
		echo "[INFO] Deleting Bedrock AgentCore stack: $$AGENTCORE_STACK..."; \
		aws cloudformation delete-stack --stack-name "$$AGENTCORE_STACK" --region $(AWS_REGION); \
		aws cloudformation wait stack-delete-complete --stack-name "$$AGENTCORE_STACK" --region $(AWS_REGION); \
		echo "[INFO]   Deleted."; \
	else \
		echo "[INFO] Bedrock AgentCore stack: not found, skipping."; \
	fi
	@echo ""
	@echo "[INFO] All AWS resources destroyed."
	@echo "[INFO] To remove local Bedrock AgentCore state: rm -rf infra/$(PROJECT_NAME)/"

destroy-twilio: ## Tear down Twilio resources (Memory, CI, Orchestrator)
	@bash scripts/destroy-twilio.sh

# =============================================================================
# Help
# =============================================================================

help: ## Show all targets with workflow guidance
	@printf "\n"
	@printf "Twilio TAC + Bedrock AgentCore Reference Architecture\n"
	@printf "\n"
	@printf "  Setup (run once):\n"
	@printf "    \033[36m%-28s\033[0m %s\n" "setup-environment"       "Validate prereqs, install deps, check creds"
	@printf "    \033[36m%-28s\033[0m %s\n" "setup-twilio"            "Create Twilio resources (Memory + CI + Orchestrator)"
	@printf "    \033[36m%-28s\033[0m %s\n" "setup-aws"               "Deploy Bedrock AgentCore agents + DynamoDB + seed data"
	@printf "\n"
	@printf "  Run (choose one or both):\n"
	@printf "    \033[36m%-28s\033[0m %s\n" "run-ngrok"               "TAC server + dashboard locally + ngrok tunnel"
	@printf "    \033[36m%-28s\033[0m %s\n" "run-cloudfront"          "AWS deploy with CloudFront (no custom domain needed)"
	@printf "    \033[36m%-28s\033[0m %s\n" "run-custom-domain"       "AWS deploy with custom domain (Route53 + ACM)"
	@printf "\n"
	@printf "  Destroy:\n"
	@printf "    \033[36m%-28s\033[0m %s\n" "destroy-cloudfront"      "Remove ServerCloudFront stack"
	@printf "    \033[36m%-28s\033[0m %s\n" "destroy-custom-domain"   "Remove ServerCustomDomain stack"
	@printf "    \033[36m%-28s\033[0m %s\n" "destroy-aws"             "Tear down ALL AWS resources"
	@printf "    \033[36m%-28s\033[0m %s\n" "destroy-twilio"          "Tear down Twilio resources (Memory, CI, Orchestrator)"
	@printf "    \033[36m%-28s\033[0m %s\n" "help"                    "Show this help"
	@printf "\n"
	@printf "  Quick Start:\n"
	@printf "    1. cp .env.example .env     (fill: ACCOUNT_SID, AUTH_TOKEN, PHONE_NUMBER)\n"
	@printf "    2. make setup-environment\n"
	@printf "    3. make setup-twilio\n"
	@printf "    4. make setup-aws\n"
	@printf "\n"
	@printf "    Then choose one:\n"
	@printf "      make run-ngrok            (local + ngrok, recommended for workshops)\n"
	@printf "      make run-cloudfront       (AWS production, no custom domain needed)\n"
	@printf "      make run-custom-domain    (AWS production with custom domain)\n"
	@printf "\n"
