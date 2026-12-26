"""Keeps every finished answer on this computer, in results/<id>/answer.json."""

import json
import shutil
from datetime import datetime
from pathlib import Path

FILE = "answer.json"


def save(folder: Path, title: str, reply: dict) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    answer = {"title": title, "time": now, "reply": reply}
    (folder / FILE).write_text(json.dumps(answer, ensure_ascii=False), encoding="utf-8")


def read(folder: Path) -> dict | None:
    try:
        return json.loads((folder / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None  # missing or damaged


def list_answers(results: Path) -> list[dict]:
    """The newest first."""
    answers = []
    for file in results.glob(f"*/{FILE}"):
        if answer := read(file.parent):
            count = len(answer["reply"]["elements"])
            answers.append(
                {
                    "id": file.parent.name,
                    "title": answer["title"],
                    "time": answer["time"],
                    "count": count,
                }
            )
    return sorted(answers, key=lambda answer: answer["time"], reverse=True)


def delete(folder: Path) -> None:
    shutil.rmtree(folder)
