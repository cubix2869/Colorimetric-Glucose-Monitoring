"""Local SQLite store for experimental measurement history (no photos stored by default)."""
from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from pathlib import Path

DEFAULT_DB = Path(os.environ.get("BST_DB_PATH", Path(__file__).resolve().parents[2] / "data" / "local" / "history.sqlite3"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS measurements (
  id TEXT PRIMARY KEY,
  created_at REAL NOT NULL,
  sensor_profile TEXT NOT NULL,
  model_id TEXT,
  model_version TEXT,
  status TEXT NOT NULL,
  estimate_mgdl REAL,
  interval_lo REAL,
  interval_hi REAL,
  lab_l REAL, lab_a REAL, lab_b REAL,
  calibrated INTEGER NOT NULL,
  quality_json TEXT,
  data_category TEXT NOT NULL DEFAULT 'user_experimental',
  note TEXT
);
"""


class Store:
    def __init__(self, path: Path | str = DEFAULT_DB):
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def add(self, rec: dict) -> dict:
        rid = str(uuid.uuid4())
        lab = rec.get("lab") or [None, None, None]
        iv = rec.get("interval_mgdl") or [None, None]
        self.conn.execute(
            "INSERT INTO measurements VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (rid, time.time(), rec["sensor_profile"], rec.get("model_id"), rec.get("model_version"), rec["status"],
             rec.get("estimate_mgdl"), iv[0], iv[1], lab[0], lab[1], lab[2], int(bool(rec.get("calibrated"))),
             json.dumps(rec.get("quality", {})), rec.get("data_category", "user_experimental"),
             (rec.get("note") or "")[:500]),
        )
        self.conn.commit()
        return self.get(rid)

    def get(self, rid: str) -> dict | None:
        r = self.conn.execute("SELECT * FROM measurements WHERE id=?", (rid,)).fetchone()
        return self._row(r) if r else None

    def list(self, limit: int = 200) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM measurements ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [self._row(r) for r in rows]

    def delete(self, rid: str) -> bool:
        cur = self.conn.execute("DELETE FROM measurements WHERE id=?", (rid,))
        self.conn.commit()
        return cur.rowcount > 0

    def delete_all(self) -> int:
        cur = self.conn.execute("DELETE FROM measurements")
        self.conn.commit()
        return cur.rowcount

    @staticmethod
    def _row(r: sqlite3.Row) -> dict:
        d = dict(r)
        d["quality"] = json.loads(d.pop("quality_json") or "{}")
        d["calibrated"] = bool(d["calibrated"])
        return d
