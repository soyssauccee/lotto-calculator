"""Loading and writing data/draws.json and data/next.json."""
import json
import os
from pathlib import Path

SCHEMA_VERSION = 1


def load_draws(path):
    path = Path(path)
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))["draws"]


def load_json(path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def dumps_draws(draws):
    """One draw per line: compact for a phone, and each new draw is a one-line diff."""
    ordered = sorted(draws, key=lambda d: (d["game"], d["draw_number"]))
    lines = ",\n".join(json.dumps(d, ensure_ascii=False, separators=(",", ":")) for d in ordered)
    return f'{{"schema_version":{SCHEMA_VERSION},"draws":[\n{lines}\n]}}\n'


def dumps_next(doc):
    return json.dumps(doc, ensure_ascii=False, indent=2) + "\n"


def write_if_changed(path, content):
    """Atomically replace path with content. False if it already held exactly that."""
    path = Path(path)
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(content, encoding="utf-8", newline="\n")
    os.replace(temp, path)
    return True
