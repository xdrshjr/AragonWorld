"""Create a private .env for a new installation. Never overwrite an existing file."""
from pathlib import Path
from secrets import token_hex
target = Path(__file__).with_name(".env")
if not target.exists():
    with target.open("x",encoding="utf8") as f:
        for key in ("DB_PASSWORD","REDIS_PASSWORD"):
            print(key+"="+token_hex(24),file=f)
print("Compose settings ready.")
