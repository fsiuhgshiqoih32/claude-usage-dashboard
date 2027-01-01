---
name: live
description: Watch live what Claude is reading, running and seeing
disable-model-invocation: true
---

Run this in the background, because it keeps running until it is stopped:

    python "${CLAUDE_PLUGIN_ROOT}/scripts/live.py"

It serves a page at http://127.0.0.1:8765 that only this computer can reach, and opens it. Tell the user the address
and that stopping the background task stops it.

Use `python3` if it exists, otherwise `python` (3.9 or newer is needed). Do not open or read the page yourself:
it holds the user's private history. Just report what the script prints.
