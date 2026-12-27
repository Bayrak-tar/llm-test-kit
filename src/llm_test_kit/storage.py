"""Sonuç dosyalarını okuma ve yazma."""

import json
import re
from pathlib import Path

from .suite import SuiteError


def slug(text: str) -> str:
    return re.sub(r"[^\w.-]+", "-", text)[:60].strip("-.") or "test"


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def load_result(path: str | Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SuiteError(f"Sonuç dosyası okunamadı ({path}): {error}") from error
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise SuiteError(f"{path} bir llmtest sonuç dosyası değil")
    return data


def save_result(result: dict, folder: Path) -> Path | None:
    """Yalnız eksiksiz sonuçları saklar; yarım kalan bir çalıştırma karşılaştırmayı bozmaz."""
    if result["summary"]["errors"]:
        return None
    stamp = re.sub(r"\D", "", result["created_at"][:26])
    path = folder / f"{stamp}-{slug(result['model'])}.json"
    write_text(path, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return path
