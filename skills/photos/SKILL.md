---
name: photos
description: Collect every image Claude has seen into a gallery
disable-model-invocation: true
---

Tell the user first that this copies every image in their history into `claude-usage/photos` in their home folder,
which can take several GB. Then run, in the background:

    python "${CLAUDE_PLUGIN_ROOT}/scripts/photos.py"

Use `python3` if it exists, otherwise `python` (3.9 or newer is needed). Do not open or read the generated
pages or photos yourself: they hold the user's private history. Just report the summary the script prints.
