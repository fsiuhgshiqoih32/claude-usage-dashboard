# Claude usage dashboard

See what you and Claude Code have been doing, from the history already on your computer.

- Tokens (input, output, cache, thinking) and what they would cost at API list prices
- Charts: day by day, calendar (click a day to open it), weekday and hour, models, folders, tool activity
- A model comparison: price and output per reply, thinking share, cache share
- Every session, searchable and sortable, with its tools, files and programs, and CSV export
- A live view that updates as Claude works: commands, code changes, output, messages and screenshots
- A gallery of every image Claude has seen

Pictures are shown as small, quick previews if the Python add-on Pillow is installed (`pip install pillow`). Without it everything still works, with full-size pictures.

## Quick install

**Easiest: paste this into Claude Code.**

```text
Install the Claude Code plugin from https://github.com/fsiuhgshiqoih32/claude-usage-dashboard and open it for me.
1. Run: claude plugin marketplace add fsiuhgshiqoih32/claude-usage-dashboard
2. Run: claude plugin install usage-dashboard@usage-dashboard
3. Check that Python 3.9 or newer is installed. If not, tell me how to get it.
4. Find scripts/usage.py inside the installed plugin (under my .claude/plugins folder) and run it with a 10 minute timeout. It opens the dashboard in my browser.
5. Turn on auto-update: in my user settings file (.claude/settings.json in my home folder), keep everything already there and add this under extraKnownMarketplaces:
   "usage-dashboard": { "source": { "source": "github", "repo": "fsiuhgshiqoih32/claude-usage-dashboard" }, "autoUpdate": true }
Don't read the generated pages, they hold my private history.
```

**Or run this in PowerShell** (needs the `claude` command):

```powershell
claude plugin marketplace add fsiuhgshiqoih32/claude-usage-dashboard; claude plugin install usage-dashboard@usage-dashboard; claude "/usage-dashboard:show"
```

## Auto-update

The prompt above turns it on. If you installed another way: type `/plugin`, open **Marketplaces**, pick
`usage-dashboard` and enable auto-update. New versions then download by themselves shortly after you start
using a session, and load the next time you start one.

Auto-update means new code from this repository runs on your computer without you checking it first.
Leave it off if you would rather review changes.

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
