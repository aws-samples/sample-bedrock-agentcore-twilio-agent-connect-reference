#!/usr/bin/env bash
# =============================================================================
# Build Wheels for Private Dependencies (TAC SDK)
# =============================================================================
# Clones the private TAC SDK repo, builds a .whl file, and saves it to wheels/.
# The wheel is used by the Dockerfile during Docker build (no git access needed
# inside Docker).
#
# The commit hash is auto-extracted from uv.lock to stay in sync with the
# locally installed version.
#
# Usage:
#   ./scripts/build-wheels.sh
#   (called automatically by `make deploy-image`)
#
# Prerequisites:
#   - Git access to the private TAC SDK repo
#   - Python 3 with pip

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

TAC_REPO="https://github.com/twilio/twilio-agent-connect-python.git"
WHEELS_DIR="$PROJECT_ROOT/wheels"
BUILD_DIR="/tmp/tac-wheels-build"

# ---------------------------------------------------------------------------
# Auto-extract commit hash from uv.lock
# Looks for: source = { git = "https://github.com/twilio/twilio-agent-connect-python.git#<hash>" }
# ---------------------------------------------------------------------------
TAC_COMMIT=$(python3 -c "
import re
with open('$PROJECT_ROOT/uv.lock') as f:
    content = f.read()
match = re.search(r'twilio-agent-connect-python\.git#([a-f0-9]+)', content)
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

echo "[INFO] TAC SDK commit: ${TAC_COMMIT:0:12}..."

# Create wheels directory
mkdir -p "$WHEELS_DIR"

# Clean build directory
rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR"

echo "[1/2] Cloning twilio-agent-connect..."
git clone "$TAC_REPO" "$BUILD_DIR/tac" --quiet
cd "$BUILD_DIR/tac"
git checkout "$TAC_COMMIT" --quiet

echo "[2/2] Building wheel..."
python3 -m pip wheel --no-deps . -w "$WHEELS_DIR" --quiet

# Clean up
cd "$PROJECT_ROOT"
rm -rf "$BUILD_DIR"

echo ""
echo "[INFO] Wheel built:"
ls -lh "$WHEELS_DIR"/*.whl 2>/dev/null | awk '{print "  " $NF, "(" $5 ")"}'
