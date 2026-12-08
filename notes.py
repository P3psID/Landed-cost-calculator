"""Private notes, kept in a file that git ignores: each copy of the project has its own."""

import json
import os
from datetime import datetime
from pathlib import Path

NOTES_FILE = Path(__file__).parent / "private" / "notes.json"


def load_notes(path: Path = NOTES_FILE) -> tuple[str, str | None]:
    """The saved text and when it was saved. Raises ValueError if the file is damaged."""
    if not path.exists():
        return "", None
    try:
        notes = json.loads(path.read_text(encoding="utf-8"))
        return str(notes["text"]), notes.get("saved_at")
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError(f"{path} is not a notes file") from error


def save_notes(text: str, path: Path = NOTES_FILE) -> str:
    """Save the text and return when it was saved."""
    saved_at = datetime.now().isoformat(timespec="seconds")
    path.parent.mkdir(exist_ok=True)
    # Write a copy first, so a crash never leaves a half-written file.
    draft = path.with_suffix(".tmp")
    draft.write_text(json.dumps({"text": text, "saved_at": saved_at}, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(draft, path)
    return saved_at
