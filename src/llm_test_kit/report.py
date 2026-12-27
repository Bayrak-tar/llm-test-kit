"""Terminal özeti ve tek dosyalık HTML rapor."""

from html import escape


def percent(value: float) -> str:
    return f"%{value * 100:.1f}".replace(".", ",")


def seconds(value: float | None) -> str:
    return "ölçülemedi" if value is None else f"{value:.2f} sn".replace(".", ",")


def points(value: float) -> str:
    return f"{value * 100:+.1f} puan".replace(".", ",")


def by_category(cases: list[dict]) -> dict[str, tuple[int, int]]:
    groups: dict[str, tuple[int, int]] = {}
    for case in cases:
        passed, total = groups.get(case["category"], (0, 0))
        groups[case["category"]] = (passed + case["passed"], total + 1)
    return groups


def problems(case: dict) -> list[str]:
    if case["error"]:
        return [f"hata: {case['error']}"]
    return [f"{c['check']}: {c['detail']}" for c in case["checks"] if not c["passed"]]


def _change_lines(diff: dict) -> list[str]:
    if not diff["shared"]:
        return ["Önceki sonuçla ortak soru yok, karşılaştırma yapılamadı."]
    lines = [
        f"Önceki ({diff['old_model']}): {percent(diff['old_accuracy'])}, "
        f"şimdi: {percent(diff['new_accuracy'])}, değişim: {points(diff['change'])}"
    ]
    if diff["broken"]:
        lines.append(f"Bozulan: {', '.join(diff['broken'])}")
    if diff["fixed"]:
        lines.append(f"Düzelen: {', '.join(diff['fixed'])}")
    if diff["not_compared"]:
        lines.append(f"Yeni veya değişmiş {diff['not_compared']} soru karşılaştırmaya girmedi.")
    return lines


def console_report(result: dict, diff: dict | None) -> str:
    summary = result["summary"]
    lines = [f"{result['suite']} | model: {result['model']}", ""]
    for case in result["cases"]:
        if not case["passed"]:
            lines.append(f"KALDI  {case['id']}")
            lines.extend(f"       {problem}" for problem in problems(case))
    if summary["failed"]:
        lines.append("")
    lines += [
        f"Geçen: {summary['passed']}   Kalan: {summary['failed']}   Toplam: {summary['total']}",
        f"Doğruluk: {percent(summary['accuracy'])}",
        f"Ortalama süre: {seconds(summary['avg_seconds'])}",
    ]
    if summary["errors"]:
        lines.append(f"Cevap alınamayan veya değerlendirilemeyen: {summary['errors']}")
    if diff:
        lines += ["", *_change_lines(diff)]
    return "\n".join(lines)


_STYLE = """
:root{color-scheme:light dark;--bg:#fff;--fg:#1c2126;--muted:#5b6570;--line:#d9dee3;
--good:#176b3a;--bad:#b3261e}
@media(prefers-color-scheme:dark){:root{--bg:#15181b;--fg:#e7eaed;--muted:#a0a9b2;--line:#353b41;
--good:#6fce95;--bad:#ff9a91}}
body{margin:0 auto;max-width:900px;padding:2rem 1rem;background:var(--bg);color:var(--fg);
font:16px/1.55 system-ui,sans-serif}
h1{font-size:1.5rem;margin:0}h2{font-size:1.1rem;margin:2.2rem 0 .6rem}
.muted{color:var(--muted)}.good{color:var(--good)}.bad{color:var(--bad)}
dl{display:flex;flex-wrap:wrap;gap:1rem 2.5rem;margin:1.5rem 0}dt{color:var(--muted)}
dd{margin:0;font-size:1.5rem;font-weight:600}
table{border-collapse:collapse}td,th{text-align:left;padding:.35rem 2rem .35rem 0;
border-bottom:1px solid var(--line)}
details{border-bottom:1px solid var(--line);padding:.6rem 0}summary{cursor:pointer}
summary b{display:inline-block;min-width:4rem}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;margin:.2rem 0 .8rem;
padding-left:.8rem;border-left:2px solid var(--line)}
details p{margin:.6rem 0 0}
"""


def _case_html(case: dict) -> str:
    label, css = ("Geçti", "good") if case["passed"] else ("Kaldı", "bad")
    issues = "".join(f'<p class="bad">{escape(p)}</p>' for p in problems(case))
    opened = "" if case["passed"] else " open"
    return (
        f'<details{opened}><summary><b class="{css}">{label}</b> {escape(case["id"])} '
        f'<span class="muted">{escape(case["category"])}, {seconds(case["seconds"])}</span>'
        f"</summary>{issues}<p class=muted>Soru</p><pre>{escape(case['question'])}</pre>"
        f"<p class=muted>Cevap</p><pre>{escape(case['answer']) or '(boş)'}</pre></details>"
    )


def html_report(result: dict, diff: dict | None = None) -> str:
    summary = result["summary"]
    facts = [
        ("Doğruluk", percent(summary["accuracy"])),
        ("Geçen", str(summary["passed"])),
        ("Kalan", str(summary["failed"])),
        ("Ortalama süre", seconds(summary["avg_seconds"])),
    ]
    if diff and diff["shared"]:
        facts.append(("Değişim", points(diff["change"])))
    tiles = "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in facts)
    changes = ""
    if diff:
        body = "".join(f"<p>{escape(line)}</p>" for line in _change_lines(diff))
        changes = f"<h2>Önceki sonuca göre</h2>{body}"
    rows = "".join(
        f"<tr><td>{escape(name)}</td><td>{passed}/{total}</td></tr>"
        for name, (passed, total) in by_category(result["cases"]).items()
    )
    created = escape(result["created_at"][:16].replace("T", " "))
    ordered = sorted(result["cases"], key=lambda case: case["passed"])
    return f"""<!DOCTYPE html>
<html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(result["suite"])} | {escape(result["model"])}</title><style>{_STYLE}</style></head>
<body><h1>{escape(result["suite"])}</h1>
<p class="muted">Model: {escape(result["model"])}. Tarih: {created} UTC</p>
<dl>{tiles}</dl>{changes}
<h2>Kategoriler</h2><table><tr><th>Kategori</th><th>Geçen</th></tr>{rows}</table>
<h2>Sorular</h2>{"".join(_case_html(case) for case in ordered)}
</body></html>
"""
