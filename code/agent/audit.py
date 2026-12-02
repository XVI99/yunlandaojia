"""Durable local action audit; deliberately excludes prompts, credentials and raw evidence."""
import json
import sqlite3
import threading
from datetime import datetime, timezone


class AuditStore:
    def __init__(self, path):
        self.connection = sqlite3.connect(str(path), check_same_thread=False, timeout=10)
        self.lock = threading.RLock()
        self.connection.execute('''CREATE TABLE IF NOT EXISTS incident_audit (
            sequence INTEGER PRIMARY KEY AUTOINCREMENT, incident_id TEXT NOT NULL,
            recorded_at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
            outcome TEXT NOT NULL, details TEXT NOT NULL)''')
        self.connection.execute('CREATE INDEX IF NOT EXISTS audit_incident ON incident_audit(incident_id, sequence)')
        self.connection.commit()

    def append(self, incident_id, actor, action, outcome, details=None):
        with self.lock, self.connection:
            self.connection.execute('INSERT INTO incident_audit(incident_id,recorded_at,actor,action,outcome,details) VALUES(?,?,?,?,?,?)',
                                    (incident_id, datetime.now(timezone.utc).isoformat(), actor, action, outcome,
                                     json.dumps(details or {}, ensure_ascii=False)))

    def list(self, incident_id, after=0, limit=100):
        with self.lock:
            rows = self.connection.execute('SELECT sequence,recorded_at,actor,action,outcome,details FROM incident_audit WHERE incident_id=? AND sequence>? ORDER BY sequence LIMIT ?',
                                           (incident_id, after, limit)).fetchall()
        return [dict(sequence=r[0], recorded_at=r[1], actor=r[2], action=r[3], outcome=r[4], details=json.loads(r[5])) for r in rows]

    def close(self):
        with self.lock:
            self.connection.close()
