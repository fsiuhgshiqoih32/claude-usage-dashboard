"""A page that shows what Claude is reading, running and seeing right now. Nothing leaves this computer."""
import base64, glob, hashlib, html, json, os, sys, time, webbrowser
from datetime import datetime
from pathlib import Path

from paths import CODE, OUT, ROOT

import photos

TAIL = 6_000_000  # bytes read from the end of each transcript
KEYS = ("file_path", "notebook_path", "path", "url", "query", "pattern", "command", "description",
        "prompt", "skill", "action", "text")


def recent(count):
    files = []
    for p in glob.glob(str(ROOT / "**" / "*.jsonl"), recursive=True):
        try:
            files.append((os.path.getmtime(p), p))
        except OSError:
            pass
    return sorted(files, reverse=True)[:count]


def tail(path):
    with open(path, "rb") as f:
        size = f.seek(0, 2)
        f.seek(max(0, size - TAIL))
        if size > TAIL:
            f.readline()
        for line in f:
            try:
                yield json.loads(line)
            except ValueError:
                pass


def scan(count):
    """Actions and images from the most recently changed transcripts, newest first."""
    actions, images, calls = [], [], {}
    for _, path in recent(count):
        title = Path(path).stem[:8]
        mine, pictures = [], []
        try:
            for d in tail(path):
                if d.get("type") in ("ai-title", "custom-title"):
                    title = d.get("aiTitle") or d.get("customTitle") or title
                m = d.get("message")
                if not isinstance(m, dict) or not isinstance(m.get("content"), list):
                    continue
                for b in m["content"]:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        a = b.get("input") or {}
                        what = next((str(a[k]) for k in KEYS if a.get(k)), "")
                        name = str(b.get("name")).removeprefix("mcp__").replace("__", " / ")
                        calls[b.get("id")] = (name, what)
                        mine.append([d.get("timestamp", ""), name, what[:300]])
                    # images come back from tools (screenshots, opened pictures) or are attached by you
                    inner = b.get("content") if b.get("type") == "tool_result" else [b]
                    for x in inner if isinstance(inner, list) else []:
                        src = x.get("source") if isinstance(x, dict) and x.get("type") == "image" else None
                        if src and src.get("type") == "base64":
                            name, what = calls.get(b.get("tool_use_id"), ("attached by you", ""))
                            pictures.append([d.get("timestamp", ""), name, what[:120],
                                             f'data:{src.get("media_type")};base64,{src.get("data")}'])
        except OSError:
            continue
        actions += [a + [title] for a in mine[-150:]]
        images += [i + [title] for i in pictures[-40:]]
    actions.sort(reverse=True)
    images.sort(reverse=True)
    return actions, images


def clock(ts):
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().strftime("%d %b %H:%M:%S")
    except ValueError:
        return ""


def save(images):
    """Put the shown images in the "seen" folder, so the page stays small; drop the ones no longer shown."""
    folder = OUT / "seen"
    folder.mkdir(exist_ok=True)
    out, keep = [], set()
    for ts, name, what, src, title in images[:18]:
        head, data = src.split(",", 1)
        kind = head.split("/")[-1].split(";")[0]
        if kind not in ("png", "jpeg", "gif", "webp"):
            continue
        file = f"{hashlib.sha1(data.encode()).hexdigest()[:16]}.{kind}"
        keep.add(file)
        if not (folder / file).exists():
            (folder / file).write_bytes(base64.b64decode(data))
        out.append([ts, name, what, "seen/" + file, title])
    for old in folder.iterdir():
        if old.name not in keep:
            old.unlink(missing_ok=True)
    return out


def page(actions, images):
    e = html.escape
    cards = "".join(
        f'<figure><a href="{src}" onclick="return zoom(this)"><img src="{src}" alt="Image seen by Claude"></a>'
        f'<figcaption><b>{e(name)}</b> · {clock(ts)}<br>{e(title)}<br>{e(what)}</figcaption></figure>'
        for ts, name, what, src, title in images)
    rows = "".join(
        f"<tr><td>{clock(ts)}</td><td>{e(title)}</td><td><b>{e(name)}</b></td><td>{e(what)}</td></tr>"
        for ts, name, what, title in actions[:120])
    latest = {}
    for ts, name, what, title in actions:
        latest.setdefault(title, (ts, name, what))
    now = "".join(
        f'<div class="now"><span>{e(title)}</span><b>{e(name)}</b><p>{e(what)}</p><span>{clock(ts)}</span></div>'
        for title, (ts, name, what) in list(latest.items())[:6])
    return f"""<!doctype html><meta charset="utf-8"><title>Claude live view</title>
<style>
:root{{--bg:#f9f9f7;--card:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--line:#e1e0d9}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0d0d0d;--card:#1a1a19;--ink:#fff;--ink2:#c3c2b7;--line:#2c2c2a}}}}
body{{margin:0;padding:20px;background:var(--bg);color:var(--ink);font:14px system-ui,"Segoe UI",sans-serif}}
h1{{font-size:22px;margin:0}}h2{{font-size:15px}}span,figcaption,.sub{{color:var(--ink2);font-size:12px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:12px}}
.now,figure{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px;margin:0;overflow:hidden;overflow-wrap:anywhere}}
.now b{{display:block;font-size:17px;margin:4px 0}}.now p{{margin:0 0 4px;max-height:3.9em;overflow:hidden}}
img{{width:100%;height:180px;object-fit:contain;background:#000;border-radius:6px}}
table{{border-collapse:collapse;width:100%}}td{{padding:4px 8px;border-bottom:1px solid var(--line);vertical-align:top;overflow-wrap:anywhere}}
td:first-child{{white-space:nowrap}}
#big{{position:fixed;inset:0;background:#000d;display:none;place-items:center}}#big img{{width:96vw;height:96vh;background:none}}
button{{font:inherit;padding:4px 12px}}
</style>
<h1>Claude live view</h1>
<div class="sub">Updated {datetime.now():%H:%M:%S}. Reloads every 5 seconds while its window is running. <button id="hold">Pause</button></div>
<p><a href="gallery.html" style="color:inherit">All photos</a> · <a href="usage.html" style="color:inherit">Usage dashboard</a></p>
<h2>Latest step in each recent session</h2><div class="grid">{now}</div>
<h2>What Claude has seen (click to enlarge)</h2><div class="grid">{cards or "No images in the recent sessions."}</div>
<h2>Activity</h2><table>{rows}</table>
<div id="big" onclick="this.style.display='none';timer()"><img id="bigimg" alt=""></div>
<script>
let t, held = location.hash === "#paused";
const hold = document.getElementById("hold");
function timer() {{ clearTimeout(t); hold.textContent = held ? "Resume" : "Pause"; if (!held) t = setTimeout(() => location.reload(), 5000); }}
function zoom(a) {{ clearTimeout(t); document.getElementById("bigimg").src = a.href; document.getElementById("big").style.display = "grid"; return false; }}
hold.onclick = () => {{ held = !held; location.hash = held ? "paused" : ""; timer(); }};
timer();
</script>"""


if __name__ == "__main__":
    out, opened = OUT / "live.html", False
    print("Live view is running. Close this window to stop it.")
    while True:
        if (OUT / "gallery.html").exists():  # add new photos to the gallery as they appear
            photos.update([p for _, p in recent(6)])
        part = OUT / "live.tmp"
        part.write_text(page(*(lambda a, i: (a, save(i)))(*scan(6))), "utf-8", errors="replace")
        try:
            os.replace(part, out)
        except OSError:
            pass  # the browser was reading the file; try again next round
        if "--once" in sys.argv:
            break
        if not opened:
            webbrowser.open(out.as_uri())
            opened = True
        time.sleep(4)
