import json
from pathlib import Path
from typing import Set

FILE = Path("subscribers.json")

def load_subscribers() -> Set[int]:
    if not FILE.exists():
        return set()
    try:
        data = json.loads(FILE.read_text(encoding="utf-8"))
        return set(int(x) for x in data.get("chat_ids", []))
    except Exception:
        return set()

def save_subscribers(chat_ids: Set[int]) -> None:
    payload = {"chat_ids": sorted(list(chat_ids))}
    FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

