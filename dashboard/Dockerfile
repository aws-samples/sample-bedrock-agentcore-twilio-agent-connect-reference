# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
#
# =============================================================================
# SkyOwl Airlines Dashboard — Standalone Docker Image
# =============================================================================
# Lightweight FastAPI dashboard for demo data viewing.
# Separate from the TAC server — runs as its own ECS service.
#
# Build:  docker build -t skyowlsierra-dashboard .
# Run:    docker run -p 8899:8899 --env-file ../.env skyowlsierra-dashboard

FROM python:3.13-slim AS runtime

# Install curl for healthcheck
RUN apt-get update && \
    apt-get install -y --no-install-recommends curl && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install dependencies (no TAC SDK needed — dashboard uses Twilio REST APIs directly)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy dashboard code as a Python package
COPY __init__.py __main__.py app.py templates.py ./dashboard/
COPY aws-tac-architecture.png ./dashboard/

EXPOSE 8899

# Health check for ALB target group
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -sf http://localhost:8899/dashboard/health > /dev/null || exit 1

# Security — Container User Configuration (Shared Responsibility):
# Runs as non-root user (appuser) following the principle of least privilege.
# AWS Responsibility: Fargate host security, kernel patching, container runtime isolation.
# Customer Responsibility: Non-root user configuration, base image updates, vulnerability scanning via ECR scan-on-push.
RUN groupadd -r appuser && useradd -r -g appuser -s /bin/false appuser
USER appuser

CMD ["python", "-m", "dashboard"]
