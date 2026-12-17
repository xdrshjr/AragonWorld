"""Create private .env files for a new installation. Never overwrite.

随后调用 scripts/fingerprint.py 生成 GLB 指纹副本并更新 assets/manifest.json：
assets 容器只读挂载 ../assets，带指纹文件必须在宿主机生成（见 deploy/README.md）。
"""

import subprocess
import sys
from pathlib import Path
from secrets import token_hex

KEYS = ("DB_PASSWORD", "REDIS_PASSWORD")
DEPLOY = Path(__file__).resolve().parent
# 两个入口各读自己目录下的 .env：仓库根（`docker compose up`）与
# deploy/（`docker compose -f deploy/compose.yml`）。两处必须是同一组口令，
# 否则同一个 PostgreSQL 卷会被后写入的那份口令锁在外面。
TARGETS = (DEPLOY / ".env", DEPLOY.parent / ".env")


def read(target: Path) -> dict[str, str]:
    """Return the key/value pairs already present in one .env file."""
    if not target.exists():
        return {}
    lines = target.read_text(encoding="utf8").splitlines()
    pairs = (line.partition("=") for line in lines)
    return {
        key.strip(): value.strip()
        for key, _, value in pairs
        if key.strip() and not key.startswith("#")
    }


def create(target: Path, values: dict[str, str]) -> None:
    """Write a new .env; "x" mode keeps an existing file untouched."""
    with target.open("x", encoding="utf8") as handle:
        for key in KEYS:
            print(f"{key}={values[key]}", file=handle)


def fingerprint() -> None:
    """生成 GLB 指纹副本并更新 manifest；失败即中止初始化并提示原因。"""
    script = DEPLOY.parent / "scripts" / "fingerprint.py"
    result = subprocess.run([sys.executable, str(script)], cwd=str(script.parent.parent))
    if result.returncode != 0:
        raise SystemExit(
            "GLB 指纹生成失败，请检查 assets/ 下的 GLB 源文件是否齐全后重试。"
        )


known: dict[str, str] = {}
for target in TARGETS:
    known = known or read(target)
missing = [target for target in TARGETS if not target.exists()]
if missing:
    values = {key: known.get(key) or token_hex(24) for key in KEYS}
    for target in missing:
        create(target, values)
    print("Wrote " + ", ".join(str(t) for t in missing))
print("Compose settings ready.")
fingerprint()
