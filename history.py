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
        answer = json.loads((folder / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None  # missing or damaged
    if not answer["reply"].get("tool"):
        answer["reply"]["tool"] = guess_tool(answer["reply"])
    return answer


def guess_tool(reply: dict) -> str:
    """For answers from before the tool was saved."""
    if reply.get("tests"):
        return "find_flaky"
    if reply.get("files"):
        return "write_api_tests"
    return "locators" if reply["elements"] else "explain_failures"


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
                    "tool": answer["reply"]["tool"],
                    "count": count,
                }
            )
    return sorted(answers, key=lambda answer: answer["time"], reverse=True)


def delete(folder: Path) -> None:
    shutil.rmtree(folder)
