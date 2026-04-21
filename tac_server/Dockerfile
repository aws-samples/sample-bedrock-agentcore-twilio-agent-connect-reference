# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
#
# SkyOwl Airlines TAC Server — Production Dockerfile
# Deployed to ECS Fargate behind ALB with HTTPS/WSS termination.
#
# Uses pre-built wheels for private dependencies (TAC SDK) and
# requirements.txt for all other dependencies. No git access needed
# during Docker build.
#
# Prerequisites (run before docker build):
#   make deploy-image   — runs build-wheels.sh + export-deps + docker build
#
# Build context: project root (twilio-tac-agentcore-reference/)
#   docker build -f tac_server/Dockerfile .

# --- Builder stage: install dependencies ---
FROM python:3.13-slim AS builder

WORKDIR /app

# Install pre-built wheel for private TAC SDK (no git access needed)
COPY wheels/*.whl /app/wheels/
RUN pip install --no-cache-dir --no-deps /app/wheels/*.whl

# Install all other dependencies from requirements.txt
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# --- Runtime stage: copy deps + application code ---
FROM python:3.13-slim

RUN apt-get update && \
    apt-get install -y --no-install-recommends ca-certificates curl && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /usr/local/lib/python3.13/site-packages /usr/local/lib/python3.13/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# Copy application code
COPY tac_server/ ./tac_server/

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

EXPOSE 8000

# ALB health check on /health — required for ECS Fargate deployments.
# The /health endpoint is added in main.py via _create_app() since
# TACFastAPIServer does not include one natively.
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Security — Container User Configuration (Shared Responsibility):
# Runs as non-root user (appuser) following the principle of least privilege.
# AWS Responsibility: Fargate host security, kernel patching, container runtime isolation.
# Customer Responsibility: Non-root user configuration, base image updates, vulnerability scanning via ECR scan-on-push.
RUN groupadd -r appuser && useradd -r -g appuser -s /bin/false appuser
USER appuser

# Run the TAC server — uses uvicorn.run() from main.py's __main__ block
CMD ["python", "-m", "tac_server.main"]
