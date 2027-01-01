"""Copies every image Claude has seen into "photos" and builds gallery.html. Nothing leaves this computer."""
import base64, glob, hashlib, json, os, sys, webbrowser
from pathlib import Path

from paths import CODE, OUT, ROOT

PHOTOS = OUT / "photos"
INDEX = PHOTOS / "index.json"
KINDS = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}


def read_new(path, state):
    """Reads what was added to a transcript since last time (they only grow)."""
    with open(path, "rb") as f:
        if f.seek(0, 2) < state["pos"]:
            state.update(pos=0, calls={})
        f.seek(state["pos"])
        for line in f:
            if not line.endswith(b"\n"):
                break  # still being written
            state["pos"] += len(line)
            if b'"tool_use"' not in line and b'"base64"' not in line and b'-title"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("type") in ("ai-title", "custom-title"):
                state["title"] = d.get("aiTitle") or d.get("customTitle") or state["title"]
            m = d.get("message")
            if not isinstance(m, dict) or not isinstance(m.get("content"), list):
                continue
            for b in m["content"]:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use":
                    a = b.get("input") or {}
                    what = next((str(a[k]) for k in ("file_path", "url", "action", "path") if a.get(k)), "")
                    name = str(b.get("name")).removeprefix("mcp__").replace("__", " / ")
                    state["calls"][b.get("id")] = [name, what[:200]]
                inner = b.get("content") if b.get("type") == "tool_result" else [b]
                for x in inner if isinstance(inner, list) else []:
                    src = x.get("source") if isinstance(x, dict) and x.get("type") == "image" else None
                    if not src or src.get("type") != "base64" or src.get("media_type") not in KINDS:
                        continue
                    try:
                        raw = base64.b64decode(src["data"])
                    except (ValueError, KeyError):
                        continue
                    file = f'{hashlib.sha1(raw).hexdigest()[:20]}.{KINDS[src["media_type"]]}'
                    if not (PHOTOS / file).exists():
                        (PHOTOS / file).write_bytes(raw)
                    name, what = state["calls"].get(b.get("tool_use_id"), ["attached by you", ""])
                    state["items"][file] = [d.get("timestamp") or "", name, what]


def update(paths=None, progress=False):
    PHOTOS.mkdir(exist_ok=True)
    try:
        index = json.loads(INDEX.read_text("utf-8"))
    except (OSError, ValueError):
        index = {}
    paths = paths or glob.glob(str(ROOT / "**" / "*.jsonl"), recursive=True)
    changed = False
    for i, p in enumerate(paths, 1):
        state = index.get(p) or {"pos": 0, "calls": {}, "items": {}, "title": None}
        try:
            if os.path.getsize(p) != state["pos"]:
                read_new(p, state)
                index[p] = state
                changed = True
        except OSError:
            continue
        if progress and (i % 100 == 0 or i == len(paths)):
            print(f"  looked through {i} of {len(paths)} transcripts", flush=True)
    if changed or not (OUT / "gallery.html").exists():
        part = PHOTOS / "index.tmp"
        part.write_text(json.dumps(index), "utf-8")
        os.replace(part, INDEX)
        return build(index)


def build(index):
    photos = {}
    for path, state in index.items():
        parts = Path(path).relative_to(ROOT).parts
        sid = parts[1].removesuffix(".jsonl")
        main = index.get(str(ROOT / parts[0] / f"{sid}.jsonl")) or state
        title = main["title"] or sid[:8]
        for file, (ts, name, what) in state["items"].items():
            # the same picture can sit in several transcripts: keep the first time it was seen
            if file not in photos or ts < photos[file][0]:
                photos[file] = [ts, name, what, file, title]
    rows = sorted(photos.values(), reverse=True)
    blob = json.dumps(rows).replace("<", "\\u003c")
    page = (CODE / "gallery_template.html").read_text("utf-8").replace("/*DATA*/[]", blob)
    part = OUT / "gallery.tmp"
    part.write_text(page, "utf-8", errors="replace")
    try:
        os.replace(part, OUT / "gallery.html")
    except OSError:
        pass
    return len(rows)


if __name__ == "__main__":
    print("Collecting every image from your history (the first run takes a while)...")
    update(progress=True)
    if "--no-open" not in sys.argv:
        webbrowser.open((OUT / "gallery.html").as_uri())
