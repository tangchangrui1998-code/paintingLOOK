"""Private GitHub bookmarks and case requests. No fetching or publication to reports."""
import argparse
import fcntl
import json
import os
import re
import stat
import sys
from datetime import date, datetime
from urllib.parse import urlsplit

from .collectors import scout
from .common import ROOT, TZ, check_url, write

FILE = "data/repo-cases.json"
FIELDS = {"product", "design", "distribution", "monetization", "limits", "test"}


def _today():
    return datetime.now(TZ).date().isoformat()


def _require(ok):
    if not ok:
        raise ValueError("invalid case data")


def _identifier(value):
    _require(type(value) is int and 0 < value < 2**53)
    return value


def _day(value):
    _require(isinstance(value, str) and date.fromisoformat(value).isoformat() == value)
    return value


def _text(value):
    _require(isinstance(value, str) and value.strip() and len(value) <= 2000
             and not re.search(r"[\x00-\x08\x0b-\x1f\ud800-\udfff]", value))
    return value.strip()


def _study(name, data):
    _require(isinstance(data, dict) and set(data) == FIELDS | {"urls"})
    urls = data["urls"]
    _require(isinstance(urls, list) and 1 <= len(urls) <= 15)
    for url in urls:
        _require(_text(url) == url)
        link = urlsplit(check_url(url))
        _require(link.port is None and re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", link.netloc, re.I))
    origin = "https://github.com/" + name.lower()
    _require(any(u.rstrip("/").lower() == origin for u in urls))
    return {**{k: _text(data[k]) for k in sorted(FIELDS)}, "urls": urls}


def _snapshot(root, ident):
    rows = scout.latest(root / "data/scout", _today()).get("repos", [])
    for r in rows:
        if type(r.get("id")) is not int or r["id"] != ident or r.get("private"):
            continue
        name = r["name"]
        _require(isinstance(name, str) and scout.NAME.fullmatch(name))
        zh = scout.read(root / "intel/repo-zh.json", {}).get(str(ident), {}).get("summary", "")
        intro = _text(zh) if zh.strip() else scout.clean(r.get("intro"))
        return dict(id=ident, name=name, day=_day(r["day"]), intro=intro,
                    flagged=False, requested="", study=None)
    raise LookupError("repository not in the latest public sample")


def _load(root):
    try:
        fd = os.open(root / FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return {}
    with os.fdopen(fd, "rb") as stream:
        _require(stat.S_ISREG(os.fstat(fd).st_mode))
        rows = json.load(stream)
    _require(isinstance(rows, list))
    items = {}
    for row in rows:
        _require(isinstance(row, dict) and set(row) == {
            "id", "name", "intro", "day", "flagged", "requested", "study"})
        ident = _identifier(row["id"])
        _require(ident not in items and isinstance(row["name"], str) and scout.NAME.fullmatch(row["name"]))
        _require(type(row["flagged"]) is bool and isinstance(row["intro"], str))
        _day(row["day"])
        if row["requested"] != "":
            _day(row["requested"])
        if row["study"] is not None:
            _require(not row["requested"] and isinstance(row["study"], dict))
            study = row["study"].copy()
            _day(study.pop("date", None))
            _study(row["name"], study)
        items[ident] = row
    return items


def feed(root):
    return {"items": list(_load(root).values())}


def _update(root, ident, action, study=None):
    # CLI review and dashboard edits serialize on a private lock, independent of collection.
    folder = root / "data"
    folder.mkdir(exist_ok=True)
    fd = os.open(folder / ".repo-cases.lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        items = _load(root)
        row = items.get(ident)
        before = row.copy() if row else None
        if row is None:
            if action not in ("flag", "request"):
                raise LookupError("unknown case")
            row = items[ident] = _snapshot(root, ident)
        if action in ("flag", "unflag"):
            row["flagged"] = action == "flag"
        elif action == "request":
            row["flagged"] = True
            if not row["study"] and not row["requested"]:
                row["requested"] = _today()
        elif action == "cancel":
            row["requested"] = ""
        elif action == "publish":
            _require(row["requested"] and not row["study"])
            row["study"] = dict(_study(row["name"], study), date=_today())
            row["requested"] = ""
        if not (row["flagged"] or row["requested"] or row["study"]):
            del items[ident]
        rows = list(items.values())
        if before != items.get(ident):
            write(root / FILE, json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
        return {"items": rows}


def change(root, payload):
    _require(isinstance(payload, dict) and set(payload) == {"action", "id"})
    _require(payload["action"] in ("flag", "unflag", "request", "cancel"))
    try:
        return _update(root, _identifier(payload["id"]), payload["action"])
    except (AttributeError, TypeError, RecursionError) as exc:
        raise ValueError("invalid repository snapshot") from exc


def pending(root):
    keys = ("id", "name", "day", "intro", "requested")
    requests = [{k: row[k] for k in keys} for row in feed(root)["items"] if row["requested"]]
    return {"items": sorted(requests, key=lambda row: row["requested"])}


def publish(root, ident, study):
    return _update(root, _identifier(ident), "publish", study)


def main():
    cli = argparse.ArgumentParser(description="查看仓库拆解请求，或将核实后的案例存回本机")
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("pending")
    commands.add_parser("publish").add_argument("id", type=int)
    args = cli.parse_args()
    try:
        if args.command == "pending":
            print(json.dumps(pending(ROOT), ensure_ascii=False, indent=2))
        else:
            publish(ROOT, args.id, json.load(sys.stdin))
            print("已保存至本机开源案例。")
    except (OSError, ValueError, TypeError, LookupError, RecursionError):
        cli.error("请检查待拆解编号、案例字段、仓库来源和文件权限。")


if __name__ == "__main__":
    main()
