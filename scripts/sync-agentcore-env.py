# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

#!/usr/bin/env python3
"""
Sync .env with deployed AgentCore state.

Reads {PROJECT_NAME}/agentcore/.cli/deployed-state.json and updates .env with:
  - VOICE_CONCIERGE_RUNTIME_ARN
  - VOICE_CONCIERGE_ROLE_ARN
  - REFUND_MANAGER_RUNTIME_ARN
  - REFUND_MANAGER_ROLE_ARN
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

    if not os.path.exists(state_file):
        logger.error(
            f"deployed-state.json not found at {state_file}. Run `make setup-agentcore` first."
        )
        sys.exit(1)

    with open(state_file) as f:
        state = json.load(f)

    # Navigate to default target resources
    resources = state.get("targets", {}).get("default", {}).get("resources", {})
    runtimes = resources.get("runtimes", {})
    memories = resources.get("memories", {})

    updated = 0

    # Voice concierge
    vc_key = "voice_concierge"
    if vc_key in runtimes:
        vc = runtimes[vc_key]
        if vc.get("runtimeArn"):
            update_env("VOICE_CONCIERGE_RUNTIME_ARN", vc["runtimeArn"])
            logger.info(f"VOICE_CONCIERGE_RUNTIME_ARN={vc['runtimeArn'][:60]}...")
            updated += 1
        if vc.get("roleArn"):
            update_env("VOICE_CONCIERGE_ROLE_ARN", vc["roleArn"])
            logger.info(f"VOICE_CONCIERGE_ROLE_ARN={vc['roleArn'][:60]}...")
            updated += 1
    else:
        logger.warning(f"Agent '{vc_key}' not found in deployed state.")

    # Refund manager
    rm_key = "refund_manager"
    if rm_key in runtimes:
        rm = runtimes[rm_key]
        if rm.get("runtimeArn"):
            update_env("REFUND_MANAGER_RUNTIME_ARN", rm["runtimeArn"])
            logger.info(f"REFUND_MANAGER_RUNTIME_ARN={rm['runtimeArn'][:60]}...")
            updated += 1
        if rm.get("roleArn"):
            update_env("REFUND_MANAGER_ROLE_ARN", rm["roleArn"])
            logger.info(f"REFUND_MANAGER_ROLE_ARN={rm['roleArn'][:60]}...")
            updated += 1
    else:
        logger.warning(f"Agent '{rm_key}' not found in deployed state.")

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

    if updated > 0:
        logger.info(f"Updated {updated} variables in .env")
    else:
        logger.warning("No variables updated. Check deployed-state.json contents.")


if __name__ == "__main__":
    main()
