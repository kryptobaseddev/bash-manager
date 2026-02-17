# AGENTS.md — Bash Manager

> Canonical agent instructions for LLM-driven development on this project.
> Read this file FIRST before making any changes. Do NOT skip sections.

## Project Identity

| Field | Value |
|-------|-------|
| Name | bash-manager |
| Purpose | Local web GUI for managing `~/.bashrc` |
| Stack | Python 3.12+ / Flask 3.1+ / Alpine.js 3.x (CDN) |
| Runtime | Single-user localhost-only server with dynamic port |
| Target file | `~/.bashrc` (configurable via `BASHRC_PATH` env var) |
| State dir | `~/.local/state/bash-manager/` |
| Backup dir | `~/.local/state/bash-manager/backups/` |

## Architecture

```
bash-manager/
├── app.py                    # Flask entrypoint — dynamic port, signal handling
├── bashrc_parser/            # Pure-Python parser (zero external deps)
│   ├── models.py             # BashrcEntry, BashrcBlock, BashrcDocument dataclasses
│   ├── parser.py             # Two-pass parser: (1) block detection (2) line classification
│   ├── secrets.py            # SecretDetector — key pattern + value pattern matching
│   ├── writer.py             # BashrcWriter — atomic writes, auto-backup, CRUD helpers
│   └── analyzer.py           # BashrcAnalyzer — issue detection, auto-fix for duplicates
├── routes/                   # Flask blueprints — one file per API domain
│   ├── variables.py          # /api/variables — CRUD + secret masking + per-key reveal
│   ├── aliases.py            # /api/aliases — CRUD
│   ├── path.py               # /api/path — list, add, delete, deduplicate
│   ├── issues.py             # /api/issues — scan + auto-fix
│   ├── backup.py             # /api/backup — list, create, restore, diff, delete
│   └── server.py             # /api/server — status, restart, shutdown
├── templates/
│   └── index.html            # SPA — Alpine.js, tabbed UI, dark theme
├── static/
│   ├── css/style.css          # Catppuccin-inspired dark theme
│   ├── js/app.js              # Alpine.js app logic — all client state and API calls
│   └── icons/                 # PWA icons
├── launcher.sh               # Desktop launcher — finds port, starts server, opens browser
├── stop.sh                   # Stops running server via PID file
├── install.sh                # Installs .desktop file for app menu
├── bash-manager.desktop      # XDG desktop entry (template — install.sh patches Exec path)
└── requirements.txt          # flask>=3.1
```

## Critical Invariants

These rules MUST be preserved across all changes. Violating any of these breaks the application.

| ID | Invariant | Enforced By |
|----|-----------|-------------|
| INV-001 | Every write to `~/.bashrc` MUST create a backup first | `BashrcWriter.write()` |
| INV-002 | Lines inside blocks (`if/fi`, `case/esac`, `for/done`) are NEVER editable | `parser.py` sets `editable=False` for `block_id is not None` |
| INV-003 | Secrets are masked by default in API responses; reveal requires explicit `/reveal` call | `routes/variables.py` |
| INV-004 | The server binds to `127.0.0.1` ONLY — never `0.0.0.0` | `app.py:95` |
| INV-005 | Port is dynamic (range 5100-5200); written to `~/.local/state/bash-manager/port` | `app.py:23-36` |
| INV-006 | Atomic file writes via tmp+rename pattern | `BashrcWriter.write()` |
| INV-007 | Closing the browser does NOT stop the server | By design — no browser-close hook |
| INV-008 | The parser preserves raw line text for safe round-trip write-back | `BashrcEntry.raw` field |

## Parser Internals

### Two-Pass Architecture

**Pass 1 — Block Detection** (`parser.py:_detect_blocks`):
- Scans all lines for block delimiters: `if/fi`, `case/esac`, `for/done`, `while/done`
- Uses a stack to handle nesting (e.g., `if` inside `for`)
- Produces `BashrcBlock` objects with `start_line` and `end_line`

**Pass 2 — Line Classification** (`parser.py:_classify_lines`):
- Iterates every line and assigns an `EntryType`:
  - `EXPORT` — `export KEY=VALUE` (not PATH)
  - `ALIAS` — `alias name='command'`
  - `PATH_PREPEND` — `export PATH="/dir:$PATH"`
  - `PATH_APPEND` — `export PATH="$PATH:/dir"`
  - `COMMENT` — lines starting with `#`
  - `BLANK` — empty/whitespace lines
  - `SOURCE` — `. file` or `source file`
  - `EVAL` — `eval ...`
  - `UNSET` — `unset VAR`
  - `BLOCK_LINE` — any line inside a detected block (non-editable)
  - `OTHER` — unclassified
- Lines inside blocks get `entry_type=BLOCK_LINE` and `editable=False`

### Data Model

```python
BashrcEntry(
    line_number: int,      # 0-indexed position in file
    raw: str,              # Original line text (preserved for write-back)
    entry_type: EntryType, # Classification enum
    key: str | None,       # Variable name / alias name / "PATH"
    value: str | None,     # Variable value / alias command / path directory
    block_id: int | None,  # Non-null if inside a block
    editable: bool,        # False for blocks, comments, blanks
)

BashrcBlock(
    block_id: int,
    block_type: BlockType,  # IF, CASE, FOR, WHILE, FUNCTION
    start_line: int,
    end_line: int,
    lines: list[BashrcEntry],
)

BashrcDocument(
    entries: list[BashrcEntry],  # All lines in order
    blocks: list[BashrcBlock],   # Detected blocks
    source_path: str,            # Absolute path to source file
)
# Properties: .variables, .aliases, .path_entries, .all_path_entries
# Methods: .find_by_key(key), .to_text()
```

### Secret Detection

Two detection strategies in `secrets.py`:

1. **Key-based** — variable name contains: `TOKEN`, `SECRET`, `API_KEY`, `PASSWORD`, `CREDENTIAL`, `AUTH_KEY`, `PRIVATE_KEY`
2. **Value-based** — value matches known patterns: `ghp_*` (GitHub), `npm_*`, `sk-*`, `tvly-*`, `ctx7sk-*`, UUID format

Masking: first 4 characters visible, remainder replaced with `*`.

### Issue Detection

`analyzer.py` detects four issue categories:

| Category | Severity | Fix Action | Auto-fixable |
|----------|----------|------------|:------------:|
| `duplicate_path` | warning | `remove_duplicates` | Yes |
| `duplicate_variable` | warning | `keep_last` | No |
| `plaintext_secret` | error | `suggest_env_file` | No |
| `commented_export` | info | `uncomment_or_remove` | No |

`auto_fix_duplicate_paths()` keeps the first occurrence, removes subsequent duplicates, renumbers all entries.

## API Reference

All endpoints return JSON. All mutations create a backup before writing.

### Variables — `routes/variables.py`

| Method | Endpoint | Body | Returns |
|--------|----------|------|---------|
| `GET` | `/api/variables` | — | `[{line_number, key, value, is_secret, editable}]` |
| `GET` | `/api/variables?reveal=true` | — | Same but secrets unmasked |
| `POST` | `/api/variables` | `{key, value}` | `{ok, key}` / 409 if exists |
| `PUT` | `/api/variables/<line_number>` | `{value}` | `{ok}` / 400 if non-editable |
| `DELETE` | `/api/variables/<line_number>` | — | `{ok, removed_key}` |
| `GET` | `/api/variables/<line_number>/reveal` | — | `{line_number, key, value}` (unmasked) |

### Aliases — `routes/aliases.py`

| Method | Endpoint | Body | Returns |
|--------|----------|------|---------|
| `GET` | `/api/aliases` | — | `[{line_number, key, value, editable}]` |
| `POST` | `/api/aliases` | `{name, command}` | `{ok, name}` / 409 if exists |
| `PUT` | `/api/aliases/<line_number>` | `{command}` | `{ok}` |
| `DELETE` | `/api/aliases/<line_number>` | — | `{ok, removed_alias}` |

### PATH — `routes/path.py`

| Method | Endpoint | Body | Returns |
|--------|----------|------|---------|
| `GET` | `/api/path` | — | `[{line_number, value, type, editable, is_duplicate, in_block}]` |
| `POST` | `/api/path` | `{path, prepend: bool}` | `{ok, path}` |
| `DELETE` | `/api/path/<line_number>` | — | `{ok, removed_path}` |
| `POST` | `/api/path/dedup` | — | `{ok, removed: int}` |

### Issues — `routes/issues.py`

| Method | Endpoint | Body | Returns |
|--------|----------|------|---------|
| `GET` | `/api/issues` | — | `{total, by_severity: {error, warning, info}, issues: [...]}` |
| `POST` | `/api/issues/fix` | `{type: "duplicate_paths"}` | `{ok, fix_type, changes}` |

### Backup — `routes/backup.py`

| Method | Endpoint | Body | Returns |
|--------|----------|------|---------|
| `GET` | `/api/backup` | — | `[{name, path, size, created}]` |
| `POST` | `/api/backup` | — | `{ok, backup}` |
| `POST` | `/api/backup/<name>/restore` | — | `{ok, restored}` (auto-backs-up current first) |
| `GET` | `/api/backup/<name>/diff` | — | `{backup, diff, has_changes}` |
| `DELETE` | `/api/backup/<name>` | — | `{ok, deleted}` |

### Server — `routes/server.py`

| Method | Endpoint | Returns |
|--------|----------|---------|
| `GET` | `/api/server/status` | `{status, port, pid}` |
| `POST` | `/api/server/restart` | `{ok, message}` — re-execs process |
| `POST` | `/api/server/shutdown` | `{ok, message}` — sends SIGTERM to self |

## Frontend Architecture

### Stack
- **Alpine.js 3.x** via CDN (no build step, no node_modules)
- **Single HTML template** — `templates/index.html`
- **Single JS file** — `static/js/app.js` (Alpine component)
- **Single CSS file** — `static/css/style.css` (no preprocessor)

### UI Structure
- **Header**: app title (`~/.bashrc`) + Restart/Shutdown buttons
- **Tab bar**: Variables | Aliases | PATH | Issues | Backups
- **Search bar**: visible on Variables, Aliases, PATH tabs
- **Content area**: tab-specific table or card layout
- **Toast notifications**: top-right, auto-dismiss after 3s
- **Disconnected overlay**: full-screen overlay when server stops (health check every 5s)
- **Diff modal**: backup diff viewer

### State Shape (Alpine.js)
```javascript
{
  tab: 'variables',           // Active tab
  search: '',                 // Filter input
  disconnected: false,        // Server health status
  variables: [],              // From /api/variables
  aliases: [],                // From /api/aliases
  pathEntries: [],            // From /api/path
  issues: [],                 // From /api/issues
  backups: [],                // From /api/backup
  stats: {variables, aliases, path, issues},  // Badge counts
  editingLine: null,          // Line number being edited
  editValue: '',              // Current edit input value
  showDiff: false,            // Diff modal visibility
  diffData: {backup, diff},   // Diff content
  toasts: [],                 // Active toast notifications
}
```

## Development Commands

```bash
# Start server (auto-finds port, prints URL)
python3 app.py

# Start via launcher (background, opens browser)
./launcher.sh

# Stop server
./stop.sh

# Install desktop shortcut
./install.sh

# Override target bashrc (for testing)
BASHRC_PATH=/path/to/test-bashrc python3 app.py

# Test parser directly
python3 -c "
from bashrc_parser import BashrcParser, BashrcAnalyzer
doc = BashrcParser().parse()
issues = BashrcAnalyzer().analyze(doc)
for i in issues: print(f'[{i.severity}] {i.message}')
"
```

## Modification Guides

### Adding a New Entry Type

1. Add enum value to `EntryType` in `models.py`
2. Add regex pattern to `parser.py` (module-level `RE_*` constant)
3. Add classification branch in `parser.py:_extract_type_key_value()`
4. If it needs a dedicated API, create a new blueprint in `routes/`
5. Register the blueprint in `app.py:create_app()`
6. Add a tab in `templates/index.html` and corresponding methods in `static/js/app.js`

### Adding a New Issue Detector

1. Add a `_find_*` method to `BashrcAnalyzer` in `analyzer.py`
2. Call it from `analyze()` method
3. If auto-fixable, add an `auto_fix_*` method
4. Wire the fix action in `routes/issues.py:fix_issues()`
5. Handle the `fix_action` string in `app.js:fixIssue()`

### Adding a New API Endpoint

1. Identify which blueprint it belongs to (or create a new one)
2. Add the route function in the appropriate `routes/*.py`
3. Every mutating endpoint MUST:
   - Parse the document fresh: `doc = _get_doc()`
   - Use `BashrcWriter` for writes (auto-backup enforced)
   - Return JSON with `{ok: true}` on success
   - Return `{error: "message"}` with appropriate HTTP status on failure
4. Add client-side caller in `static/js/app.js`

### Adding a New Secret Pattern

1. For key-based detection: add regex to `SECRET_KEY_PATTERNS` in `secrets.py`
2. For value-based detection: add regex to `SECRET_VALUE_PATTERNS` in `secrets.py`
3. No other changes needed — detection propagates automatically

## File Relationships

```
app.py
 ├── imports → routes/*.py (all 6 blueprints)
 └── config  → BASHRC_PATH (env var or ~/.bashrc default)

routes/*.py
 ├── imports → bashrc_parser.BashrcParser (reads bashrc on every request)
 ├── imports → bashrc_parser.BashrcWriter (writes with auto-backup)
 ├── imports → bashrc_parser.BashrcAnalyzer (issues, path dedup)
 └── imports → bashrc_parser.SecretDetector (masking)

bashrc_parser/parser.py
 └── produces → BashrcDocument (contains BashrcEntry[], BashrcBlock[])

bashrc_parser/writer.py
 ├── consumes → BashrcDocument
 ├── writes   → ~/.bashrc (via atomic tmp+rename)
 └── writes   → ~/.local/state/bash-manager/backups/bashrc_*.bak

bashrc_parser/analyzer.py
 ├── consumes → BashrcDocument
 ├── uses     → SecretDetector
 └── produces → Issue[]

templates/index.html
 └── loads    → static/js/app.js (Alpine.js), static/css/style.css

static/js/app.js
 └── calls    → /api/* endpoints via fetch()
```

## Constraints for Agents

- **Python stdlib only** for `bashrc_parser/` — no pip dependencies in the parser
- **Flask is the only pip dependency** for the entire project
- **No build step** — no webpack, vite, npm, or node_modules
- **No database** — the bashrc file IS the data store, re-parsed on every request
- **Localhost only** — this is a local tool, never expose to network
- **Every mutation backs up** — there is no "skip backup" path
- **Line numbers are 0-indexed** — consistent across parser, API, and frontend
- **Re-parse on every request** — no in-memory caching of document state (ensures consistency with manual edits)
