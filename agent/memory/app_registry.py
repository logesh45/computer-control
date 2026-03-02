"""App registry — maps friendly app names to macOS bundle IDs with fuzzy matching."""

from __future__ import annotations

import json
from pathlib import Path

_DEFAULT_REGISTRY = Path(__file__).resolve().parent.parent.parent / "configs" / "apps.json"


class AppRegistry:
    """Resolves user-friendly app names to macOS bundle identifiers."""

    def __init__(self, registry_path: Path | None = None):
        self._apps: dict[str, str] = {}  # name -> bundle_id
        self._aliases: dict[str, str] = {}  # alias -> canonical name
        self._load(registry_path or _DEFAULT_REGISTRY)

    def _load(self, path: Path) -> None:
        if not path.exists():
            return
        with open(path) as f:
            data = json.load(f)
        for entry in data.get("apps", []):
            name = entry["name"]
            bundle_id = entry["bundle_id"]
            self._apps[name.lower()] = bundle_id
            for alias in entry.get("aliases", []):
                self._aliases[alias.lower()] = name.lower()

    def get_bundle_id(self, app_name: str) -> str | None:
        key = app_name.lower()
        # Direct match
        if key in self._apps:
            return self._apps[key]
        # Alias match
        if key in self._aliases:
            return self._apps.get(self._aliases[key])
        # Fuzzy: check if input is a substring of any known name
        for name, bundle_id in self._apps.items():
            if key in name or name in key:
                return bundle_id
        return None

    def get_app_name(self, bundle_id: str) -> str | None:
        for name, bid in self._apps.items():
            if bid == bundle_id:
                return name
        return None

    def list_apps(self) -> list[str]:
        return list(self._apps.keys())
