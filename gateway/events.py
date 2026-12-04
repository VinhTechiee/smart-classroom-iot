"""Store recent changes reported by a classroom over MQTT."""

import sqlite3
from pathlib import Path


EVENT_FIELDS = ("motion", "lamp", "door", "doorAuto")
EVENT_LIMIT = 40


class EventHistory:
    def __init__(self, path: Path | str, device_id: str):
        self.device_id = device_id
        self.previous: dict[str, bool] = {}
        if isinstance(path, Path):
            path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=0.5)
        try:
            with self.db:
                self.db.execute("""
                    CREATE TABLE IF NOT EXISTS events (
                        id INTEGER PRIMARY KEY, device TEXT NOT NULL,
                        timestamp INTEGER NOT NULL, field TEXT NOT NULL, state INTEGER NOT NULL
                    )
                """)
                self.db.execute("CREATE INDEX IF NOT EXISTS events_by_device ON events (device, id)")
        except sqlite3.Error:
            self.close()
            raise

    def observe(self, readings: dict, timestamp: int):
        states = {field: readings[field] for field in EVENT_FIELDS if type(readings.get(field)) is bool}
        changes = [
            (self.device_id, timestamp, field, state) for field, state in states.items()
            if field in self.previous and self.previous[field] != state
        ]
        if changes:
            with self.db:
                self.db.executemany(
                    "INSERT INTO events (device, timestamp, field, state) VALUES (?, ?, ?, ?)", changes,
                )
        self.previous.update(states)

    def recent(self) -> list[dict]:
        field_parameters = ", ".join("?" for _ in EVENT_FIELDS)
        rows = self.db.execute(
            f"SELECT timestamp, field, state FROM events WHERE device = ? AND field IN ({field_parameters}) "
            "ORDER BY id DESC LIMIT ?",
            (self.device_id, *EVENT_FIELDS, EVENT_LIMIT),
        )
        return [{"timestamp": timestamp, "field": field, "state": bool(state)} for timestamp, field, state in rows]

    def close(self):
        self.db.close()
