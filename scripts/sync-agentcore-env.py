# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

#!/usr/bin/env python3
"""
Sync .env with deployed Bedrock AgentCore state.

Reads {PROJECT_NAME}/agentcore/.cli/deployed-state.json and updates .env with:
  - AGENTCORE_RUNTIME_ARN_SUPPORT_AGENT
  - AGENTCORE_ROLE_ARN_SUPPORT_AGENT
  - AGENTCORE_MEMORY_ID

Usage:
    python scripts/sync-agentcore-env.py
    make sync-agentcore-env
"""

import json
import logging
import os
import re
import sys

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(SCRIPT_DIR)
ENV_FILE = os.path.join(PROJECT_DIR, ".env")


def load_env() -> dict[str, str]:
    """Load .env file into a dict."""
    env = {}
    if os.path.exists(ENV_FILE):
        with open(ENV_FILE) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, _, value = line.partition("=")
                    env[key.strip()] = value.strip()
    return env


def update_env(key: str, value: str) -> None:
    """Update or append a key=value in .env file."""
    if not os.path.exists(ENV_FILE):
        logger.error(f".env not found at {ENV_FILE}")
        sys.exit(1)

    with open(ENV_FILE) as f:
        content = f.read()

    pattern = rf"^{re.escape(key)}=.*$"
    if re.search(pattern, content, re.MULTILINE):
        content = re.sub(pattern, f"{key}={value}", content, flags=re.MULTILINE)
    else:
        content = content.rstrip("\n") + f"\n{key}={value}\n"

    with open(ENV_FILE, "w") as f:
        f.write(content)


def main() -> None:
    env = load_env()
    project_name = env.get("PROJECT_NAME", "SkyOwlTac")

    # Path to deployed-state.json
    state_file = os.path.join(
        PROJECT_DIR, "infra", project_name, "agentcore", ".cli", "deployed-state.json"
    )
    # Security: Validate path stays within project directory to prevent path traversal
    state_file = os.path.realpath(state_file)
    if not state_file.startswith(os.path.realpath(PROJECT_DIR)):
        logger.error(f"Path traversal detected: {state_file}")
        sys.exit(1)

    if not os.path.exists(state_file):
        logger.error(
            f"deployed-state.json not found at {state_file}. Run `make setup-aws` first."
        )
        sys.exit(1)

    with open(state_file) as f:
        state = json.load(f)

    # Navigate to default target resources
    resources = state.get("targets", {}).get("default", {}).get("resources", {})
    runtimes = resources.get("runtimes", {})
    memories = resources.get("memories", {})

    updated = 0

    # Support agent
    sa_key = "support_agent"
    if sa_key in runtimes:
        sa = runtimes[sa_key]
        if sa.get("runtimeArn"):
            update_env("AGENTCORE_RUNTIME_ARN_SUPPORT_AGENT", sa["runtimeArn"])
            logger.info(f"AGENTCORE_RUNTIME_ARN_SUPPORT_AGENT={sa['runtimeArn'][:60]}...")
            updated += 1
        if sa.get("roleArn"):
            update_env("AGENTCORE_ROLE_ARN_SUPPORT_AGENT", sa["roleArn"])
            logger.info(f"AGENTCORE_ROLE_ARN_SUPPORT_AGENT={sa['roleArn'][:60]}...")
            updated += 1
    else:
        logger.warning(f"Agent '{sa_key}' not found in deployed state.")

    # Memory
    mem_key = "shared"
    if mem_key in memories:
        mem = memories[mem_key]
        if mem.get("memoryId"):
            update_env("AGENTCORE_MEMORY_ID", mem["memoryId"])
            logger.info(f"AGENTCORE_MEMORY_ID={mem['memoryId']}")
            updated += 1
    else:
        logger.warning(f"Memory '{mem_key}' not found in deployed state.")

    # Gateway (nested under resources.mcp.gateways)
    mcp_resources = resources.get("mcp", {})
    gateways = mcp_resources.get("gateways", {})
    for gw_name, gw in gateways.items():
        gw_url = gw.get("gatewayUrl") or gw.get("mcpEndpoint") or gw.get("url")
        if gw_url:
            update_env("AGENTCORE_GATEWAY_URL", gw_url)
            logger.info(f"AGENTCORE_GATEWAY_URL={gw_url[:60]}...")
            updated += 1
            break

    if updated > 0:
        logger.info(f"Updated {updated} variables in .env")
    else:
        logger.warning("No variables updated. Check deployed-state.json contents.")


if __name__ == "__main__":
    main()
