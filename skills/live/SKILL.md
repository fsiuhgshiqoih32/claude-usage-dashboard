---
name: live
description: Watch live what Claude is reading, running and seeing
disable-model-invocation: true
---

Run this in the background, because it keeps running until it is stopped:

    python "${CLAUDE_PLUGIN_ROOT}/scripts/live.py"

Tell the user how to stop it (stop the background task).

Use `python3` if it exists, otherwise `python` (3.9 or newer is needed). Do not open or read the generated
pages or photos yourself: they hold the user's private history. Just report the summary the script prints.
