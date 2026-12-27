"""Test dosyasını okur ve doğrular."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import yaml

from .checks import parse_expected


class SuiteError(ValueError):
    """Test dosyası hatalı."""


@dataclass(frozen=True)
class Case:
    id: str
    category: str
    question: str
    context: str
    system: str
    expect: dict

    @property
    def messages(self) -> list[dict]:
        user = f"Metin:\n{self.context}\n\nSoru: {self.question}" if self.context else self.question
        messages = [{"role": "system", "content": self.system}] if self.system else []
        return [*messages, {"role": "user", "content": user}]

    @property
    def prompt_hash(self) -> str:
        """Modele giden metnin özeti. Değişirse kayıtlı cevap artık geçerli değildir."""
        return _digest(self.messages)

    @property
    def case_hash(self) -> str:
        """Soru ve beklentinin özeti. Değişirse eski sonuçla karşılaştırılamaz."""
        return _digest([self.messages, self.expect])


@dataclass(frozen=True)
class Suite:
    name: str
    cases: list[Case]


def _digest(value) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _text(data: dict, key: str, where: str, default: str | None = None) -> str:
    value = data.get(key, default)
    if value is None:
        raise SuiteError(f"{where}: '{key}' eksik")
    if not isinstance(value, str) or (default is None and not value.strip()):
        raise SuiteError(f"{where}: '{key}' metin olmalı")
    return value.strip()


def _reject_unknown(data: dict, allowed: set[str], where: str) -> None:
    unknown = set(data) - allowed
    if unknown:
        raise SuiteError(f"{where}: bilinmeyen alan: {', '.join(sorted(map(str, unknown)))}")


def load_suite(path: str | Path) -> Suite:
    try:
        content = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise SuiteError(f"Test dosyası okunamadı: {error}") from error
    return parse_suite(content)


def parse_suite(content: str) -> Suite:
    try:
        data = yaml.safe_load(content)
    except yaml.YAMLError as error:
        raise SuiteError(f"YAML hatası: {error}") from error
    if not isinstance(data, dict):
        raise SuiteError("Test dosyası 'name' ve 'cases' alanlarını içermeli")
    _reject_unknown(data, {"name", "system", "context", "cases"}, "dosya")
    name = _text(data, "name", "dosya")
    system = _text(data, "system", "dosya", "")
    shared_context = _text(data, "context", "dosya", "")
    raw_cases = data.get("cases")
    if not isinstance(raw_cases, list) or not raw_cases:
        raise SuiteError("'cases' en az bir soru içeren bir liste olmalı")

    cases, seen = [], set()
    for index, raw in enumerate(raw_cases, 1):
        where = f"{index}. soru"
        if not isinstance(raw, dict):
            raise SuiteError(f"{where}: alanlardan oluşmalı")
        case_id = _text(raw, "id", where)
        where = f"'{case_id}'"
        if case_id in seen:
            raise SuiteError(f"{where}: aynı id iki kez kullanılmış")
        seen.add(case_id)
        _reject_unknown(raw, {"id", "category", "question", "context", "system", "expect"}, where)
        context = _text(raw, "context", where, shared_context)
        expect = raw.get("expect")
        if not isinstance(expect, dict) or not expect:
            raise SuiteError(f"{where}: 'expect' en az bir kontrol içermeli")
        try:
            parsed = {k: parse_expected(k, v, bool(context)) for k, v in expect.items()}
        except ValueError as error:
            raise SuiteError(f"{where}: {error}") from error
        cases.append(
            Case(
                id=case_id,
                category=_text(raw, "category", where, "genel"),
                question=_text(raw, "question", where),
                context=context,
                system=_text(raw, "system", where, system),
                expect=parsed,
            )
        )
    return Suite(name, cases)
