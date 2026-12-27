"""Bir cevaba uygulanan kontroller.

Her kontrol, beklenen değeri ve cevabı alır; sorun yoksa None, varsa kısa bir açıklama döndürür.
"""

import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass

from .text import contains, find_numbers, foreign_letters, matches_answer, normalize


@dataclass(frozen=True)
class CheckContext:
    question: str
    context: str
    judge: Callable[[str, str, str, str], tuple[bool, str]] | None = None


def _contains(expected, answer, _ctx):
    missing = [p for p in expected if not contains(answer, p)]
    return f"cevapta yok: {', '.join(missing)}" if missing else None


def _contains_any(expected, answer, _ctx):
    if any(contains(answer, p) for p in expected):
        return None
    return f"hiçbiri cevapta yok: {', '.join(expected)}"


def _answer(expected, answer, _ctx):
    if any(matches_answer(answer, option) for option in expected):
        return None
    return f"beklenen cevap yok: {' / '.join(expected)}"


def _not_contains(expected, answer, _ctx):
    present = [p for p in expected if contains(answer, p)]
    return f"cevapta olmamalı: {', '.join(present)}" if present else None


def _equals(expected, answer, _ctx):
    def clean(value):
        return normalize(value).strip(" .!\"'")

    if any(clean(answer) == clean(option) for option in expected):
        return None
    return f"tam olarak şu bekleniyordu: {' / '.join(expected)}"


def _regex(expected, answer, _ctx):
    return None if re.search(expected, answer) else f"desenle eşleşmedi: {expected}"


def _number(expected, answer, _ctx):
    for _, values in find_numbers(answer):
        if any(math.isclose(v, expected, rel_tol=1e-9, abs_tol=1e-9) for v in values):
            return None
    return f"{expected:g} sayısı cevapta yok"


def _max_words(expected, answer, _ctx):
    count = len(answer.split())
    return f"en fazla {expected} kelime olmalıydı, {count} kelime" if count > expected else None


def _json_keys(expected, answer, _ctx):
    body = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", answer)
    try:
        data = json.loads(body)
    except ValueError:
        return "geçerli JSON değil"
    if not isinstance(data, dict):
        return "JSON nesnesi değil"
    missing = [key for key in expected if key not in data]
    return f"JSON alanı eksik: {', '.join(missing)}" if missing else None


def _grounded_numbers(_expected, answer, ctx):
    """Cevaptaki her sayı verilen metinde veya soruda geçmeli; geçmeyen sayı uydurma sayılır."""
    known = set()
    for _, values in find_numbers(f"{ctx.context}\n{ctx.question}"):
        known |= values
    invented = [token for token, values in find_numbers(answer) if not values & known]
    return f"kaynakta olmayan sayı: {', '.join(invented)}" if invented else None


def _no_foreign_letters(_expected, answer, ctx):
    found = foreign_letters(answer, ctx.context + ctx.question)
    return f"cevaba yabancı harf karışmış: {found}" if found else None


def _judge(expected, answer, ctx):
    passed, reason = ctx.judge(expected, ctx.question, ctx.context, answer)
    return None if passed else f"hakem: {reason}"


CHECKS = {
    "contains": _contains,
    "contains_any": _contains_any,
    "answer": _answer,
    "not_contains": _not_contains,
    "equals": _equals,
    "regex": _regex,
    "number": _number,
    "max_words": _max_words,
    "json_keys": _json_keys,
    "grounded_numbers": _grounded_numbers,
    "no_foreign_letters": _no_foreign_letters,
    "judge": _judge,
}

_LISTS = {"contains", "contains_any", "answer", "not_contains", "equals", "json_keys"}


def parse_expected(name: str, value, has_context: bool):
    """Dosyadaki değeri doğrular ve kontrolün beklediği biçime çevirir."""
    if name not in CHECKS:
        raise ValueError(f"bilinmeyen kontrol '{name}'. Geçerli olanlar: {', '.join(CHECKS)}")
    if name in _LISTS:
        items = value if isinstance(value, list) else [value]
        ok = all(isinstance(i, str | int | float) and not isinstance(i, bool) for i in items)
        if not items or not ok or not all(str(i).strip() for i in items):
            raise ValueError(f"'{name}' boş olmayan bir metin veya metin listesi olmalı")
        return [str(i) for i in items]
    if name == "number":
        if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
            raise ValueError("'number' sıfır veya pozitif bir sayı olmalı")
    elif name == "max_words":
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError("'max_words' pozitif bir tam sayı olmalı")
    elif name in {"grounded_numbers", "no_foreign_letters"}:
        if value is not True:
            raise ValueError(f"'{name}' yalnız true olabilir")
        if name == "grounded_numbers" and not has_context:
            raise ValueError("'grounded_numbers' için 'context' gerekli")
    elif not isinstance(value, str) or not value.strip():
        raise ValueError(f"'{name}' boş olmayan bir metin olmalı")
    if name == "regex":
        try:
            re.compile(value)
        except re.error as error:
            raise ValueError(f"geçersiz desen: {error}") from error
    return value


def evaluate(expect: dict, answer: str, ctx: CheckContext) -> list[dict]:
    results = []
    for name, expected in expect.items():
        problem = CHECKS[name](expected, answer, ctx) if answer.strip() else "cevap boş"
        results.append({"check": name, "passed": problem is None, "detail": problem or ""})
    return results
