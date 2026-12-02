import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = Path(os.environ.get("YUNLAN_RUNTIME_DIR", str(ROOT / ".runtime")))
RUNTIME.mkdir(parents=True, exist_ok=True)
# An empty path disables the local private configuration, notably in tool subprocesses.
config_path = os.environ.get("YUNLAN_CONFIG_FILE", str(RUNTIME / "runtime.json"))
CONFIG = json.loads(Path(config_path).read_text(encoding="utf-8-sig")) if config_path and Path(config_path).is_file() else {}
BACKEND = os.environ.get("COURSE_DIAGNOSTIC_URL", os.environ.get("FULFILLMENT_URL", "http://127.0.0.1:11504"))


def secret(key: str) -> str:
    if key in os.environ:
        return os.environ[key]
    if os.environ.get(key + "_FILE"):
        return Path(os.environ[key + "_FILE"]).read_text(encoding="utf-8").strip()
    return str(CONFIG.get(key) or "")
