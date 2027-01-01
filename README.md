# Claude usage dashboard

See what you and Claude Code have been doing, from the history already on your computer.

- Tokens (input, output, cache, thinking) and what they would cost at API list prices
- Charts: day by day, calendar (click a day to open it), weekday and hour, models, folders, tool activity
- A model comparison: price and output per reply, thinking share, cache share
- Every session, searchable and sortable, with its tools, files and programs, and CSV export
- A live view of what Claude is reading, running and seeing
- A gallery of every image Claude has seen

## Quick install

**Easiest: paste this into Claude Code.**

```text
Install the Claude Code plugin from https://github.com/fsiuhgshiqoih32/claude-usage-dashboard and open it for me.
1. Run: claude plugin marketplace add fsiuhgshiqoih32/claude-usage-dashboard
2. Run: claude plugin install usage-dashboard@usage-dashboard
3. Check that Python 3.9 or newer is installed. If not, tell me how to get it.
4. Find scripts/usage.py inside the installed plugin (under my .claude/plugins folder) and run it with a 10 minute timeout. It opens the dashboard in my browser.
Don't read the generated pages, they hold my private history.
```

**Or run this in PowerShell** (needs the `claude` command):

```powershell
claude plugin marketplace add fsiuhgshiqoih32/claude-usage-dashboard; claude plugin install usage-dashboard@usage-dashboard; claude "/usage-dashboard:show"
```

## Install

You need [Claude Code](https://claude.com/claude-code) and Python 3.9 or newer. In Claude Code, type:

```
/plugin marketplace add fsiuhgshiqoih32/claude-usage-dashboard
/plugin install usage-dashboard@usage-dashboard
```

Start a new session, then:

| Command | What it does |
|---|---|
| `/usage-dashboard:show` | build and open the dashboard |
| `/usage-dashboard:photos` | collect every image into a gallery (can take several GB) |
| `/usage-dashboard:live` | watch what Claude is doing right now |

Without the plugin: download this repo and run `python scripts/usage.py`.

## Privacy

Everything runs on your computer. Nothing is uploaded. Pages are written to `~/claude-usage`
(change it with `CLAUDE_USAGE_DIR`). **Those pages and photos contain your real prompts, file names,
commands and screenshots, so don't share them without looking.**

## Good to know

- Only Claude Code history still on your computer is counted, not claude.ai chats.
- "API price" is an estimate at list prices (December 2026), not what a plan costs you.
  Update `PRICES` in `scripts/usage.py` when prices or models change.
- Plan limits are not stored in the history, so they are not shown.
- Tested on Windows. It should work on macOS and Linux, but that is untested.
