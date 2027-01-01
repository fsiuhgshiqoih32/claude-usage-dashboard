---
name: show
description: Build and open the Claude usage dashboard
disable-model-invocation: true
---

Run this with a 10 minute timeout (the first run on a large history is slow):

    python "${CLAUDE_PLUGIN_ROOT}/scripts/usage.py"

Then tell the user the page is `claude-usage/usage.html` in their home folder.

Use `python3` if it exists, otherwise `python` (3.9 or newer is needed). Do not open or read the generated
pages or photos yourself: they hold the user's private history. Just report the summary the script prints.
