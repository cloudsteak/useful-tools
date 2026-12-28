# NorMusic – Normalize Audio Filenames

**NorMusic** is a command-line tool that normalizes WAV, MP3, and AIFF filenames in a directory tree. It strips accented characters, applies title-case formatting, and replaces ` - ` separators consistently so that filenames are clean and portable across systems. With `--tags`, it also strips Hungarian accents from the Artist and Title fields of Tag 2 and Tag 3.

## Features

- Recursively scans a directory for `.wav`, `.mp3`, `.aiff`, and `.aif` files
- Replaces accented/special characters (e.g. `á→a`, `ö→o`, `ű→u`, including uppercase variants)
- Applies title-case to each word in the filename
- Preserves ` - ` separators by converting them to `-`
- Detects and reports naming conflicts before renaming
- `--tags` updates only the Artist and Title fields in `.wav`, `.mp3`, `.aif`, and `.aiff` files
- Tag 2 is ID3v2 (`TPE1` / `TIT2`); Tag 3 is WAV `LIST/INFO` (`IART` / `INAM`) or MP3 APE (`Artist` / `Title`)
- `--tags` reads and writes ID3v2.2, ID3v2.3, and ID3v2.4 tags, and keeps the original ID3v2.3 or ID3v2.4 version when saving
- If Tag 2 is missing, `--tags` copies the Tag 3 Artist and Title values into Tag 2
- `--tags` removes Hungarian accents from those two fields and leaves BPM, Key, Artwork, and every other tag unchanged
- `--dry-run` mode to preview changes without modifying any files
- Writes a per-file error log (`normusic-hibanaplo.txt`) for warnings, so each problematic file can be reviewed separately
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

# Preview Artist/Title tag updates on WAV, MP3, and AIF/AIFF files
uv run normusic --tags --dry-run /path/to/music

# Strip Hungarian accents from Artist and Title
uv run normusic --tags /path/to/music

# Write the error log to a chosen path
uv run normusic --tags --log /tmp/normusic-hibanaplo.txt /path/to/music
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

If warnings occur, NorMusic writes `normusic-hibanaplo.txt` in the current directory. Each entry contains the file path, the warning, and for WAV files without ID3 tags the available `LIST/INFO` Artist and Title values.

Exit codes:
| Code | Meaning |
|------|---------|
| `0`  | Success, no warnings |
| `2`  | Completed with warnings (e.g. naming conflicts, unreadable audio files, missing ID3 tags) |
| `1`  | Fatal error (directory not found) |
