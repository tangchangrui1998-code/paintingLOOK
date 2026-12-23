"""Project paths, dates, atomic writes and one writer lock shared by CLI and web."""
from contextlib import contextmanager
from datetime import timedelta, timezone
import fcntl
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
TZ = timezone(timedelta(hours=8))
UTC = timezone.utc


def stamp(when):
    return when.astimezone(UTC).isoformat(timespec='seconds')


def check_url(url):
    parts = urlsplit(url)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or any(c.isspace() or c in "<>\\" for c in url)):
        raise ValueError("expected an HTTPS source link")
    return url


def write(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf8", dir=path.parent, delete=False, suffix=".tmp") as tmp:
        tmp.write(body)
    Path(tmp.name).replace(path)


@contextmanager
def run_lock(root=ROOT):
    (root/"data").mkdir(exist_ok=True)
    with (root/"data"/"run.lock").open("a") as fp:
        fcntl.flock(fp,fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
