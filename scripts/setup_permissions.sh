#!/usr/bin/env bash
# Check and guide macOS permissions required by the Computer Control Agent.
set -euo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo "=== Computer Control Agent — Permission Check ==="
echo ""

# Check Accessibility permission
echo -n "Accessibility permission: "
if osascript -e 'tell application "System Events" to get name of first process' &>/dev/null; then
    echo -e "${GREEN}GRANTED${NC}"
else
    echo -e "${RED}NOT GRANTED${NC}"
    echo -e "${YELLOW}  -> System Settings > Privacy & Security > Accessibility${NC}"
    echo "     Add your terminal app (Terminal.app, iTerm2, etc.)"
fi

# Check Screen Recording permission
echo -n "Screen Recording permission: "
if python3 -c "
from Quartz import CGWindowListCopyWindowInfo, kCGWindowListOptionOnScreenOnly, kCGNullWindowID
windows = CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly, kCGNullWindowID)
has_names = any(w.get('kCGWindowName', '') for w in windows if w.get('kCGWindowOwnerName') != '')
exit(0 if has_names else 1)
" 2>/dev/null; then
    echo -e "${GREEN}GRANTED${NC}"
else
    echo -e "${RED}NOT GRANTED${NC}"
    echo -e "${YELLOW}  -> System Settings > Privacy & Security > Screen Recording${NC}"
    echo "     Add your terminal app"
fi

# Check Automation permission
echo -n "Automation permission: "
if osascript -e 'tell application "Finder" to get name of front window' &>/dev/null; then
    echo -e "${GREEN}GRANTED${NC}"
else
    echo -e "${YELLOW}UNKNOWN (will prompt on first use)${NC}"
    echo "     macOS will ask when the agent first sends AppleScript commands"
fi

echo ""
echo "=== API Key Setup ==="
echo "Store your Gemini API key in macOS Keychain:"
echo "  security add-generic-password -s computer-control-agent -a gemini-api-key -w 'YOUR_KEY'"
echo ""
echo "For Claude API:"
echo "  security add-generic-password -s computer-control-agent -a anthropic-api-key -w 'YOUR_KEY'"
echo ""
echo "For OpenAI API:"
echo "  security add-generic-password -s computer-control-agent -a openai-api-key -w 'YOUR_KEY'"
