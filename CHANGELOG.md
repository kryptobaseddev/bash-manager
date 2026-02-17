# Changelog

All notable changes to Bash Manager are documented here.
This project uses [Calendar Versioning](https://calver.org/) — `YYYY.0M.MICRO`.

## [2026.02.0] - 2026-02-16

### Added
- Line-preserving two-pass bashrc parser (block detection + line classification)
- Environment variable CRUD with automatic secret detection and masking
- Alias CRUD with inline editing
- PATH management with duplicate detection and one-click deduplication
- Issue scanner: duplicate PATHs, duplicate variables, plaintext secrets, commented exports
- Automatic backup on every mutation with restore, diff, and delete
- Side-by-side diff viewer powered by diff2html
- In-app confirm modals for all destructive actions (no browser dialogs)
- Toast notifications with 5-second auto-dismiss and manual close
- Server restart with port preservation, countdown overlay, and auto-reconnect polling
- Server shutdown with disconnected state overlay
- Dynamic port binding (range 5100-5200) with port file at `~/.local/state/bash-manager/port`
- Desktop integration via .desktop file and launcher script
- Dark theme (Catppuccin-inspired) with responsive layout
- PWA manifest for app-like feel
- `BASHRC_PATH` environment variable for custom target file
