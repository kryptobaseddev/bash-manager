# CLAUDE.md — Bash Manager

> Instructions for LLM agents working on this codebase. Read `AGENTS.md` for full architecture reference.

## Project Overview

Bash Manager is a local-only web GUI for managing `~/.bashrc`. Python Flask backend with Alpine.js frontend. No build step, no database, single pip dependency (Flask).

## Commands

```bash
python3 app.py                                          # Start server (auto-finds port 5100-5200)
BASHRC_PATH=/tmp/test-bashrc python3 app.py             # Start with custom target file
./launcher.sh                                           # Background start + open browser
./stop.sh                                               # Stop running server
./install.sh                                            # Install desktop shortcut
pip install flask                                       # Install sole dependency
```

## Architecture

| Layer | Location | Purpose |
|-------|----------|---------|
| Parser | `bashrc_parser/` | Two-pass parser: block detection then line classification. Pure Python, no deps. |
| API | `routes/` | 6 Flask blueprints: variables, aliases, path, issues, backup, server |
| Frontend | `templates/index.html` + `static/` | Alpine.js SPA, dark theme, no build step |
| Desktop | `launcher.sh`, `install.sh` | Dynamic port, PID management, .desktop file |

### Key Files

| File | What It Does |
|------|-------------|
| `app.py` | Entrypoint. Dynamic port binding, signal handling, blueprint registration. |
| `bashrc_parser/models.py` | `BashrcEntry`, `BashrcBlock`, `BashrcDocument` dataclasses |
| `bashrc_parser/parser.py` | `BashrcParser.parse()` — returns `BashrcDocument` from file or text |
| `bashrc_parser/writer.py` | `BashrcWriter` — atomic writes, auto-backup, CRUD helpers |
| `bashrc_parser/analyzer.py` | `BashrcAnalyzer` — issue detection (duplicates, secrets, commented exports) |
| `bashrc_parser/secrets.py` | `SecretDetector` — key pattern + value pattern matching, masking |
| `routes/variables.py` | `/api/variables` — CRUD with secret masking and per-key reveal |
| `routes/path.py` | `/api/path` — PATH management with duplicate detection and dedup |
| `routes/issues.py` | `/api/issues` — scan + auto-fix endpoint |
| `routes/backup.py` | `/api/backup` — backup lifecycle with unified diff |
| `routes/server.py` | `/api/server` — status, restart (re-exec), shutdown (SIGTERM) |
| `static/js/app.js` | Alpine.js component — all client state, API calls, UI logic |
| `static/css/style.css` | Dark theme CSS (Catppuccin-inspired) |

## Critical Rules

1. **Every write to ~/.bashrc MUST create a backup first** — enforced in `BashrcWriter.write()`
2. **Lines inside blocks are NEVER editable** — `if/fi`, `case/esac`, `for/done` detected by parser
3. **Secrets masked by default** — reveal only via explicit `/api/variables/<line>/reveal`
4. **Server binds to 127.0.0.1 ONLY** — never `0.0.0.0`
5. **No build step** — Alpine.js via CDN, plain CSS, no node_modules
6. **Re-parse on every request** — no cached state, always consistent with disk
7. **bashrc_parser/ has zero pip deps** — Python stdlib only

## Entry Types

The parser classifies each line into one of: `export`, `alias`, `path_append`, `path_prepend`, `comment`, `blank`, `source`, `unset`, `eval`, `block_line`, `other`.

## Issue Categories

| Category | Severity | Auto-fixable |
|----------|----------|:------------:|
| `duplicate_path` | warning | Yes — keeps first, removes rest |
| `duplicate_variable` | warning | No |
| `plaintext_secret` | error | No |
| `commented_export` | info | No |

## State Locations

| Path | Purpose |
|------|---------|
| `~/.bashrc` | Target file (default, override with `BASHRC_PATH`) |
| `~/.local/state/bash-manager/port` | Current server port |
| `~/.local/state/bash-manager/pid` | Server PID (used by launcher/stop) |
| `~/.local/state/bash-manager/backups/` | Timestamped bashrc backups |
| `~/.local/state/bash-manager/server.log` | Server stdout/stderr (when launched via launcher.sh) |
| `~/.local/share/applications/bash-manager.desktop` | Desktop shortcut (after install) |
