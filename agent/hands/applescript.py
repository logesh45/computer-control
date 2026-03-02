"""AppleScript bridge for complex app-specific automation."""

from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger(__name__)


class AppleScriptBridge:
    """Execute AppleScript commands via osascript."""

    async def run(self, script: str) -> str | None:
        """Execute an AppleScript and return stdout, or None on error."""
        try:
            proc = await asyncio.create_subprocess_exec(
                "osascript", "-e", script,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=10)

            if proc.returncode != 0:
                error_msg = stderr.decode().strip() if stderr else "Unknown error"
                logger.error("AppleScript error: %s (script: %s)", error_msg, script[:100])
                return None

            return stdout.decode().strip() if stdout else ""
        except asyncio.TimeoutError:
            logger.error("AppleScript timeout: %s", script[:100])
            return None
        except FileNotFoundError:
            logger.error("osascript not found")
            return None

    async def menu_select(self, app_name: str, menu_path: list[str]) -> bool:
        """Navigate and click a menu item via System Events.

        Example: menu_select("Safari", ["File", "Save As..."])
        """
        if not menu_path:
            return False

        # Build the menu navigation chain
        menu_item = menu_path[-1]
        menu_chain = menu_path[:-1]

        click_target = f'menu item "{menu_item}"'
        for menu_name in reversed(menu_chain):
            click_target = f'menu "{menu_name}" of menu bar item "{menu_name}"'
            break  # Only need the first menu bar item

        # Build the full script
        if len(menu_path) == 1:
            # Single-level: click menu bar item directly
            script = (
                f'tell application "System Events" to tell process "{app_name}" '
                f'to click menu bar item "{menu_path[0]}" of menu bar 1'
            )
        elif len(menu_path) == 2:
            script = (
                f'tell application "System Events" to tell process "{app_name}" '
                f'to click menu item "{menu_path[1]}" of menu 1 '
                f'of menu bar item "{menu_path[0]}" of menu bar 1'
            )
        else:
            # Multi-level submenu
            inner = f'menu item "{menu_path[-1]}"'
            for i in range(len(menu_path) - 2, 0, -1):
                inner = f'menu item "{menu_path[i]}" of menu "{menu_path[i]}" of {inner}'
            script = (
                f'tell application "System Events" to tell process "{app_name}" '
                f'to click {inner} of menu 1 '
                f'of menu bar item "{menu_path[0]}" of menu bar 1'
            )

        result = await self.run(script)
        return result is not None
