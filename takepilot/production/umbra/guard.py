"""Independent, offline media QA for the five UMBRA source shots.

Use "cases" to exercise synthetic faults, "verify" to check the browser export.
The checker itself never opens or decodes video. Only this CLI reads the clips.
"""
import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
import unicodedata
from fractions import Fraction
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3] / "output" / "umbra"
CASES = ROOT / "cases"
IDS = ["S%02d" % n for n in range(1, 6)]
COLUMNS = ("shot_id", "decision", "selected_or_candidate")


def name_key(name):
    return unicodedata.normalize("NFC", name).casefold()


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for data in iter(lambda: f.read(1024 * 1024), b""):
            h.update(data)
    return h.hexdigest()


def run(*args):
    return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, errors="replace", timeout=60, check=True)


def inspect_clip(path):
    """Decode every frame. A fade at the beginning or end is allowed."""
    errors, evidence = [], {}

    def require(condition, issue):
        if not condition:
            errors.append(issue)

    # Restrict both processes to the local MP4 demuxer and local file access.
    source = ["-protocol_whitelist", "file", "-f", "mov", "-i", str(path)]
    fields = ("frame=media_type,best_effort_timestamp_time:"
              "stream=codec_type,codec_name,duration,start_time,width,height,avg_frame_rate,nb_frames,"
              "sample_rate,channels:stream_side_data=rotation")
    try:
        result = run("ffprobe", "-v", "error", *source, "-show_entries", fields, "-of", "json")
        probe = json.loads(result.stdout)
        if result.stderr.strip():
            return ["decode_error"], evidence
        video = [s for s in probe["streams"] if s["codec_type"] == "video"]
        audio = [s for s in probe["streams"] if s["codec_type"] == "audio"]
        require(len(video) == 1, "missing_video" if not video else "multiple_video_tracks")
        require(len(audio) == 1, "missing_audio" if not audio else "multiple_audio_tracks")
        if errors:
            return errors, evidence
        v, a = video[0], audio[0]
        pts = [float(f["best_effort_timestamp_time"]) for f in probe["frames"]
               if f["media_type"] == "video"]
        evidence.update(video_codec=v["codec_name"], audio_codec=a["codec_name"],
                        frames=len(pts), fps=float(Fraction(v["avg_frame_rate"])),
                        width=v["width"], height=v["height"], video_seconds=float(v["duration"]),
                        audio_seconds=float(a["duration"]), channels=a["channels"],
                        sample_rate=int(a["sample_rate"]))
        require((v["width"], v["height"]) == (1920, 1080), "resolution")
        require(not any(d.get("rotation", 0) % 360 for d in v.get("side_data_list", [])), "rotation")
        require(len(pts) == 96, "frame_count")
        require(len(pts) == int(v.get("nb_frames", len(pts))), "incomplete_decode")
        require(evidence["fps"] == 24, "frame_rate")
        require(all(abs(t - i / 24) < 0.001 for i, t in enumerate(pts)), "frame_timing")
        require(abs(evidence["video_seconds"] - 4) < 0.001, "video_duration")
        # Permit at most one AAC packet of timing slack for encoder padding.
        require(abs(evidence["audio_seconds"] - 4) <= 1024 / 48000, "audio_duration")
        require(abs(float(a["start_time"])) <= 1024 / 48000, "audio_offset")
        require(evidence["sample_rate"] == 48000, "sample_rate")
        require(a["channels"] == 2, "channels")
    except (subprocess.SubprocessError, ValueError, KeyError, ZeroDivisionError, TypeError):
        return ["unreadable"], evidence

    vf = ("scale=256:144,format=yuv420p,signalstats,"
          "metadata=mode=print:key=lavfi.signalstats.YMAX,"
          "metadata=mode=print:key=lavfi.signalstats.YDIF")
    try:
        log = run("ffmpeg", "-hide_banner", "-nostats", "-loglevel", "info", "-xerror",
                  *source, "-map", "0:v:0", "-map", "0:a:0", "-vf", vf, "-af",
                  "astats=measure_perchannel=Peak_level:measure_overall=none",
                  "-f", "null", "-").stderr
    except subprocess.SubprocessError:
        return errors + ["decode_error"], evidence
    ymax = [float(x) for x in re.findall(r"lavfi\.signalstats\.YMAX=([0-9.]+)", log)]
    ydiff = [float(x) for x in re.findall(r"lavfi\.signalstats\.YDIF=([0-9.eE+-]+)", log)]
    peaks = [max(-120., float(x)) for x in re.findall(r"Peak level dB: (-?inf|-?[0-9.]+)", log)]
    if len(ymax) != len(pts) or len(ydiff) != len(pts) or not pts or len(peaks) != a["channels"]:
        return errors + ["missing_measurements"], evidence
    evidence.update(peak_dbfs=peaks, max_luma=max(ymax), max_frame_delta=max(ydiff))
    require(max(ymax) > 20, "black_picture")
    require(max(ydiff) > 0.01, "frozen_picture")
    require(min(peaks) > -75, "silent" if max(peaks) <= -75 else "silent_channel")
    return errors, evidence


def selection(rows, hashes, dirs):
    index, selected, errors, seen = {}, [], [], set()
    for folder in dirs:
        for path in folder.iterdir():
            if path.is_file() and not path.is_symlink():
                index.setdefault(name_key(path.name), []).append(path)
    if [row["shot_id"] for row in rows] != IDS:
        errors.append("shot_order_or_count")
    for row in rows:
        shot, decision, name = (row[k] for k in COLUMNS)
        if decision != "ready":
            errors.append("not_ready")
        if not name or not name.lower().endswith(".mp4") or any(c in name for c in "/\\:"):
            errors.append("invalid_name")
            continue
        if name_key(name) in seen:
            errors.append("file_reused")
        seen.add(name_key(name))
        found = index.get(name_key(name), [])
        if len(found) != 1:
            errors.append("ambiguous_file" if found else "missing_file")
            continue
        path = found[0]
        if path.name != name:
            errors.append("name_changed")
        if name not in hashes:
            errors.append("missing_baseline")
        elif digest(path) != hashes[name]:
            errors.append("hash_changed")
        selected.append((shot, path))
    return selected, sorted(set(errors))


def verify(report, hashes_file, dirs):
    audit = {"source": "independent FFmpeg and ffprobe checks", "passed": False, "clips": []}
    try:
        with report.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f, strict=True)
            fields = reader.fieldnames or []
            if not set(COLUMNS).issubset(fields) or len(set(fields)) != len(fields):
                raise ValueError("Missing or duplicate report header")
            rows = list(reader)
            if any(None in row or None in row.values() for row in rows):
                raise ValueError("Inconsistent report row length")
        hashes = json.loads(hashes_file.read_text(encoding="utf-8-sig"))
        if not isinstance(hashes, dict):
            raise ValueError("Expected filename to digest mapping")
        chosen, audit["errors"] = selection(rows, hashes, dirs)
        if audit["errors"]:
            return audit
        for shot, path in chosen:
            errors, facts = inspect_clip(path)
            sha = digest(path)
            if sha != hashes[path.name]:
                errors.append("hash_changed")
            audit["clips"].append(dict(shot_id=shot, file=path.name, sha256=sha, errors=errors, **facts))
        audit["passed"] = all(not c["errors"] for c in audit["clips"])
    except (OSError, ValueError, csv.Error) as exc:
        audit["errors"] = ["invalid_inputs"]
        audit["detail"] = str(exc)
    return audit


def synth(path, *, video="moving", seconds=4, audio_seconds=4, fps=24,
          size="1920:1080", audio="noise", rate=48000, seed=760):
    """Small MJPEG/AAC MP4 fixtures need no hardware encoder or external assets."""
    args = ["ffmpeg", "-v", "error", "-nostdin", "-y"]
    if video:
        source = ("testsrc2=size=480x270" if video != "black" else "color=black:size=480x270")
        args += ["-f", "lavfi", "-i", f"{source}:rate={fps}:duration={seconds}"]
    if audio:
        signal = ("anullsrc=cl=stereo" if audio == "silent" else f"anoisesrc=a=0.05:c=pink:s={seed}")
        args += ["-f", "lavfi", "-i", f"{signal}:r={rate}:d={audio_seconds}"]
    if video:
        vf = f"pad={size}:(ow-iw)/2:(oh-ih)/2"
        if video == "freeze":
            vf += ",trim=end_frame=1,tpad=stop_mode=clone:stop=95"
        if video == "fades":
            vf += ",fade=t=in:d=0.3,fade=t=out:st=3.7:d=0.3"
        args += ["-vf", vf, "-c:v", "mjpeg", "-q:v", "12", "-pix_fmt", "yuvj420p"]
    if audio:
        if audio == "one_silent":
            args += ["-af", "pan=stereo|c0=c0|c1=0*c0"]
        args += ["-c:a", "aac", "-ac", "1" if audio == "mono" else "2"]
    run(*args, "-movflags", "+faststart", str(path))


def fault_suite():
    CASES.mkdir(exist_ok=True, parents=True)
    a, b = CASES / "source", CASES / "collision"
    for path in (a, b):
        path.mkdir(exist_ok=True)
    records = []

    def record(name, actual, expected=(), **details):
        passed = set(expected) == set(actual)
        records.append(dict(name=name, expected=list(expected), observed=actual,
                            passed=passed, **details))
        if not passed:
            print(f"{name} expected {expected} but found {actual}")

    # The positive baseline includes a Unicode name, a comma and a short fade.
    files = ["镜头,一.mp4", "S02.mp4", "S03.mp4", "S04.mp4", "S05.mp4"]
    rows = [dict(zip(COLUMNS, (shot, "ready", name))) for shot, name in zip(IDS, files)]
    for i, name in enumerate(files):
        synth(a / name, video="fades" if i == 0 else "moving", seed=100 + i)
    hashes = {path: digest(a / path) for path in files}
    sha_file, manifest = CASES / "sha256.json", CASES / "control.csv"
    save(sha_file, hashes)
    with manifest.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    result = verify(manifest, sha_file, [a])
    record("five_valid_with_fades", [] if result["passed"] else ["positive_failed"], audit=result)

    # Negative fixtures are separate from the positive files and from production.
    experiments = [
        ("short", {"seconds": 2.5, "audio_seconds": 2.5},
         ["video_duration", "audio_duration", "frame_count"]),
        ("video_too_short_audio_full", {"seconds": 2.5}, ["video_duration", "frame_count"]),
        ("short_audio", {"audio_seconds": 2}, ["audio_duration"]),
        ("no_audio", {"audio": None}, ["missing_audio"]),
        ("audio_only", {"video": None}, ["missing_video"]),
        ("silence", {"audio": "silent"}, ["silent"]),
        ("silent_right", {"audio": "one_silent"}, ["silent_channel"]),
        ("mono", {"audio": "mono"}, ["channels"]),
        ("sample_rate", {"rate": 44100}, ["sample_rate"]),
        ("black", {"video": "black"}, ["black_picture", "frozen_picture"]),
        ("frozen", {"video": "freeze"}, ["frozen_picture"]),
        ("small", {"size": "1280:720"}, ["resolution"]),
        ("rate_30", {"fps": 30}, ["frame_rate", "frame_timing", "frame_count"]),
    ]
    for kind, settings, expected in experiments:
        path = CASES / (kind + ".mp4")
        synth(path, **settings)
        errors, evidence = inspect_clip(path)
        record(kind, errors, expected, evidence=evidence)
    original = (a / files[0]).read_bytes()
    start = original.index(b"mdat") + 5
    damaged = original[:start] + bytes(50_000) + original[start + 50_000:]
    for name, data, issues in [
            ("truncated", original[:len(original)//2],
             ["incomplete_decode", "frame_count", "video_duration", "audio_duration"]),
            ("damaged", damaged, ["decode_error"]),
            ("fake_extension", b"not an MP4 file", ["unreadable"]),
            ("empty", b"", ["unreadable"])]:
        path = CASES / (name + ".mp4")
        path.write_bytes(data)
        errors, _ = inspect_clip(path)
        record(name, errors, issues)

    def select(name, expected, custom=rows, dirs=(a,), baseline=hashes):
        _, errors = selection(custom, baseline, dirs)
        record(name, errors, [expected])

    def first(**changes):
        return [{**rows[0], **changes}] + rows[1:]

    select("missing_shot", "shot_order_or_count", rows[:-1])
    _, extra_errors = selection(rows + [dict(rows[0], shot_id="extra")], hashes, [a])
    record("extra_shot", extra_errors, ["shot_order_or_count", "file_reused"])
    select("wrong_order", "shot_order_or_count", rows[::-1])
    select("duplicate_id", "shot_order_or_count", first(shot_id="S03"))
    select("needs_review", "not_ready", first(decision="pending_review"))
    select("empty_choice", "invalid_name", first(selected_or_candidate=""))
    select("path_in_choice", "invalid_name", first(selected_or_candidate="../S02.mp4"))
    select("reused", "file_reused", first(selected_or_candidate="S02.mp4"))
    select("gone", "missing_file", first(selected_or_candidate="missing.mp4"))
    select("no_fingerprint", "missing_baseline", baseline={k: hashes[k] for k in files[1:]})
    # Replace with a valid but different clip. Its technical parameters still pass.
    shutil.copyfile(a / files[1], b / files[0])
    select("duplicate_directories", "ambiguous_file", dirs=[a, b])
    shutil.copyfile(a / files[1], a / files[0])
    try:
        select("replaced", "hash_changed")
    finally:
        (a / files[0]).write_bytes(original)
    for key, data in [("bad_header", "shot_id,decision\nS01,ready"),
                      ("duplicate_header", ",".join(COLUMNS) + ",decision"),
                      ("ragged_row", ",".join(COLUMNS) + "\nS01,ready")]:
        path = CASES / (key + ".csv")
        path.write_text(data, encoding="utf-8")
        record(key, verify(path, sha_file, [a])["errors"], ["invalid_inputs"])
    return {"passed": all(item["passed"] for item in records),
            "passed_count": sum(item["passed"] for item in records),
            "total": len(records), "cases": records}


def save(path, result):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(required=True, dest="action")
    cmd.add_parser("cases", help="Build local fault fixtures and assert gate behavior")
    gate = cmd.add_parser("verify", help="Check the five selected MP4s and approval hashes")
    gate.add_argument("--report", type=Path, default=ROOT / "reports/delivery-report.csv")
    gate.add_argument("--hashes", type=Path, default=ROOT / "work/sha256.json")
    gate.add_argument("--dirs", type=Path, nargs="+", default=[ROOT / "initial", ROOT / "repairs"])
    args = parser.parse_args()
    for binary in ("ffmpeg", "ffprobe"):
        if not shutil.which(binary):
            parser.error(f"Missing {binary} in PATH")
    if args.action == "cases":
        output = CASES / "results.json"
        result = fault_suite()
        print(f"Cases passed {result['passed_count']}/{result['total']}")
    else:
        output = ROOT / "reports/guard.json"
        result = verify(args.report, args.hashes, args.dirs)
        print("Manifest", result.get("errors") or "OK")
        for clip in result["clips"]:
            print(clip["shot_id"], clip["file"], clip["errors"] or "OK")
    save(output, result)
    print("PASS" if result["passed"] else "FAIL", output)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
