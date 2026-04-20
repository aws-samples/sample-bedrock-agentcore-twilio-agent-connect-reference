# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""
SkyOwl Airlines Dashboard — Data viewer for demos.

Standalone FastAPI app on port 8899. Separate process from the TAC server.

Usage:
    source .env && uv run python -m dashboard
    Open http://localhost:8899/dashboard
"""

import logging
import os

import uvicorn
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))

# Suppress verbose debug logs from AWS SDK and HTTP libraries
for noisy_logger in ("botocore", "boto3", "urllib3", "httpcore", "httpx"):
    logging.getLogger(noisy_logger).setLevel(logging.WARNING)

from dashboard.app import app  # noqa: E402

if __name__ == "__main__":
    port = int(os.environ.get("DASHBOARD_PORT", "8899"))
    print(f"SkyOwl Dashboard starting on http://localhost:{port}/dashboard")
    # Security: Binds to 0.0.0.0 for ECS Fargate container networking — ALB forwards
    # traffic to the container IP. Not exposed directly to the internet. See SECURITY.md.
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
