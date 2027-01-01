"""Reads Claude Code's local transcripts and builds usage.html. Nothing leaves this computer."""
import json, os, re, sys, glob, webbrowser
from datetime import datetime
from pathlib import Path

from paths import CODE, OUT, ROOT

import live

CACHE = OUT / "cache4.json"

# US$ per million tokens at API list price: input, output, cache read (list of 2026-12)
PRICES = {
    "fable-5-2": (8, 40, .2), "fable-5-1": (10, 50, 1), "fable-5": (10, 50, 1),
    "opus-5-6": (4, 20, .2), "opus-5-5": (4, 20, .2), "opus-5": (5, 25, .5),
    "opus-4-8": (5, 25, .5), "opus-4-7": (5, 25, .5), "opus-4-6": (5, 25, .5),
    "sonnet-5-6": (2, 10, .1), "sonnet-5-5": (2, 10, .1), "sonnet-5": (2, 10, .2),
    "sonnet-4-6": (3, 15, .3), "haiku-5-5": (.1, .5, .01), "haiku-4-5": (1, 5, .1),
}


def price(model, inp, out, cw, cw1h, cr):
    name = model.removeprefix("claude-")
    p = PRICES.get(name) or next((v for k, v in PRICES.items() if name.startswith(k + "-2")), None)
    if not p:
        return None
    if name.startswith("haiku-5-5") and inp + cw + cr > 100_000:
        p = (.5, 2.5, .05)
    # cache writes cost 1.25x input (5 minute) or 2x input (1 hour)
    # [fresh input, cache write, cache read, output]
    return [inp * p[0] / 1e6, ((cw - cw1h) * 1.25 + cw1h * 2) * p[0] / 1e6, cr * p[2] / 1e6, out * p[1] / 1e6]


def lines(text):
    return len(text.splitlines()) if isinstance(text, str) else 0


def program(command):
    """The program a terminal command starts with, such as "python" or "git commit"."""
    for part in re.split(r"&&|\|\||[;\n|]", command or ""):
        words = [w for w in part.split() if not re.match(r"^[$\w:]+=", w)]
        if not words or words[0] in ("cd", "Set-Location", "export", "#", "&", "set"):
            continue
        name = re.split(r"[/\\]", words[0].strip("\"'("))[-1].removesuffix(".exe")
        if not re.fullmatch(r"[A-Za-z][\w.+-]{0,30}", name):
            return None
        if name in ("git", "gh", "npm", "cargo", "dotnet") and len(words) > 1 and words[1].isalpha():
            name += " " + words[1]
        return name


def parse(path):
    """One transcript -> {messages: {id: row}, tools: {id: name}, title}."""
    msgs, tools, prompts, errors, marks, title, custom, cwd = {}, {}, {}, {}, {}, None, None, None
    with open(path, "rb") as f:
        for line in f:
            if (b'"usage"' not in line and b'-title"' not in line and b'"type":"user"' not in line):
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("type") == "ai-title":
                title = d.get("aiTitle") or title
            elif d.get("type") == "custom-title":
                custom = d.get("customTitle") or custom
            m = d.get("message")
            if d.get("type") == "user" and isinstance(m, dict) and d.get("timestamp"):
                c = m.get("content")
                blocks = c if isinstance(c, list) else [{"type": "text", "text": c}]
                for b in blocks:
                    if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error"):
                        errors[b.get("tool_use_id")] = d["timestamp"]
                if d.get("isCompactSummary"):
                    marks[d.get("uuid")] = [d["timestamp"], "compact"]
                elif any(isinstance(b, dict) and str(b.get("text") or "").startswith("[Request interrupted") for b in blocks):
                    marks[d.get("uuid")] = [d["timestamp"], "stop"]
                # what the person typed, not tool results or text the app inserted
                if not (d.get("isMeta") or d.get("isSidechain") or d.get("toolUseResult") or d.get("isCompactSummary")):
                    text = " ".join(b.get("text") or "" for b in blocks
                                    if isinstance(b, dict) and b.get("type") == "text"
                                    and not (b.get("text") or "").lstrip().startswith(("<", "[Request interrupted"))).strip()
                    if text:
                        prompts[d.get("uuid")] = [d["timestamp"], len(text.split())]
            if d.get("type") != "assistant" or not isinstance(m, dict):
                continue
            u = m.get("usage")
            if not u or m.get("model") == "<synthetic>" or not d.get("timestamp"):
                continue
            cwd = cwd or d.get("cwd")
            for block in m.get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    name, a = block.get("name"), block.get("input") or {}
                    added = removed = 0
                    file = a.get("file_path") or a.get("notebook_path")
                    if name == "Write":
                        added = lines(a.get("content"))
                    elif name in ("Edit", "MultiEdit"):
                        for e in a.get("edits") or [a]:
                            added += lines(e.get("new_string"))
                            removed += lines(e.get("old_string"))
                    else:
                        file = None
                    extra = None
                    if name == "Skill":
                        extra = a.get("skill")
                    elif name in ("Bash", "PowerShell"):
                        extra = program(a.get("command"))
                    elif a.get("url"):
                        found = re.match(r"https?://(?:www\.)?([\w.-]+\.[a-z]{2,})", str(a["url"]))
                        extra = found and found.group(1)
                    elif name in ("Grep", "Glob", "WebSearch", "ToolSearch"):
                        extra = str(a.get("pattern") or a.get("query") or "")[:90] or None
                    if name == "Read":
                        extra = a.get("file_path")
                    tools[block.get("id")] = [d["timestamp"], name, added, removed, file, extra]
            srv = u.get("server_tool_use") or {}
            # one API reply is written as several lines: keep one row per reply
            msgs[f'{m.get("id")}|{d.get("requestId")}'] = [
                d["timestamp"],
                m.get("model"),
                u.get("input_tokens") or 0,
                u.get("output_tokens") or 0,
                u.get("cache_creation_input_tokens") or 0,
                u.get("cache_read_input_tokens") or 0,
                (u.get("output_tokens_details") or {}).get("thinking_tokens") or 0,
                (srv.get("web_search_requests") or 0) + (srv.get("web_fetch_requests") or 0),
                (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0,
                d.get("effort") or "not recorded",
                int(bool(d.get("isSidechain"))),
            ]
    return {"messages": msgs, "tools": tools, "prompts": prompts, "errors": errors, "marks": marks, "title": custom or title, "cwd": cwd}


def load():
    try:
        old = json.loads(CACHE.read_text("utf-8"))
    except (OSError, ValueError):
        old = {}
    new = {}
    files = glob.glob(str(ROOT / "**" / "*.jsonl"), recursive=True)
    for i, p in enumerate(files, 1):
        try:
            st = os.stat(p)
            key = [st.st_size, st.st_mtime]
            hit = old.get(p)
            new[p] = hit if hit and hit["key"] == key else {"key": key, **parse(p)}
        except OSError:
            continue
        if i % 100 == 0 or i == len(files):
            print(f"  read {i} of {len(files)} files", flush=True)
    CACHE.write_text(json.dumps(new), "utf-8")
    return new


def local(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()


def build(data):
    rows, tools, prompts, errors, marks, sessions = {}, {}, {}, {}, {}, {}
    size = 0
    for p, f in data.items():
        parts = Path(p).relative_to(ROOT).parts
        # subagent files live under <project>/<session id>/..., so they count towards that session
        sid = parts[1].removesuffix(".jsonl")
        s = sessions.setdefault(sid, {"title": None, "cwd": None})
        if len(parts) == 2:
            s["title"] = f["title"]
        s["cwd"] = s["cwd"] or f["cwd"]
        size += f["key"][0]
        sub = int(len(parts) > 2)
        for k, r in f["messages"].items():
            rows.setdefault(k, r + [sid, sub])  # forked sessions repeat history: count it once
        for k, v in f["tools"].items():
            tools.setdefault(k, v + [sid])
        for k, v in f["prompts"].items():
            if not sub:
                prompts.setdefault(k, v + [sid])
        errors.update(f["errors"])
        for k, v in f["marks"].items():
            marks.setdefault(k, v + [sid])

    # one group per hour + session + model + effort keeps the page small
    groups, times, unpriced, context = {}, {}, set(), {}

    def group(ts, sid, model="", effort=""):
        when = local(ts)
        key = (when.strftime("%Y-%m-%d"), when.hour, sid, model, effort)
        g = groups.get(key)
        if g is None:
            # t n inp out cw cr think cost sub prompts words tools errors added removed active
            g = groups[key] = [0] * 22
        g[0] = max(g[0], int(when.timestamp()))
        return g

    for ts, model, inp, out, cw, cr, think, web, cw1h, effort, side, sid, sub in rows.values():
        g = group(ts, sid, model, effort)
        cost = price(model, inp, out, cw, cw1h, cr)
        if cost is None:
            unpriced.add(model)
        for i, v in enumerate((1, inp, out, cw, cr, think, sum(cost or [])), 1):
            g[i] += v
        for i, v in enumerate(cost or [], 16):
            g[i] += v
        size_k = (inp + cw + cr) / 1000
        bucket = next((i for i, top in enumerate((25, 50, 100, 150, 200, 300, 500)) if size_k < top), 7)
        c = context.setdefault((local(ts).strftime("%Y-%m-%d"), bucket), [0, 0])
        c[0] += 1
        if side or sub:
            g[8] += inp + out + cw + cr
        else:
            times.setdefault(sid, []).append((local(ts).timestamp(), g))

    # working time: gaps between replies in a session, ignoring pauses over 5 minutes
    for seq in times.values():
        seq.sort(key=lambda x: x[0])
        for (a, _), (b, g) in zip(seq, seq[1:]):
            if b - a <= 300:
                g[15] += b - a

    for ts, words, sid in prompts.values():
        g = group(ts, sid)
        g[9] += 1
        g[10] += words

    for ts, kind, sid in marks.values():
        group(ts, sid)[20 if kind == "compact" else 21] += 1

    names_count, files, skills, programs, sites, types, reads, searches = {}, {}, {}, {}, {}, {}, {}, {}
    for tid, (ts, name, added, removed, file, skill, sid) in tools.items():
        g = group(ts, sid)
        bad = int(tid in errors)
        g[11] += 1
        g[12] += bad
        if not bad:
            g[13] += added
            g[14] += removed
        day = local(ts).strftime("%Y-%m-%d")
        shell = name in ("Bash", "PowerShell")
        ext = file and (os.path.splitext(file)[1].lower() or "(none)")
        for table, key, val in ((names_count, name, bad), (files, file, added), (types, ext, added),
                                (skills, name == "Skill" and skill, 0), (programs, shell and skill, bad),
                                (sites, not shell and name not in ("Skill", "Read", "Grep", "Glob", "WebSearch", "ToolSearch") and skill, 0),
                                (reads, name == "Read" and skill, 0),
                                (searches, name in ("Grep", "Glob", "WebSearch") and skill, 0)):
            if key:
                c = table.setdefault((day, key), [0, 0])
                c[0] += 1
                c[1] += val

    # what happened inside each session, for its detail view
    inside = {}
    for name, file, extra, sid in ((v[1], v[4], v[5], v[6]) for v in tools.values()):
        box = inside.setdefault(sid, {k: {} for k in ("Tools", "Files edited", "Files read", "Terminal programs", "Searches", "Websites and skills")})
        if name in ("Bash", "PowerShell"):
            kind = "Terminal programs"
        elif name == "Read":
            kind = "Files read"
        elif name in ("Grep", "Glob", "WebSearch"):
            kind = "Searches"
        else:
            kind = "Websites and skills"
        for k, v in (("Tools", name), ("Files edited", file), (kind, extra if name != "ToolSearch" else None)):
            if v:
                box[k][v] = box[k].get(v, 0) + 1
    inside = {sid: {k: sorted(v.items(), key=lambda x: -x[1])[:15] for k, v in box.items() if v} for sid, box in inside.items()}

    names = {}
    for sid in {k[2] for k in groups}:
        s = sessions[sid]
        folder = (s["cwd"] or "").replace("\\", "/").rstrip("/")
        folder = folder.split("/.claude/worktrees/")[0].split("/")[-1] or "unknown"
        if "scratch-workspaces" in (s["cwd"] or ""):
            folder = "(no folder)"
        names[sid] = [s["title"] or f"{folder} ({sid[:8]})", folder]

    flat = lambda table: [[d, k, v[0], v[1]] for (d, k), v in table.items()]
    return {
        "made": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "rows": [[g[0], k[0], k[3], k[2], k[1], k[4]] + [round(x, 5) for x in g[1:]] for k, g in groups.items()],
        "sessions": names, "inside": inside,
        "tools": flat(names_count), "files": flat(files), "skills": flat(skills),
        "programs": flat(programs), "sites": flat(sites), "types": flat(types), "context": flat(context), "reads": flat(reads), "searches": flat(searches),
        "images": [i[:4] + [i[4]] for i in live.scan(25)[1][:24]],
        "transcripts": len(data), "bytes": size, "unpriced": sorted(unpriced),
    }


if __name__ == "__main__":
    print("Reading your Claude Code history (the first run takes a while)...")
    result = build(load())
    blob = json.dumps(result).replace("<", "\\u003c")
    page = (CODE / "template.html").read_text("utf-8").replace("/*DATA*/null", blob)
    (OUT / "usage.html").write_text(page, "utf-8")
    total = lambda i: sum(r[i] for r in result["rows"])
    print(f"replies {total(6):,}  output {total(8):,}  API price ${total(12):,.0f}  prompts {total(14):,}  "
          f"tool calls {total(16):,}  lines added {total(18):,}  hours {total(20) / 3600:,.0f}  unpriced {result['unpriced']}")
    if "--no-open" not in sys.argv:
        webbrowser.open((OUT / "usage.html").as_uri())
