"""Configure the local game process without putting the value on a command line."""

import os
import sys
from getpass import getpass
from pathlib import Path
from tempfile import NamedTemporaryFile


def print_status():
    path = Path(os.getenv("BAY_AGENT_KEY_FILE", "")) if os.getenv("BAY_AGENT_KEY_FILE") else Path(__file__).resolve().parents[1] / ".local" / "agent" / "deepseek.key"
    if not path.exists():
        print("missing:", path)
        return
    try:
        text = path.read_text(encoding="utf8").strip()
    except OSError as exc:
        print("unreadable:", path, exc)
        return
    print("configured:" if text else "empty:", path, "len=" + str(len(text)))


def main():
    if "--print-status" in sys.argv:
        print_status()
        return
    key = getpass("DeepSeek API key (hidden): ").strip()
    if not key or not key.isascii() or any(c.isspace() for c in key):
        raise SystemExit("Invalid value. Current settings unchanged.")
    directory = Path(__file__).resolve().parents[1] / ".local" / "agent"
    directory.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        mode="w", encoding="ascii", dir=directory, delete=False
    ) as temp:
        temp.write(key)
    path = Path(temp.name)
    try:
        path.replace(directory / "deepseek.key")
    finally:
        path.unlink(missing_ok=True)
    print("Saved. Restart the game process to reload.")


if __name__ == "__main__":
    main()
