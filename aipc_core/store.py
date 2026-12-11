"""A transactional SQLite store shared by adapters of the same platform."""

from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3


class SQLiteStore:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS platform_state (namespace TEXT PRIMARY KEY, document TEXT NOT NULL)")

    @contextmanager
    def transaction(self, namespace, initialize):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT document FROM platform_state WHERE namespace = ?", (namespace,)).fetchone()
            state = json.loads(row[0]) if row else initialize()
            yield state
            document = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
            if not row or document != row[0]:
                db.execute(
                    "INSERT INTO platform_state VALUES (?, ?) ON CONFLICT(namespace) DO UPDATE SET document = excluded.document",
                    (namespace, document),
                )

    def delete_namespace(self, namespace):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("DELETE FROM platform_state WHERE namespace = ?", (namespace,))
