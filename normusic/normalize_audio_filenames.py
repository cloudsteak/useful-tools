from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from mutagen import FileType, MutagenError
from mutagen.aiff import AIFF
from mutagen.apev2 import APENoHeaderError, APEv2
from mutagen.id3 import TIT2, TPE1
from mutagen.mp3 import MP3
from mutagen.wave import WAVE


ACCENT_MAP = str.maketrans(
    {
        "á": "a",
        "ä": "a",
        "é": "e",
        "ë": "e",
        "í": "i",
        "ï": "i",
        "ó": "o",
        "ö": "o",
        "ø": "o",
        "ő": "o",
        "ú": "u",
        "ü": "u",
        "ű": "u",
        "ÿ": "y",
        "Á": "A",
        "Ä": "A",
        "É": "E",
        "Ë": "E",
        "Í": "I",
        "Ï": "I",
        "Ó": "O",
        "Ö": "O",
        "Ø": "O",
        "Ő": "O",
        "Ú": "U",
        "Ü": "U",
        "Ű": "U",
        "Ÿ": "Y",
    }
)

WORD_RE = re.compile(r"[A-Za-z0-9]+")
SUPPORTED_EXTENSIONS = {".wav", ".mp3", ".aiff", ".aif"}
AIFF_EXTENSIONS = {".aiff", ".aif"}
TAG_FRAMES = (("TPE1", "Artist"), ("TIT2", "Title"))
TAG3_WAV_FIELDS = (("IART", "Artist"), ("INAM", "Title"))
TAG3_APE_FIELDS = (("Artist", "Artist"), ("Title", "Title"))
ID3_FRAME_BY_LABEL = {"Artist": TPE1, "Title": TIT2}
DEFAULT_LOG_NAME = "normusic-hibanaplo.txt"
WAV_INFO_FIELDS = (
    ("IART", "INFO Artist"),
    ("INAM", "INFO Title"),
    ("IPRD", "INFO Album"),
    ("ICMT", "INFO Comment"),
    ("IGNR", "INFO Genre"),
    ("ICRD", "INFO Date"),
)


@dataclass
class Issue:
    path: Path
    kind: str
    message: str
    details: dict[str, str] = field(default_factory=dict)


def normalize_stem(stem: str) -> str:
    text = stem.translate(ACCENT_MAP)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace(" - ", "-")

    def title_word(match: re.Match[str]) -> str:
        word = match.group(0)
        return word[0].upper() + word[1:].lower()

    return WORD_RE.sub(title_word, text)


def strip_hungarian_accents(text: str) -> str:
    return text.translate(ACCENT_MAP)


def find_audio_files(root: Path) -> list[Path]:
    return [
        path
        for path in root.rglob("*")
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
    ]


def open_audio_file(path: Path) -> FileType:
    suffix = path.suffix.lower()
    if suffix in AIFF_EXTENSIONS:
        return AIFF(path)
    if suffix == ".wav":
        return WAVE(path)
    if suffix == ".mp3":
        return MP3(path)
    raise MutagenError(f"Nem tamogatott fajltipus: {path.suffix}")


def frame_text_values(frame: object) -> list[str]:
    text = getattr(frame, "text", [])
    return [str(value) for value in text]


def decode_info_text(raw: bytes) -> str:
    text = raw.split(b"\x00", 1)[0]
    for encoding in ("utf-8", "cp1250", "latin1"):
        try:
            return text.decode(encoding)
        except UnicodeDecodeError:
            continue
    return text.decode("latin1", "replace")


def read_wav_info(path: Path) -> dict[str, str]:
    info: dict[str, str] = {}
    try:
        with path.open("rb") as handle:
            header = handle.read(12)
            if len(header) < 12 or header[:4] != b"RIFF" or header[8:12] != b"WAVE":
                return info

            while True:
                chunk_header = handle.read(8)
                if len(chunk_header) < 8:
                    break
                chunk_id = chunk_header[:4]
                chunk_size = int.from_bytes(chunk_header[4:8], "little")
                if chunk_id == b"LIST":
                    payload = handle.read(chunk_size)
                    if payload[:4] == b"INFO":
                        offset = 4
                        while offset + 8 <= len(payload):
                            item_id = payload[offset : offset + 4].decode("latin1", "replace")
                            item_size = int.from_bytes(payload[offset + 4 : offset + 8], "little")
                            raw = payload[offset + 8 : offset + 8 + item_size]
                            info[item_id] = decode_info_text(raw)
                            offset += 8 + item_size + (item_size % 2)
                    if chunk_size % 2:
                        handle.read(1)
                    continue

                skip = chunk_size + (chunk_size % 2)
                handle.seek(skip, 1)
    except OSError:
        return info
    return info


def encode_info_item(item_id: str, value: str) -> bytes:
    raw = value.encode("utf-8") + b"\x00"
    padding = b"\x00" if len(raw) % 2 else b""
    return item_id.encode("ascii") + len(raw).to_bytes(4, "little") + raw + padding


def write_wav_info_fields(path: Path, updates: dict[str, str]) -> None:
    data = path.read_bytes()
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise MutagenError("Nem ervenyes WAV fajl")

    chunks: list[tuple[bytes, bytes]] = []
    offset = 12
    found_info = False
    while offset + 8 <= len(data):
        chunk_id = data[offset : offset + 4]
        chunk_size = int.from_bytes(data[offset + 4 : offset + 8], "little")
        payload = data[offset + 8 : offset + 8 + chunk_size]
        offset += 8 + chunk_size + (chunk_size % 2)

        if chunk_id == b"LIST" and payload[:4] == b"INFO":
            items: dict[str, str] = {}
            order: list[str] = []
            item_offset = 4
            while item_offset + 8 <= len(payload):
                item_id = payload[item_offset : item_offset + 4].decode("latin1", "replace")
                item_size = int.from_bytes(payload[item_offset + 4 : item_offset + 8], "little")
                raw = payload[item_offset + 8 : item_offset + 8 + item_size]
                items[item_id] = decode_info_text(raw)
                order.append(item_id)
                item_offset += 8 + item_size + (item_size % 2)
            for key, value in updates.items():
                if key not in items:
                    order.append(key)
                items[key] = value
            new_payload = b"INFO" + b"".join(encode_info_item(key, items[key]) for key in order)
            chunks.append((b"LIST", new_payload))
            found_info = True
        else:
            chunks.append((chunk_id, payload))

    if not found_info and updates:
        new_payload = b"INFO" + b"".join(encode_info_item(key, value) for key, value in updates.items())
        chunks.append((b"LIST", new_payload))

    body = bytearray(b"WAVE")
    for chunk_id, payload in chunks:
        body += chunk_id + len(payload).to_bytes(4, "little") + payload
        if len(payload) % 2:
            body += b"\x00"

    output = b"RIFF" + len(body).to_bytes(4, "little") + body
    temp = path.with_name(f".normusic_tmp_{path.name}")
    temp.write_bytes(output)
    temp.replace(path)


def ape_text_value(ape: APEv2, key: str) -> str | None:
    for candidate in (key, key.upper(), key.lower()):
        if candidate in ape:
            value = ape[candidate]
            if isinstance(value, list):
                return str(value[0]) if value else None
            return str(value)
    return None


def ape_existing_key(ape: APEv2, key: str) -> str | None:
    for candidate in (key, key.upper(), key.lower()):
        if candidate in ape:
            return candidate
    return None


def read_tag3_fields(path: Path) -> dict[str, str]:
    suffix = path.suffix.lower()
    fields: dict[str, str] = {}
    if suffix == ".wav":
        info = read_wav_info(path)
        for key, label in TAG3_WAV_FIELDS:
            if info.get(key):
                fields[label] = info[key]
        return fields

    if suffix == ".mp3":
        try:
            ape = APEv2(path)
        except (OSError, APENoHeaderError, MutagenError):
            return fields
        for key, label in TAG3_APE_FIELDS:
            value = ape_text_value(ape, key)
            if value:
                fields[label] = value
    return fields


def read_id3v1_tag(path: Path) -> bytes | None:
    try:
        with path.open("rb") as handle:
            handle.seek(-128, 2)
            tail = handle.read(128)
    except OSError:
        return None
    if tail[:3] == b"TAG":
        return tail
    return None


def save_ape_preserving_id3v1(path: Path, ape: APEv2) -> None:
    id3v1 = read_id3v1_tag(path)
    ape.save()
    if id3v1 is not None and read_id3v1_tag(path) is None:
        with path.open("ab") as handle:
            handle.write(id3v1)


def id3_field_value(tags: object, frame_id: str) -> str | None:
    if tags is None:
        return None
    frame = tags.get(frame_id)
    if frame is None:
        return None
    values = frame_text_values(frame)
    return values[0] if values else None


def set_id3_field(tags: object, label: str, value: str) -> None:
    frame_id = "TPE1" if label == "Artist" else "TIT2"
    frame = tags.get(frame_id)
    if frame is None:
        tags.add(ID3_FRAME_BY_LABEL[label](encoding=1, text=[value]))
        return
    frame.text = [value]


def missing_id3_issue(path: Path) -> Issue:
    details: dict[str, str] = {}
    message = "Nincs ID3 tag"
    if path.suffix.lower() == ".wav":
        info = read_wav_info(path)
        if info:
            message = "Nincs ID3 tag, a WAV LIST/INFO metaadatot tartalmaz"
            for key, label in WAV_INFO_FIELDS:
                if key in info and info[key]:
                    details[label] = info[key]
        else:
            message = "Nincs ID3 tag es nincs LIST/INFO metaadat"
    return Issue(path=path, kind="missing-id3", message=message, details=details)


def id3_version_label(tags: object) -> str:
    version = getattr(tags, "version", None)
    if not version:
        return "ismeretlen"
    if version[0] == 1:
        return "1"
    return f"2.{version[1]}"


def save_id3_preserving_version(audio: FileType) -> None:
    tags = audio.tags
    if tags is None:
        return

    version = getattr(tags, "version", (2, 4, 0))
    if tuple(version[:2]) == (2, 4):
        audio.save(v2_version=4)
        return

    tags.update_to_v23()
    audio.save(v2_version=3)


def plan_tag_updates(path: Path) -> tuple[list[tuple[str, str, str]], list[Issue], str]:
    planned: list[tuple[str, str, str]] = []
    errors: list[Issue] = []
    version_label = ""

    try:
        audio = open_audio_file(path)
    except (OSError, MutagenError) as exc:
        errors.append(
            Issue(
                path=path,
                kind="unreadable",
                message=f"Nem olvashato audio fajl ({exc})",
            )
        )
        return planned, errors, version_label

    tag3 = read_tag3_fields(path)
    if audio.tags is None:
        if not tag3:
            errors.append(missing_id3_issue(path))
            return planned, errors, version_label
        version_label = "nincs -> 2.3"
        for _frame_id, label in TAG_FRAMES:
            original = tag3.get(label)
            if not original:
                continue
            updated = strip_hungarian_accents(original)
            planned.append((f"Tag 2 {label}", f"(Tag 3) {original}", updated))
        for label, original in tag3.items():
            updated = strip_hungarian_accents(original)
            if updated != original:
                planned.append((f"Tag 3 {label}", original, updated))
        return planned, errors, version_label

    version_label = id3_version_label(audio.tags)
    for frame_id, label in TAG_FRAMES:
        original = id3_field_value(audio.tags, frame_id)
        source = original
        from_tag3 = False
        if not source:
            source = tag3.get(label)
            from_tag3 = bool(source)
        if not source:
            continue
        updated = strip_hungarian_accents(source)
        if from_tag3:
            planned.append((f"Tag 2 {label}", f"(Tag 3) {source}", updated))
        elif updated != original:
            planned.append((f"Tag 2 {label}", original, updated))

    for label, original in tag3.items():
        updated = strip_hungarian_accents(original)
        if updated != original:
            planned.append((f"Tag 3 {label}", original, updated))

    return planned, errors, version_label


def apply_tag_updates(path: Path) -> None:
    audio = open_audio_file(path)
    tag3 = read_tag3_fields(path)
    id3_changed = False

    if audio.tags is None:
        if not tag3:
            return
        audio.add_tags()
        for _frame_id, label in TAG_FRAMES:
            source = tag3.get(label)
            if source:
                set_id3_field(audio.tags, label, strip_hungarian_accents(source))
                id3_changed = True
        if id3_changed:
            audio.save(v2_version=3)
    else:
        for frame_id, label in TAG_FRAMES:
            original = id3_field_value(audio.tags, frame_id)
            source = original or tag3.get(label)
            if not source:
                continue
            updated = strip_hungarian_accents(source)
            if original != updated:
                set_id3_field(audio.tags, label, updated)
                id3_changed = True
        if id3_changed:
            save_id3_preserving_version(audio)

    tag3_updates = {
        label: strip_hungarian_accents(value)
        for label, value in tag3.items()
        if strip_hungarian_accents(value) != value
    }
    if not tag3_updates:
        return

    suffix = path.suffix.lower()
    if suffix == ".wav":
        write_wav_info_fields(
            path,
            {
                "IART" if label == "Artist" else "INAM": value
                for label, value in tag3_updates.items()
            },
        )
        return

    if suffix == ".mp3":
        ape = APEv2(path)
        for label, value in tag3_updates.items():
            key = ape_existing_key(ape, label) or label
            ape[key] = value
        save_ape_preserving_id3v1(path, ape)


def plan_renames(files: list[Path]) -> tuple[list[tuple[Path, Path]], list[Issue]]:
    planned: list[tuple[Path, Path]] = []
    errors: list[Issue] = []
    targets: dict[Path, Path] = {}
    source_inodes: set[tuple[int, int]] = set()
    for file in files:
        try:
            stat = file.stat()
            source_inodes.add((stat.st_dev, stat.st_ino))
        except OSError:
            continue

    for src in files:
        new_name = normalize_stem(src.stem) + src.suffix
        dst = src.with_name(new_name)

        if dst == src:
            continue

        existing_source = targets.get(dst)
        if existing_source is not None and existing_source != src:
            errors.append(
                Issue(
                    path=src,
                    kind="name-conflict",
                    message=(
                        f"Nevutkozes: '{existing_source.name}' es '{src.name}' "
                        f"ugyanarra a celra menne: '{dst.name}'"
                    ),
                    details={"Masik fajl": str(existing_source), "Cel": str(dst)},
                )
            )
            continue

        if dst.exists():
            try:
                stat = dst.stat()
                dst_inode = (stat.st_dev, stat.st_ino)
            except OSError:
                dst_inode = None

            if dst_inode not in source_inodes:
                errors.append(
                    Issue(
                        path=src,
                        kind="target-exists",
                        message=f"Cel fajl mar letezik: '{dst}'",
                        details={"Cel": str(dst)},
                    )
                )
                continue

        targets[dst] = src
        planned.append((src, dst))

    return planned, errors


def execute_renames(planned: list[tuple[Path, Path]]) -> None:
    temp_moves: list[tuple[Path, Path]] = []

    for index, (src, _) in enumerate(planned):
        temp = src.with_name(f".normusic_tmp_{index}_{src.name}")
        while temp.exists():
            index += 1
            temp = src.with_name(f".normusic_tmp_{index}_{src.name}")
        src.rename(temp)
        temp_moves.append((temp, src))

    for (temp, original_src), (_, dst) in zip(temp_moves, planned, strict=True):
        if original_src == dst:
            temp.rename(original_src)
            continue
        temp.rename(dst)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="WAV, MP3 es AIFF fajlnevek, valamint ID3 tagek normalizalasa."
    )
    parser.add_argument("directory", type=Path, help="Gyokermappa")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Csak listaz, modositasokat nem hajt vegre.",
    )
    parser.add_argument(
        "--tags",
        action="store_true",
        help="Tag 2 es Tag 3 Artist/Title mezoibol eltavolitja a magyar ekezeteket. Ha nincs Tag 2, a Tag 3 erteket masolja at.",
    )
    parser.add_argument(
        "--log",
        type=Path,
        help=f"Hibanaplo fajl. Alapertelmezett: ./{DEFAULT_LOG_NAME}",
    )
    return parser.parse_args()


def format_issue_line(issue: Issue) -> str:
    return f"{issue.message}: '{issue.path}'"


def write_error_log(
    log_path: Path,
    root: Path,
    mode: str,
    issues: list[Issue],
) -> Path | None:
    if not issues:
        return None

    lines = [
        "NorMusic hibanaplo",
        f"Datum: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"Mappa: {root}",
        f"Mod: {mode}",
        f"Warning: {len(issues)}",
        "",
    ]
    total = len(issues)
    for index, issue in enumerate(issues, start=1):
        lines.append(f"[{index}/{total}] {issue.message}")
        lines.append(f"Fajl: {issue.path}")
        for label, value in issue.details.items():
            lines.append(f"{label}: {value}")
        lines.append("")

    try:
        log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"[WARN] Nem irhato hibanaplo: '{log_path}' ({exc})", file=sys.stderr)
        return None
    return log_path.resolve()


def report_issues(issues: list[Issue], log_path: Path, root: Path, mode: str) -> None:
    for issue in issues:
        print(f"[WARN] {format_issue_line(issue)}", file=sys.stderr)
    written = write_error_log(log_path, root, mode, issues)
    if written is not None:
        print(f"Hibanaplo: {written}")


def normalize_tags(root: Path, dry_run: bool, log_path: Path) -> int:
    files = find_audio_files(root)
    planned_files: list[tuple[Path, str, list[tuple[str, str, str]]]] = []
    errors: list[Issue] = []
    wav_count = sum(1 for f in files if f.suffix.lower() == ".wav")
    mp3_count = sum(1 for f in files if f.suffix.lower() == ".mp3")
    aiff_count = sum(1 for f in files if f.suffix.lower() in AIFF_EXTENSIONS)

    for path in files:
        planned, file_errors, version_label = plan_tag_updates(path)
        errors.extend(file_errors)
        if planned:
            planned_files.append((path, version_label, planned))

    planned_count = len(planned_files)
    unchanged_count = len(files) - planned_count
    mode = "DRY-RUN TAG" if dry_run else "TAG"

    def print_stats() -> None:
        print(f"Osszes audio fajl: {len(files)}")
        print(f"WAV fajl: {wav_count}")
        print(f"MP3 fajl: {mp3_count}")
        print(f"AIFF fajl: {aiff_count}")
        print(f"Tag modositando fajl: {planned_count}")
        print(f"Tag valtozatlan fajl: {unchanged_count}")
        print(f"Warning: {len(errors)}")

    if not planned_files:
        print("Nincs modositando tag.")
        print_stats()
        report_issues(errors, log_path, root, mode)
        return 0 if not errors else 2

    print(f"{mode}: {planned_count} fajl")

    for path, version_label, changes in planned_files:
        print(path)
        print(f"  ID3: {version_label}")
        for label, original, updated in changes:
            print(f"  {label}: '{original}' -> '{updated}'")

    if not dry_run:
        for path, _version_label, _changes in planned_files:
            try:
                apply_tag_updates(path)
            except (OSError, MutagenError) as exc:
                errors.append(
                    Issue(
                        path=path,
                        kind="unwritable",
                        message=f"Nem irhato audio fajl ({exc})",
                    )
                )

    print_stats()
    report_issues(errors, log_path, root, mode)
    return 0 if not errors else 2


def main() -> int:
    args = parse_args()
    root: Path = args.directory

    if not root.exists() or not root.is_dir():
        print(f"Hiba: a megadott utvonal nem letezo mappa: {root}", file=sys.stderr)
        return 1

    log_path = args.log if args.log is not None else Path.cwd() / DEFAULT_LOG_NAME

    if args.tags:
        return normalize_tags(root, args.dry_run, log_path)

    files = find_audio_files(root)
    planned, errors = plan_renames(files)
    total_files = len(files)
    wav_count = sum(1 for f in files if f.suffix.lower() == ".wav")
    mp3_count = sum(1 for f in files if f.suffix.lower() == ".mp3")
    aiff_count = sum(1 for f in files if f.suffix.lower() in AIFF_EXTENSIONS)
    planned_count = len(planned)
    unchanged_count = total_files - planned_count
    warning_count = len(errors)
    mode = "DRY-RUN" if args.dry_run else "ATNEVEZES"

    def print_stats() -> None:
        print(f"Osszes audio fajl: {total_files}")
        print(f"WAV fajl: {wav_count}")
        print(f"MP3 fajl: {mp3_count}")
        print(f"AIFF fajl: {aiff_count}")
        print(f"Atnevezendo fajl: {planned_count}")
        print(f"Valtozatlan fajl: {unchanged_count}")
        print(f"Warning: {warning_count}")

    if not planned:
        print("Nincs atnevezendo fajl.")
        print_stats()
        report_issues(errors, log_path, root, mode)
        return 0 if not errors else 2

    print(f"{mode}: {planned_count} fajl")

    for src, dst in planned:
        print(f"{src} -> {dst}")

    if not args.dry_run:
        execute_renames(planned)

    print_stats()
    report_issues(errors, log_path, root, mode)

    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
