# Bash Manager

Local web GUI for managing `~/.bashrc` — environment variables, aliases, PATH entries, secret detection, and issue scanning.

**Platform**: Linux | **Version**: [CalVer](https://calver.org/) `YYYY.0M.MICRO` | **License**: MIT

## What It Does

- **Variables**: View, add, edit, delete exported environment variables. Secrets are auto-detected and masked.
- **Aliases**: View, add, edit, delete shell aliases.
- **PATH**: View all PATH entries with duplicate detection. One-click deduplication.
- **Issues**: Scans for duplicate PATHs, duplicate variables, plaintext secrets, and commented-out exports.
- **Backups**: Auto-backup on every mutation. Manual backup, restore, and side-by-side diff.
- **Server Controls**: In-app Restart (with port preservation and countdown) and Shutdown buttons.
- **Desktop Integration**: `.desktop` file for application menu, auto-port discovery, background server.

## Requirements

- Python 3.12+
- Flask 3.1+
- Linux desktop with `xdg-open` (for launcher)

## Install

### From source

```bash
git clone https://github.com/kryptobaseddev/bash-manager.git
cd bash-manager
pip install flask
```

### As a Python package

```bash
pip install .
```

### Desktop shortcut

```bash
./install.sh
```

This installs a `.desktop` file so Bash Manager appears in your application menu.

## Usage

```bash
# Start server (finds open port, prints URL)
python3 app.py

# Start via launcher (background, opens browser)
./launcher.sh

# Stop server
./stop.sh

# Use a custom target file
BASHRC_PATH=/path/to/test-bashrc python3 app.py
```

Or if installed as a package:
```bash
bash-manager
```

## Architecture

```
bashrc_parser/     Pure-Python parser — two-pass (block detection + line classification)
routes/            Flask blueprints — one per API domain
templates/         Single-page Alpine.js app (no build step)
static/            CSS + JS (CDN for Alpine.js and diff2html)
```

The parser preserves raw line text for safe round-trip writes. Lines inside shell blocks (`if/fi`, `case/esac`, `for/done`) are detected and marked non-editable.

Every write to `~/.bashrc` automatically creates a timestamped backup in `~/.local/state/bash-manager/backups/`.

## Configuration

| Env Var | Default | Purpose |
|---------|---------|---------|
| `BASHRC_PATH` | `~/.bashrc` | Target file to manage |
| `BASH_MANAGER_PORT` | *(auto)* | Preferred port (set automatically on restart) |

## API

All endpoints return JSON. Full reference in [AGENTS.md](AGENTS.md).

| Endpoint | Methods | Purpose |
|----------|---------|---------|
| `/api/variables` | GET, POST | List/add variables |
| `/api/variables/<line>` | PUT, DELETE | Update/delete variable |
| `/api/variables/<line>/reveal` | GET | Reveal masked secret |
| `/api/aliases` | GET, POST | List/add aliases |
| `/api/aliases/<line>` | PUT, DELETE | Update/delete alias |
| `/api/path` | GET, POST | List/add PATH entries |
| `/api/path/<line>` | DELETE | Remove PATH entry |
| `/api/path/dedup` | POST | Remove duplicate PATH entries |
| `/api/issues` | GET | Scan for issues |
| `/api/issues/fix` | POST | Auto-fix issues |
| `/api/backup` | GET, POST | List/create backups |
| `/api/backup/<name>/restore` | POST | Restore from backup |
| `/api/backup/<name>/diff` | GET | Side-by-side diff against current |
| `/api/backup/<name>` | DELETE | Delete backup |
| `/api/server/status` | GET | Server status |
| `/api/server/restart` | POST | Restart (preserves port) |
| `/api/server/shutdown` | POST | Graceful shutdown |

## Development

```bash
make run       # Start server
make dev       # Start with Flask debug mode
make lint      # Compile-check all Python files
make build     # Build sdist + wheel
make clean     # Remove build artifacts
```

## Versioning

This project uses [Calendar Versioning](https://calver.org/): `YYYY.0M.MICRO`.

Current version is tracked in the `VERSION` file. To release:
```bash
git tag v$(cat VERSION)
git push origin v$(cat VERSION)
```

GitHub Actions will build and create a release automatically on tag push.

## Security

- Server binds to `127.0.0.1` only — never exposed to network
- Secrets are masked by default in all API responses
- Reveal requires explicit per-key API call
- No authentication (localhost-only by design)
- No database — `~/.bashrc` is the sole data store
- Automatic backup before every write operation

## Roadmap

- [ ] Auto-fix for plaintext secrets (move to `~/.env.secrets` with `source` reference)
- [ ] Auto-fix for duplicate variables (keep last definition)
- [ ] Syntax highlighting in diff viewer
- [ ] Export/import bashrc sections
- [ ] Drag-and-drop reordering of PATH entries
- [ ] System tray integration
- [ ] PyPI distribution
- [ ] Flatpak/AppImage packaging
