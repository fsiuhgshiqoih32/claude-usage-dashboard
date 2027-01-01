"""Live view of what Claude is doing. A small web server that only this computer can reach."""
import base64, gzip, hashlib, io, json, os, re, subprocess, sys, threading, time, webbrowser
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import photos
from paths import CODE, OUT, ROOT

PORT = int(os.environ.get("CLAUDE_USAGE_PORT") or 8765)
FIRST_READ = 8_000_000  # how far back to look in a transcript when it is first opened
CLIP = 4000  # longest text sent to the page


def recent(count):
    files, folders = [], [str(ROOT)]
    while folders:
        try:
            # much quicker than glob: the change time comes with the folder listing
            with os.scandir(folders.pop()) as found:
                for e in found:
                    if e.is_dir():
                        folders.append(e.path)
                    elif e.name.endswith(".jsonl"):
                        files.append((e.stat().st_mtime, e.path))
        except OSError:
            pass
    return sorted(files, reverse=True)[:count]


def small(raw, kind, size=400):
    """A smaller copy of a picture. Needs Pillow; without it the picture is sent as it is."""
    try:
        from PIL import Image
        picture = Image.open(io.BytesIO(raw))
        picture.thumbnail((size, size))
        out = io.BytesIO()
        picture.convert("RGB").save(out, "JPEG", quality=75)
        return out.getvalue(), "image/jpeg"
    except Exception:  # no Pillow, or a picture it cannot read
        return raw, kind


def scan(count):
    """Images from the most recently changed transcripts, newest first (used by the dashboard)."""
    images = []
    for _, path in recent(count):
        state = Feed()
        state.read(path)
        images += [[i["ts"], i["tool"], i["what"], state.images[i["img"]], state.sessions[i["sid"]]["title"]]
                   for i in state.events if i.get("img") in state.images]
    images.sort(key=lambda x: x[0], reverse=True)
    for i in images[:24]:  # only these are shown, so only these are made smaller
        raw, kind = small(*i[3], size=900)
        i[3] = f"data:{kind};base64,{base64.b64encode(raw).decode()}"
    return [], images[:24]


def clip(value, size=CLIP):
    text = value if isinstance(value, str) else json.dumps(value, indent=1)
    return text if len(text) <= size else text[:size] + f"\n... ({len(text) - size:,} more characters)"


def seconds(ts):
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        return 0


class Feed:
    """Follows transcripts as they grow and turns new lines into events."""

    def __init__(self, hours=None):
        self.hours = hours  # None: only the end of each transcript
        self.lock = threading.Lock()
        self.offsets, self.sessions, self.calls = {}, {}, {}
        self.events = deque(maxlen=4000)
        self.images = {}
        self.usage = {}
        self.stats = {}  # every tool call that was read, by id, kept after it leaves the feed
        self.number = 0
        self.asked = 0  # when a page last asked for news

    def add(self, sid, ts, kind, **more):
        self.number += 1
        event = {"n": self.number, "sid": sid, "ts": ts, "kind": kind, **more}
        self.events.append(event)
        return event

    def read(self, path):
        try:
            parts = Path(path).relative_to(ROOT).parts
            with open(path, "rb") as f:
                end = f.seek(0, 2)
                pos = self.offsets.get(path)
                if pos is None or pos > end:
                    pos = self.start(f, end)
                f.seek(pos)
                for line in f:
                    if not line.endswith(b"\n"):
                        break  # still being written
                    pos += len(line)
                    try:
                        self.line(json.loads(line), parts[1].removesuffix(".jsonl"), len(parts) > 2)
                    except (ValueError, TypeError, AttributeError, KeyError):
                        pass
                self.offsets[path] = pos
        except (OSError, ValueError, IndexError):
            pass

    def start(self, f, end):
        back = FIRST_READ
        while True:
            pos = max(0, end - back)
            f.seek(pos)
            if pos:
                pos += len(f.readline())
            if not pos or not self.hours:
                return pos
            for _ in range(20):
                found = re.search(rb'"timestamp":"([^"]+)"', f.readline())
                if found:
                    break
            if found and seconds(found[1].decode()) < time.time() - self.hours * 3600:
                return pos
            back *= 2

    def line(self, d, sid, sub):
        s = self.sessions.setdefault(sid, {"title": sid[:8], "folder": "", "model": "", "last": 0,
                                           "state": "idle", "pending": {}, "tools": 0})
        if d.get("type") in ("ai-title", "custom-title"):
            s["title"] = d.get("aiTitle") or d.get("customTitle") or s["title"]
        m = d.get("message")
        ts = d.get("timestamp")
        if not isinstance(m, dict) or not ts:
            return
        at = seconds(ts)
        s["last"] = max(s["last"], at)
        if d.get("cwd") and not sub:
            s["folder"] = d["cwd"].replace("\\", "/").rstrip("/").split("/")[-1]
        content = m.get("content")
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        who = d.get("type")
        if who == "assistant":
            u = m.get("usage")
            if u and m.get("model") != "<synthetic>":
                s["model"] = m.get("model", "").removeprefix("claude-")
                self.usage[f'{m.get("id")}|{d.get("requestId")}'] = (at, m.get("model", ""), u, sid)
        for b in content or []:
            if not isinstance(b, dict):
                continue
            kind = b.get("type")
            if kind == "text" and (b.get("text") or "").strip():
                text = b["text"].strip()
                if who == "assistant":
                    self.add(sid, ts, "say", sub=sub, body=clip(text))
                    if not sub:
                        s["state"] = "done" if m.get("stop_reason") == "end_turn" else "thinking"
                elif text.startswith("[Request interrupted"):
                    s["state"], s["pending"] = "stopped", {}
                    self.add(sid, ts, "stop", sub=sub, body="Interrupted")
                elif not (text.startswith(("<", "[Image")) or d.get("isMeta") or d.get("isSidechain") or d.get("isCompactSummary")):
                    s["state"] = "thinking"
                    self.add(sid, ts, "you", sub=sub, body=clip(text))
            elif kind == "thinking":
                if not sub:
                    s["state"] = "thinking"
                if (b.get("thinking") or "").strip():
                    self.add(sid, ts, "think", sub=sub, body=clip(b["thinking"].strip()))
            elif kind == "tool_use":
                self.tool(s, sid, sub, ts, at, b)
            elif kind == "tool_result":
                self.result(s, sid, sub, ts, at, b)
            elif kind == "image":
                self.image(sid, sub, ts, b, "attached by you", "")

    def tool(self, s, sid, sub, ts, at, b):
        a = b.get("input") or {}
        name = str(b.get("name"))
        short = name.removeprefix("mcp__").replace("__", " / ")
        what = next((str(a[k]) for k in ("description", "file_path", "notebook_path", "path", "url", "query",
                                          "pattern", "command", "prompt", "skill", "action", "text") if a.get(k)), "")
        event = self.add(sid, ts, "tool", id=b.get("id"), sub=sub, tool=short, what=what[:300], at=at, done=None)
        if name in ("Bash", "PowerShell"):
            event["command"] = clip(a.get("command") or "")
        elif name == "Edit":
            event["old"], event["new"] = clip(a.get("old_string") or "", 2000), clip(a.get("new_string") or "", 2000)
        elif name == "Write":
            event["new"] = clip(a.get("content") or "")
        elif a:
            event["input"] = clip(a, 2000)
        added = removed = 0
        if name == "Write":
            added = len(str(a.get("content") or "").splitlines())
        elif name == "Edit":
            added, removed = (len(str(a.get(k) or "").splitlines()) for k in ("new_string", "old_string"))
        self.stats[b.get("id")] = {"sid": sid, "tool": short.split(" / ")[-1], "at": at, "took": None, "failed": False,
                                   "file": a.get("file_path") if name in ("Read", "Edit", "Write") else None,
                                   "edit": name != "Read", "added": added, "removed": removed}
        self.calls[b.get("id")] = event
        s["pending"][b.get("id")] = [short, what[:120], at]
        s["tools"] += 1
        if not sub or s["state"] != "done":
            s["state"] = "running"

    def result(self, s, sid, sub, ts, at, b):
        event = self.calls.pop(b.get("tool_use_id"), None)
        s["pending"].pop(b.get("tool_use_id"), None)
        if not s["pending"] and (s["state"] == "running" or not sub):
            s["state"] = "thinking"
        stat = self.stats.get(b.get("tool_use_id"))
        if stat:
            stat.update(took=max(0, at - stat["at"]), failed=bool(b.get("is_error")))
        content = b.get("content")
        blocks = content if isinstance(content, list) else [{"type": "text", "text": content or ""}]
        text = "\n".join(x.get("text", "") for x in blocks if isinstance(x, dict) and x.get("type") == "text")
        if event:
            self.number += 1  # a changed event is sent to the page again
            event.update(n=self.number, done=at, failed=bool(b.get("is_error")), output=clip(text, 2500))
            if event in self.events:
                self.events.remove(event)
            self.events.append(event)
        for x in blocks:
            if isinstance(x, dict) and x.get("type") == "image":
                self.image(sid, sub, ts, x, event["tool"] if event else "tool", event["what"] if event else "")

    def image(self, sid, sub, ts, block, tool, what):
        src = block.get("source") or {}
        if src.get("type") != "base64" or src.get("media_type") not in photos.KINDS:
            return
        raw = base64.b64decode(src["data"])
        key = hashlib.sha1(raw).hexdigest()[:20]
        self.images.pop(key, None)
        self.images[key] = (raw, src["media_type"])
        while len(self.images) > 80:
            self.images.pop(next(iter(self.images)))
        self.add(sid, ts, "image", sub=sub, tool=tool, what=what[:200], img=key)

    def state(self, after):
        from usage import price  # imported here because usage.py imports this file
        with self.lock:
            now = self.asked = time.time()
            self.usage = {k: v for k, v in self.usage.items() if now - v[0] < 6 * 3600}
            cost, out, total = 0, 0, 0
            for at, model, u, _ in self.usage.values():
                i = 29 - int((now - at) // 60)
                if not 0 <= i < 30:
                    continue
                inp, o = u.get("input_tokens") or 0, u.get("output_tokens") or 0
                cw, cr = u.get("cache_creation_input_tokens") or 0, u.get("cache_read_input_tokens") or 0
                hour = (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
                out += o
                total += inp + o + cw + cr
                cost += sum(price(model, inp, o, cw, hour, cr) or [])
            sessions = []
            for sid, s in self.sessions.items():
                idle = now - s["last"]
                if idle > 6 * 3600:
                    continue
                state = s["state"]
                if state in ("thinking", "running") and idle > (3600 if state == "running" else 300):
                    state = "idle"
                pending = list(s["pending"].values())[-1] if s["pending"] and state == "running" else None
                sessions.append({"id": sid, "title": s["title"], "folder": s["folder"], "model": s["model"],
                                 "state": state, "last": s["last"], "pending": pending, "tools": s["tools"]})
            # a steady order, so the list does not jump around under the mouse
            sessions.sort(key=lambda x: (x["state"] not in ("running", "thinking"), x["title"].lower()))
            # a recently changed file can hold weeks of history: only show the last 6 hours
            # totals for each session over the last 6 hours, as far back as was read
            per = {}
            for at, model, u, sid in sorted(self.usage.values(), key=lambda v: v[0]):
                x = per.setdefault(sid, {"replies": 0, "input": 0, "output": 0, "write": 0, "read": 0, "cost": 0, "context": 0, "start": at})
                inp, o = u.get("input_tokens") or 0, u.get("output_tokens") or 0
                cw, cr = u.get("cache_creation_input_tokens") or 0, u.get("cache_read_input_tokens") or 0
                hour = (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
                x["replies"] += 1
                x["input"] += inp
                x["output"] += o
                x["write"] += cw
                x["read"] += cr
                x["cost"] += sum(price(model, inp, o, cw, hour, cr) or [])
                x["context"] = inp + cw + cr
            self.stats = {k: v for k, v in self.stats.items() if now - v["at"] < 6 * 3600}
            names, files = {}, {}
            for c in self.stats.values():
                t = names.setdefault((c["sid"], c["tool"]), [0, 0, 0, 0])  # calls, failed, seconds, finished
                t[0] += 1
                t[1] += c["failed"]
                if c["took"] is not None:
                    t[2] += c["took"]
                    t[3] += 1
                if c["file"]:
                    f = files.setdefault((c["sid"], c["file"]), [0, 0, 0, 0, 0])  # reads, edits, added, removed, last
                    f[1 if c["edit"] else 0] += 1
                    if c["edit"] and not c["failed"]:
                        f[2] += c["added"]
                        f[3] += c["removed"]
                    f[4] = max(f[4], c["at"])
            fresh = [e for e in self.events if e["n"] > after and now - seconds(e["ts"]) < 6 * 3600]
            if not after:
                fresh = sorted(fresh, key=lambda e: e["ts"])[-600:]
            return {"now": now, "number": self.number, "events": fresh, "sessions": sessions[:12],
                    "cost": cost, "out": out, "total": total, "per": per,
                    "names": [[*k, *v] for k, v in names.items()], "files": [[*k, *v] for k, v in files.items()]}

    def follow(self):
        paths, looked = [], 0
        while True:
            now = time.time()
            watching = now - self.asked < 10
            if now - looked > (5 if watching else 30):  # looking for new transcripts is the slow part
                paths = [p for t, p in recent(24) if now - t < 6 * 3600]
                looked = now
            with self.lock:
                # oldest first, so the newest events end up on top
                for p in reversed(paths):
                    try:
                        if os.path.getsize(p) != self.offsets.get(p):
                            self.read(p)
                    except OSError:
                        pass
            time.sleep(0.2 if watching else 1)


building = []


def rebuild():
    """Make the dashboard again in the background, if it is missing or more than 10 minutes old."""
    page = OUT / "usage.html"
    fresh = page.exists() and time.time() - page.stat().st_mtime < 600
    if not fresh and not (building and building[-1].poll() is None):
        building.append(subprocess.Popen([sys.executable, str(CODE / "usage.py"), "--no-open"],
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))


def note(text, again=False):
    refresh = '<meta http-equiv="refresh" content="5">' if again else ""
    return (f'<!doctype html><meta charset="utf-8">{refresh}<meta name="color-scheme" content="light dark">'
            f'<body style="font:15px system-ui;padding:20px"><p>{text}</p><p><a href="/">Back to the live view</a></p>').encode()


copying = threading.Lock()
previews = {}


def serve(feed, port):
    class Handler(BaseHTTPRequestHandler):
        def send(self, body, kind, cache="no-store"):
            self.send_response(200)
            if (len(body) > 2000 and not kind.startswith("image/")
                    and "gzip" in (self.headers.get("Accept-Encoding") or "")):
                body = gzip.compress(body, 4)
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            # refuse other host names, so that no web site can read this through a DNS trick
            if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                return self.send_error(403)
            url = urlparse(self.path)
            if url.path == "/":
                self.send((CODE / "live_page.html").read_bytes(), "text/html; charset=utf-8")
            elif url.path == "/state":
                after = parse_qs(url.query).get("after", ["0"])[0]
                state = feed.state(int(after) if after.isdigit() else 0)
                self.send(json.dumps(state).encode(), "application/json")
            elif url.path == "/live.html":
                self.send_response(302)
                self.send_header("Location", "/")
                self.end_headers()
            elif url.path == "/usage.html":
                rebuild()
                page = OUT / "usage.html"
                self.send(page.read_bytes() if page.exists() else
                          note("Building the dashboard. The first time can take a few minutes.", again=True), "text/html; charset=utf-8")
            elif url.path == "/gallery.html":
                page = OUT / "gallery.html"
                if page.exists() and copying.acquire(blocking=False):
                    try:
                        photos.update([p for _, p in recent(12)])  # add the newest photos
                    finally:
                        copying.release()
                self.send(page.read_bytes() if page.exists() else
                          note("The photo gallery has not been made yet. Run /usage-dashboard:photos in Claude Code "
                               "(or photos.py). It copies every image, so it can take a while and a few GB."), "text/html; charset=utf-8")
            elif re.fullmatch(r"/photos/[0-9a-f]{20}\.[a-z]+", url.path) and (OUT / url.path[1:]).is_file():
                ext = url.path.rsplit(".", 1)[1]
                self.send((OUT / url.path[1:]).read_bytes(), "image/" + {"jpg": "jpeg"}.get(ext, ext), "max-age=3600")
            elif re.fullmatch(r"/thumb/[0-9a-f]{20}\.[a-z]+", url.path) and (OUT / "photos" / url.path[7:]).is_file():
                name = url.path[7:]
                cached = OUT / "thumbs" / (name + ".jpg")
                if cached.is_file():
                    self.send(cached.read_bytes(), "image/jpeg", "max-age=86400")
                else:
                    ext = name.rsplit(".", 1)[1]
                    raw, kind = small((OUT / "photos" / name).read_bytes(), "image/" + {"jpg": "jpeg"}.get(ext, ext))
                    if kind == "image/jpeg":
                        cached.parent.mkdir(exist_ok=True)
                        cached.write_bytes(raw)
                    self.send(raw, kind, "max-age=86400")
            elif url.path.startswith("/img/") and url.path[5:] in feed.images:
                raw, kind = feed.images[url.path[5:]]
                if url.query == "small":
                    if url.path[5:] not in previews:
                        previews[url.path[5:]] = small(raw, kind)
                        while len(previews) > 200:
                            previews.pop(next(iter(previews)))
                    raw, kind = previews[url.path[5:]]
                self.send(raw, kind, "max-age=3600")
            else:
                self.send_error(404)

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    address = f"http://127.0.0.1:{PORT}/"
    # the dashboard's "Live view" link opens this file, which forwards to the server
    (OUT / "live.html").write_text(
        f'<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url={address}">'
        f'<p>Opening the live view. If nothing loads, start it with /usage-dashboard:live first.', "utf-8")
    try:
        feed = Feed(hours=6)
        server = serve(feed, PORT)
    except OSError:
        print(f"Port {PORT} is in use. If the live view is already running, it is at {address}")
        sys.exit(1)
    threading.Thread(target=feed.follow, daemon=True).start()
    print(f"Live view running at {address}  (close this window or press Ctrl+C to stop)", flush=True)
    if "--no-open" not in sys.argv:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
