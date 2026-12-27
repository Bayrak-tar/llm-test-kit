"""llmtest komutu.

Çıkış kodları: 0 başarılı, 1 kalite sınırı aşıldı, 2 test çalıştırılamadı.
"""

import argparse
import sys
from pathlib import Path

from .app import serve
from .compare import compare, gate_failures
from .providers import DEFAULT_URLS, create_provider
from .report import console_report, html_report
from .runner import Replay, make_judge, run_suite
from .storage import load_result, save_result, slug, write_text
from .suite import SuiteError, load_suite


def _ratio(value: str) -> float:
    try:
        number = float(value)
    except ValueError:
        number = -1.0
    if not 0 <= number <= 1:
        raise argparse.ArgumentTypeError("0 ile 1 arasında olmalı (örnek: 0.8)")
    return number


def _finish(result: dict, diff: dict | None, args) -> int:
    """Özeti yazar, istenirse HTML üretir ve kalite sınırlarını uygular."""
    print(console_report(result, diff))
    if args.html:
        write_text(Path(args.html), html_report(result, diff))
        print(f"HTML rapor: {args.html}")
    if result["summary"]["errors"]:
        print("\nBazı sorular değerlendirilemedi, sonuç güvenilir değil.", file=sys.stderr)
        return 2
    if args.max_drop is not None and (diff is None or not diff["shared"]):
        print("\n--max-drop için karşılaştırılabilir bir önceki sonuç yok.", file=sys.stderr)
        return 2
    failures = gate_failures(result, diff, args.min_accuracy, args.max_drop)
    for failure in failures:
        print(f"\nKALİTE SINIRI AŞILDI: {failure}", file=sys.stderr)
    return 1 if failures else 0


def _run(args) -> int:
    suite = load_suite(args.suite)
    if args.replay:
        provider = Replay(load_result(args.replay))
    elif args.model:
        provider = create_provider(args.provider, args.model, args.base_url, args.timeout)
    else:
        raise SuiteError("--model veya --replay gerekli")
    judge = None
    if args.judge_model:
        judge = make_judge(
            create_provider(args.provider, args.judge_model, args.base_url, args.timeout)
        )

    folder = Path(args.results) / slug(suite.name)
    baseline = args.baseline
    if not baseline and not args.replay:
        baseline = max(folder.glob("*.json"), default=None)
    previous = load_result(baseline) if baseline else None

    def progress(done: int, total: int) -> None:
        if sys.stderr.isatty():
            end = "\n" if done == total else ""
            print(f"\r{done}/{total} soru soruldu", end=end, file=sys.stderr, flush=True)

    result = run_suite(suite, provider, judge, progress)
    if not args.replay:
        path = save_result(result, folder)
        if path:
            print(f"Sonuç: {path}\n")
    return _finish(result, compare(previous, result) if previous else None, args)


def _compare(args) -> int:
    old, new = load_result(args.old), load_result(args.new)
    return _finish(new, compare(old, new), args)


def _check(args) -> int:
    suite = load_suite(args.suite)
    print(f"{suite.name}: {len(suite.cases)} soru, dosya geçerli.")
    return 0


def _app(args) -> int:
    return serve(args.port, args.base_url, not args.no_browser)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="llmtest", description="LLM cevaplarını test eder.")
    commands = parser.add_subparsers(dest="command", required=True)

    output = argparse.ArgumentParser(add_help=False)
    output.add_argument("--html", metavar="DOSYA", help="HTML raporu bu dosyaya yaz")
    output.add_argument("--min-accuracy", type=_ratio, metavar="ORAN", help="en düşük doğruluk")
    output.add_argument("--max-drop", type=_ratio, metavar="ORAN", help="izin verilen düşüş")

    run = commands.add_parser("run", parents=[output], help="testi çalıştır")
    run.add_argument("suite", help="YAML test dosyası")
    source = run.add_mutually_exclusive_group()
    source.add_argument("--model", help="model adı, örneğin qwen2.5:7b")
    source.add_argument("--replay", metavar="SONUÇ", help="kayıtlı cevapları modelsiz değerlendir")
    run.add_argument("--provider", choices=DEFAULT_URLS, default="ollama")
    run.add_argument("--base-url", help="sunucu adresi")
    run.add_argument("--judge-model", help="'judge' kontrolleri için hakem model")
    run.add_argument("--baseline", metavar="SONUÇ", help="varsayılan: aynı testin son sonucu")
    run.add_argument("--results", default="results", help="sonuç klasörü")
    run.add_argument("--timeout", type=float, default=180, help="soru başına saniye")
    run.set_defaults(handler=_run)

    diff = commands.add_parser("compare", parents=[output], help="iki sonucu karşılaştır")
    diff.add_argument("old")
    diff.add_argument("new")
    diff.set_defaults(handler=_compare)

    check = commands.add_parser("check", help="test dosyasını modelsiz doğrula")
    check.add_argument("suite")
    check.set_defaults(handler=_check)

    app = commands.add_parser("app", help="metnini yapıştırıp modelleri karşılaştıran sayfayı aç")
    app.add_argument("--port", type=int, default=8765)
    app.add_argument("--base-url", default=DEFAULT_URLS["ollama"], help="Ollama adresi")
    app.add_argument("--no-browser", action="store_true", help="tarayıcıyı kendiliğinden açma")
    app.set_defaults(handler=_app)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except SuiteError as error:
        print(f"Hata: {error}", file=sys.stderr)
        return 2
