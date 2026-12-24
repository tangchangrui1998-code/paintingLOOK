"""SQLite connection and durable receipts for whole pipeline runs."""
from contextlib import closing, contextmanager
import sqlite3
from tempfile import TemporaryDirectory
from pathlib import Path

from .common import ROOT
from . import store


def connect(path, *, root=None):
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS leads(
      url TEXT PRIMARY KEY, source TEXT NOT NULL, published TEXT NOT NULL,
      title TEXT NOT NULL, excerpt TEXT NOT NULL, state TEXT,
      discovered TEXT NOT NULL, seen TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS by_date ON leads(published);
    CREATE TABLE IF NOT EXISTS runs(
      id INTEGER PRIMARY KEY, started TEXT NOT NULL, source TEXT NOT NULL,
      examined INTEGER, added INTEGER, ok INTEGER, detail TEXT
    );
    CREATE TABLE IF NOT EXISTS run_scopes(
      run_id INTEGER PRIMARY KEY REFERENCES runs(id) ON DELETE CASCADE,
      domain TEXT NOT NULL
    );
    """)
    store.migrate(db, root=root)
    db.execute("""
        CREATE TABLE IF NOT EXISTS pipeline_runs(
          id INTEGER PRIMARY KEY, started TEXT NOT NULL, finished TEXT,
          action TEXT NOT NULL, status TEXT NOT NULL, summary TEXT NOT NULL
        )""")
    # Kept outside the observation schema and all report/analysis projections.
    db.execute("""
        CREATE TABLE IF NOT EXISTS private_notebooks(
          book TEXT PRIMARY KEY NOT NULL,
          revision INTEGER NOT NULL CHECK(revision > 0),
          payload TEXT NOT NULL,
          previous_revision INTEGER CHECK(previous_revision >= 0),
          previous_payload TEXT,
          CHECK ((previous_revision IS NULL) = (previous_payload IS NULL))
        )""")
    return db


@contextmanager
def session(root=ROOT):
    """One short-lived connection per request/job. Schema creation runs at startup."""
    uri = (root / "data/radar.sqlite").resolve().as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True, timeout=8)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        yield db


def _backup(original, path):
    path.parent.mkdir(mode=0o700, exist_ok=True)
    if path.is_file() and path.stat().st_size:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as existing:
            if (existing.execute("PRAGMA quick_check").fetchone()[0] == "ok"
                    and existing.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()):
                return
    # A crash can never leave an incomplete copy at the destination.
    with TemporaryDirectory(dir=path.parent) as workdir:
        tmp = Path(workdir) / "before.sqlite"
        with closing(sqlite3.connect(tmp)) as before:
            original.backup(before)
            if before.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise RuntimeError("备份校验失败，停止迁移")
        tmp.chmod(0o600)
        tmp.replace(path)


def initialize(root=ROOT):
    """Called under the pipeline lock. Take an online backup before the first upgrade."""
    path = root / "data/radar.sqlite"
    path.parent.mkdir(exist_ok=True)
    if path.exists():
        with closing(sqlite3.connect(path)) as original:
            tables = {row[0] for row in original.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "pipeline_runs" not in tables:
                _backup(original, root / "data/backups/pre-workbench.sqlite")
            # A running pre-upgrade worker can pick up schema.sql before its
            # Python code is reloaded. Back up before the first backfill too.
            elif "observation_domains" not in tables or original.execute("""
                SELECT 1 FROM observations o LEFT JOIN observation_domains d ON d.item_id=o.id
                WHERE d.item_id IS NULL LIMIT 1
            """).fetchone():
                _backup(original, root / "data/backups/pre-domains.sqlite")
            elif "private_notebooks" not in tables:
                _backup(original, root / "data/backups/pre-notebooks.sqlite")
            elif "manual_version" not in {r[1] for r in original.execute("PRAGMA table_info(observation_domains)")}:
                _backup(original, root / "data/backups/pre-domain-versions.sqlite")
    with closing(connect(path, root=root)) as db:
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("数据库校验失败")
