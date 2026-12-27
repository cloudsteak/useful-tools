# NorMusic – Normalize Audio Filenames

**NorMusic** is a command-line tool that normalizes WAV, MP3, and AIFF filenames in a directory tree. It strips accented characters, applies title-case formatting, and replaces ` - ` separators consistently so that filenames are clean and portable across systems. With `--tags`, it also strips Hungarian accents from the Artist and Title ID3 fields of AIF/AIFF files.

## Features

- Recursively scans a directory for `.wav`, `.mp3`, `.aiff`, and `.aif` files
- Replaces accented/special characters (e.g. `á→a`, `ö→o`, `ű→u`, including uppercase variants)
- Applies title-case to each word in the filename
- Preserves ` - ` separators by converting them to `-`
- Detects and reports naming conflicts before renaming
- `--tags` updates only the Artist (`TPE1`) and Title (`TIT2`) ID3v2.4 fields in `.aif` and `.aiff` files
- `--tags` removes Hungarian accents from those two fields and leaves BPM, Key, Artwork, and every other tag unchanged
- `--dry-run` mode to preview changes without modifying any files
- Safe two-phase rename to avoid collisions on case-insensitive file systems

## Requirements

- Python 3.13

## Installation (uv)

```bash
uv sync
```

Local run without global install:

```bash
uv run normusic --help
```

Install as a global uv tool:

```bash
uv tool install --from . normusic
```

## Usage

```bash
# Preview renames (no files are changed)
uv run normusic --dry-run /path/to/music

# Apply renames
uv run normusic /path/to/music

# Preview Artist/Title tag updates on AIF/AIFF files
uv run normusic --tags --dry-run /path/to/music

# Strip Hungarian accents from Artist and Title
uv run normusic --tags /path/to/music
```

## Output

```
ATNEVEZES: 3 fajl
/music/éneklés.mp3 -> /music/Enekles.mp3
...
Osszes audio fajl: 12
WAV fajl: 4
MP3 fajl: 6
AIFF fajl: 2
Atnevezendo fajl: 3
Valtozatlan fajl: 9
Warning: 0
```

Exit codes:
| Code | Meaning |
|------|---------|
| `0`  | Success, no warnings |
| `2`  | Completed with warnings (e.g. naming conflicts, unreadable AIF files, missing ID3 tags) |
| `1`  | Fatal error (directory not found) |
