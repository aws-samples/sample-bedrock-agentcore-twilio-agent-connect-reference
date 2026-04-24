#!/usr/bin/env bash
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
# =============================================================================
# Build Wheels for Private Dependencies (TAC SDK + TAC AWS Connector)
# =============================================================================
# Clones the private TAC SDK and tac-aws connector repos, builds .whl files,
# and saves them to wheels/. The wheels are used by the Dockerfile during Docker
# build (no git access needed inside Docker).
#
# Commit hashes are auto-extracted from uv.lock to stay in sync with the
# locally installed versions. Same pattern as:
#   aws-twilio-agent-connect-python/deploy/agentcore_aws_fargate/build-wheels.sh
#
# Usage:
#   ./scripts/build-wheels.sh
#   (called automatically by `make deploy-image`)
#
# Prerequisites:
#   - Git access to both private repos
#   - Python 3 with pip

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

TAC_REPO="https://github.com/twilio-innovation/twilio-agent-connect-python.git"
TAC_AWS_REPO="https://github.com/twilio-innovation/aws-twilio-agent-connect-python.git"
WHEELS_DIR="$PROJECT_ROOT/wheels"
BUILD_DIR="/tmp/tac-wheels-build"

# ---------------------------------------------------------------------------
# Auto-extract commit hashes from uv.lock
# ---------------------------------------------------------------------------
TAC_COMMIT=$(python3 -c "
import re
with open('$PROJECT_ROOT/uv.lock') as f:
    content = f.read()
match = re.search(r'twilio-innovation/twilio-agent-connect-python\.git[^#]*#([a-f0-9]+)', content)
if match:
    print(match.group(1))
else:
    print('')
")

TAC_AWS_COMMIT=$(python3 -c "
import re
with open('$PROJECT_ROOT/uv.lock') as f:
    content = f.read()
match = re.search(r'aws-twilio-agent-connect-python\.git[^#]*#([a-f0-9]+)', content)
if match:
    print(match.group(1))
else:
    print('')
")

if [ -z "$TAC_COMMIT" ]; then
    echo "[ERROR] Could not extract TAC SDK commit hash from uv.lock."
    echo "        Run 'uv sync' first to populate uv.lock."
    exit 1
fi

if [ -z "$TAC_AWS_COMMIT" ]; then
    echo "[ERROR] Could not extract tac-aws commit hash from uv.lock."
    echo "        Run 'uv sync' first to populate uv.lock."
    exit 1
fi

echo "[INFO] TAC SDK commit:     ${TAC_COMMIT:0:12}..."
echo "[INFO] tac-aws commit:     ${TAC_AWS_COMMIT:0:12}..."

# Create wheels directory, clean previous wheels
mkdir -p "$WHEELS_DIR"
rm -f "$WHEELS_DIR"/*.whl

# Clean build directory
rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR"

echo ""
echo "[1/4] Cloning twilio-agent-connect..."
git clone "$TAC_REPO" "$BUILD_DIR/tac" --quiet
cd "$BUILD_DIR/tac"
git checkout "$TAC_COMMIT" --quiet

echo "[2/4] Building twilio-agent-connect wheel..."
python3 -m pip wheel --no-deps . -w "$WHEELS_DIR" --quiet

echo ""
echo "[3/4] Cloning tac-aws..."
cd "$PROJECT_ROOT"
git clone "$TAC_AWS_REPO" "$BUILD_DIR/tac-aws" --quiet
cd "$BUILD_DIR/tac-aws"
git checkout "$TAC_AWS_COMMIT" --quiet

echo "[4/4] Building tac-aws wheel..."
python3 -m pip wheel --no-deps . -w "$WHEELS_DIR" --quiet

# Clean up
cd "$PROJECT_ROOT"
rm -rf "$BUILD_DIR"

echo ""
echo "[INFO] Wheels built:"
ls -lh "$WHEELS_DIR"/*.whl 2>/dev/null | awk '{print "  " $NF, "(" $5 ")"}'
