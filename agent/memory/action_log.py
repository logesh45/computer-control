"""SQLite action logger for audit trail with before/after screenshots."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import aiosqlite

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS actions (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    action_type TEXT NOT NULL,
    params_json TEXT NOT NULL,
    result_json TEXT,
    screenshot_before BLOB,
    screenshot_after BLOB
)
"""

_CREATE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_actions_timestamp ON actions(timestamp)
"""


class ActionLogger:
    """Async SQLite logger for all executed actions."""

    def __init__(self, db_path: str = "~/.agent/actions.db"):
        self._db_path = Path(db_path).expanduser()
        self._session_id = uuid.uuid4().hex[:12]
        self._db: aiosqlite.Connection | None = None

    async def start(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(str(self._db_path))
        await self._db.execute(_CREATE_TABLE)
        await self._db.execute(_CREATE_INDEX)
        await self._db.commit()

    async def stop(self) -> None:
        if self._db:
            await self._db.close()
            self._db = None

    async def log_action(
        self,
        action_type: str,
        params: dict[str, Any],
        result: dict[str, Any] | None = None,
        screenshot_before: bytes | None = None,
        screenshot_after: bytes | None = None,
    ) -> str:
        if not self._db:
            raise RuntimeError("ActionLogger not started")

        action_id = uuid.uuid4().hex[:16]
        await self._db.execute(
            """INSERT INTO actions
               (id, session_id, timestamp, action_type, params_json,
                result_json, screenshot_before, screenshot_after)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                action_id,
                self._session_id,
                datetime.now().isoformat(),
                action_type,
                json.dumps(params),
                json.dumps(result) if result else None,
                screenshot_before,
                screenshot_after,
            ),
        )
        await self._db.commit()
        return action_id

    async def get_recent(self, n: int = 20) -> list[dict[str, Any]]:
        if not self._db:
            return []

        cursor = await self._db.execute(
            """SELECT id, session_id, timestamp, action_type, params_json, result_json
               FROM actions ORDER BY timestamp DESC LIMIT ?""",
            (n,),
        )
        rows = await cursor.fetchall()
        return [
            {
                "id": row[0],
                "session_id": row[1],
                "timestamp": row[2],
                "action_type": row[3],
                "params": json.loads(row[4]),
                "result": json.loads(row[5]) if row[5] else None,
            }
            for row in rows
        ]

    async def purge_older_than(self, days: int = 30) -> int:
        if not self._db:
            return 0

        cutoff = (datetime.now() - timedelta(days=days)).isoformat()
        cursor = await self._db.execute(
            "DELETE FROM actions WHERE timestamp < ?", (cutoff,)
        )
        await self._db.commit()
        return cursor.rowcount
