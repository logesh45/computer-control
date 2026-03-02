"""Application management via NSWorkspace and NSRunningApplication."""

from __future__ import annotations

import asyncio
import logging

from AppKit import NSRunningApplication, NSWorkspace
from Foundation import NSURL

from agent.memory.app_registry import AppRegistry

logger = logging.getLogger(__name__)

# Activation option to bring app to front even if another app is active
_ACTIVATE_IGNORING_OTHERS = 1 << 1  # NSApplicationActivateIgnoringOtherApps


class AppController:
    """Control macOS applications — launch, activate, close."""

    def __init__(self, registry: AppRegistry | None = None):
        self._registry = registry or AppRegistry()
        self._workspace = NSWorkspace.sharedWorkspace()

    def get_running_apps(self) -> list[str]:
        """Get names of all running applications."""
        apps = self._workspace.runningApplications()
        return [
            app.localizedName()
            for app in apps
            if app.localizedName() and app.activationPolicy() == 0  # NSApplicationActivationPolicyRegular
        ]

    def get_frontmost_app(self) -> str:
        """Get the name of the frontmost application."""
        app = self._workspace.frontmostApplication()
        return app.localizedName() if app else ""

    def is_running(self, app_name: str) -> bool:
        """Check if an application is currently running."""
        return self._find_running_app(app_name) is not None

    def activate_app(self, app_name: str) -> bool:
        """Bring an application to the foreground."""
        app = self._find_running_app(app_name)
        if app:
            app.activateWithOptions_(_ACTIVATE_IGNORING_OTHERS)
            logger.info("Activated: %s", app_name)
            return True
        # App not running — try to launch it
        return self.open_app(app_name)

    def open_app(self, app_name: str) -> bool:
        """Launch an application by name."""
        bundle_id = self._registry.get_bundle_id(app_name)
        if bundle_id:
            result = self._workspace.launchAppWithBundleIdentifier_options_additionalEventParamDescriptor_launchIdentifier_(
                bundle_id, 0, None, None
            )
            if result:
                logger.info("Launched via bundle ID: %s (%s)", app_name, bundle_id)
                return True

        # Fallback: launch by name
        result = self._workspace.launchApplication_(app_name)
        if result:
            logger.info("Launched by name: %s", app_name)
            return True

        logger.error("Failed to launch: %s", app_name)
        return False

    async def close_window(self, app_name: str, window_title: str | None = None) -> bool:
        """Close a window via AppleScript (the only reliable cross-app method)."""
        from agent.hands.applescript import AppleScriptBridge

        bridge = AppleScriptBridge()
        if window_title:
            script = (
                f'tell application "{app_name}" to close '
                f'(first window whose name is "{window_title}")'
            )
        else:
            script = f'tell application "{app_name}" to close front window'

        result = await bridge.run(script)
        return result is not None

    def _find_running_app(self, app_name: str) -> NSRunningApplication | None:
        """Find a running app by name or bundle ID."""
        # Try bundle ID first
        bundle_id = self._registry.get_bundle_id(app_name)
        if bundle_id:
            apps = NSRunningApplication.runningApplicationsWithBundleIdentifier_(bundle_id)
            if apps and len(apps) > 0:
                return apps[0]

        # Fall back to name matching
        name_lower = app_name.lower()
        for app in self._workspace.runningApplications():
            localized = app.localizedName()
            if localized and localized.lower() == name_lower:
                return app
        return None
