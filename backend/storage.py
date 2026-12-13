"""Synchronous SQLite and CSV event storage with a single canonical schema."""
from __future__ import annotations

import csv
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


FIELDS = ("event_id", "timestamp_utc", "pedestrian_status", "warning_light_status", "controller_status", "event_type", "alert_message")
EVENT_TYPES = {"PEDESTRIAN_CHANGE", "WARNING_CHANGE", "CONN_ALERT", "INVALID_FRAME", "SYSTEM_INFO"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class EventStore:
    def __init__(self, db_path: str | Path, csv_path: str | Path):
        self.db_path, self.csv_path = Path(db_path), Path(csv_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        with closing(self._connect()) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS crosswalk_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp_utc TEXT NOT NULL,
                pedestrian_status TEXT NOT NULL CHECK (pedestrian_status IN ('DETECTED','NOT_DETECTED')),
                warning_light_status TEXT NOT NULL CHECK (warning_light_status IN ('ON','OFF')),
                controller_status TEXT NOT NULL CHECK (controller_status IN ('CONNECTED','DISCONNECTED')),
                event_type TEXT NOT NULL CHECK (event_type IN ('PEDESTRIAN_CHANGE','WARNING_CHANGE','CONN_ALERT','INVALID_FRAME','SYSTEM_INFO')),
                alert_message TEXT
            )""")
        self._sync_csv()

    def _connect(self):
        db = sqlite3.connect(self.db_path, timeout=10)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def _sync_csv(self):
        """Regenerate the CSV from committed rows so interrupted appends cannot drift."""
        with self.lock, closing(self._connect()) as db:
            rows = db.execute("SELECT event_id,timestamp_utc,pedestrian_status,warning_light_status,controller_status,event_type,alert_message FROM crosswalk_events ORDER BY event_id").fetchall()
            temp_path = self.csv_path.with_suffix(self.csv_path.suffix + ".tmp")
            with temp_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(FIELDS)
                writer.writerows(rows)
                handle.flush()
            temp_path.replace(self.csv_path)

    def record(self, event_type: str, pedestrian_status: str, warning_light_status: str, controller_status: str, alert_message: str = "", timestamp_utc: str | None = None) -> dict:
        if event_type not in EVENT_TYPES: raise ValueError("Unsupported event_type")
        if pedestrian_status not in {"DETECTED", "NOT_DETECTED"}: raise ValueError("Unsupported pedestrian_status")
        if warning_light_status not in {"ON", "OFF"}: raise ValueError("Unsupported warning_light_status")
        if controller_status not in {"CONNECTED", "DISCONNECTED"}: raise ValueError("Unsupported controller_status")
        timestamp_utc = timestamp_utc or utc_now()
        with self.lock, closing(self._connect()) as db:
            cursor = db.execute("INSERT INTO crosswalk_events(timestamp_utc,pedestrian_status,warning_light_status,controller_status,event_type,alert_message) VALUES(?,?,?,?,?,?)", (timestamp_utc, pedestrian_status, warning_light_status, controller_status, event_type, alert_message))
            event_id = cursor.lastrowid
            db.commit()
            row = db.execute("SELECT event_id,timestamp_utc,pedestrian_status,warning_light_status,controller_status,event_type,alert_message FROM crosswalk_events WHERE event_id=?", (event_id,)).fetchone()
        self._sync_csv()
        return dict(zip(FIELDS, row))

    def list_events(self, limit: int = 200, event_type: str | None = None) -> list[dict]:
        query = "SELECT event_id,timestamp_utc,pedestrian_status,warning_light_status,controller_status,event_type,alert_message FROM crosswalk_events"
        params: list = []
        if event_type and event_type != "ALL": query += " WHERE event_type=?"; params.append(event_type)
        query += " ORDER BY event_id DESC LIMIT ?"; params.append(max(1, min(limit, 1000)))
        with self.lock, closing(self._connect()) as db:
            rows = db.execute(query, params).fetchall()
        return [dict(zip(FIELDS, row)) for row in rows]

    def rotate(self) -> int:
        with self.lock, closing(self._connect()) as db:
            count = db.execute("SELECT COUNT(*) FROM crosswalk_events").fetchone()[0]
            db.execute("DELETE FROM crosswalk_events")
            db.execute("DELETE FROM sqlite_sequence WHERE name='crosswalk_events'")
            db.commit()
        self._sync_csv()
        return count
