#!/usr/bin/env bash
# Install the Computer Control Agent
set -euo pipefail

echo "=== Computer Control Agent — Installation ==="
echo ""

# Check Python version
PYTHON_VERSION=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
echo "Python version: $PYTHON_VERSION"

MAJOR=$(echo "$PYTHON_VERSION" | cut -d. -f1)
MINOR=$(echo "$PYTHON_VERSION" | cut -d. -f2)
if [[ "$MAJOR" -lt 3 ]] || ([[ "$MAJOR" -eq 3 ]] && [[ "$MINOR" -lt 11 ]]); then
    echo "ERROR: Python 3.11+ required (found $PYTHON_VERSION)"
    exit 1
fi

# Create venv if not exists
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
VENV_DIR="$PROJECT_DIR/venv"

if [[ ! -d "$VENV_DIR" ]]; then
    echo "Creating virtual environment..."
    python3 -m venv "$VENV_DIR"
fi

echo "Installing dependencies..."
"$VENV_DIR/bin/pip" install -e "$PROJECT_DIR[dev]" 2>&1 | tail -5

echo ""
echo "=== Running permission check ==="
bash "$SCRIPT_DIR/setup_permissions.sh"

echo ""
echo "=== Installation complete ==="
echo ""
echo "To start the agent:"
echo "  source $VENV_DIR/bin/activate"
echo "  agent-ctl"
echo ""
echo "Or directly:"
echo "  $VENV_DIR/bin/agent-ctl"
echo ""
echo "Web chat UI will be at: http://127.0.0.1:8420"
