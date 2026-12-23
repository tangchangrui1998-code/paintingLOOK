"""SQLite connection and durable receipts for whole pipeline runs."""
from contextlib import closing, contextmanager
import sqlite3
from tempfile import TemporaryDirectory
from pathlib import Path

from .common import ROOT
from . import store


def connect(path):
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
    """)
    store.migrate(db)
    db.execute("""
        CREATE TABLE IF NOT EXISTS pipeline_runs(
          id INTEGER PRIMARY KEY, started TEXT NOT NULL, finished TEXT,
          action TEXT NOT NULL, status TEXT NOT NULL, summary TEXT NOT NULL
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
            if not original.execute("SELECT 1 FROM sqlite_master WHERE name='pipeline_runs'").fetchone():
                _backup(original, root / "data/backups/pre-workbench.sqlite")
    with closing(connect(path)) as db:
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("数据库校验失败")
