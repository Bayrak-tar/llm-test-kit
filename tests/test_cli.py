"""Komutu uçtan uca dener. Model yerine yerel bir sahte sunucu kullanılır."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from llm_test_kit.cli import main

ROOT = Path(__file__).parent.parent
SUITE = """
name: deneme
cases:
  - {id: bir, question: Soru bir, expect: {contains: doğru}}
  - {id: iki, question: Soru iki, expect: {contains: doğru}}
"""


@pytest.fixture
def server():
    """Soru metnine göre cevap veren sahte Ollama ve OpenAI sunucusu."""

    class Handler(BaseHTTPRequestHandler):
        answers: dict = {}
        requests: list = []

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            Handler.requests.append((self.path, body, dict(self.headers)))
            text = Handler.answers.get(body["messages"][-1]["content"], "doğru")
            if text is None:
                self.send_error(500)
                return
            message = {"content": text}
            data = {"message": message, "load_duration": 0, "choices": [{"message": message}]}
            raw = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    Handler.url = f"http://127.0.0.1:{httpd.server_port}"
    yield Handler
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def run(server, tmp_path):
    suite = tmp_path / "suite.yaml"
    suite.write_text(SUITE, encoding="utf-8")

    def execute(*extra, model="m1"):
        return main(
            [
                "run",
                str(suite),
                "--model",
                model,
                "--base-url",
                server.url,
                "--results",
                str(tmp_path / "results"),
                *extra,
            ]
        )

    execute.suite = suite
    execute.saved = lambda: sorted((tmp_path / "results" / "deneme").glob("*.json"))
    return execute


def test_run_reports_change_and_blocks_drop(run, server, tmp_path, capsys):
    assert run() == 0
    assert "Doğruluk: %100,0" in capsys.readouterr().out

    server.answers = {"Soru iki": "yanlış <b>cevap</b>"}
    html = tmp_path / "rapor.html"
    assert run("--max-drop", "0.1", "--html", str(html), model="m2") == 1
    output = capsys.readouterr()
    assert "değişim: -50,0 puan" in output.out
    assert "Bozulan: iki" in output.out
    assert "KALİTE SINIRI" in output.err
    page = html.read_text(encoding="utf-8")
    assert "yanlış &lt;b&gt;cevap" in page and "<b>cevap" not in page


def test_min_accuracy(run, server):
    server.answers = {"Soru iki": "yanlış"}
    assert run("--min-accuracy", "0.5") == 0
    assert run("--min-accuracy", "0.6") == 1


def test_max_drop_needs_a_previous_result(run):
    assert run("--max-drop", "0.1") == 2


def test_server_error_is_not_saved_as_result(run, server):
    server.answers = {"Soru iki": None}
    assert run() == 2
    assert run.saved() == []


def test_stops_at_once_when_model_is_unreachable(run, server, capsys):
    server.answers = {"Soru bir": None}
    server.requests.clear()
    assert run() == 2
    assert len(server.requests) == 2  # model yükleme ve ilk soru
    assert "İlk soruya cevap alınamadı" in capsys.readouterr().err


def test_changed_question_is_not_compared(run, capsys):
    run()
    run.suite.write_text(SUITE.replace("Soru iki", "Soru üç"), encoding="utf-8")
    run()
    assert "değişmiş 1 soru karşılaştırmaya girmedi" in capsys.readouterr().out


def test_replay_rechecks_saved_answers_without_model(run, server):
    run()
    saved = str(run.saved()[0])
    calls = len(server.requests)
    replay = ["run", str(run.suite), "--replay", saved, "--min-accuracy", "1"]
    assert main(replay) == 0
    run.suite.write_text(SUITE.replace("doğru", "başka"), encoding="utf-8")
    assert main(replay) == 1
    run.suite.write_text(SUITE.replace("Soru iki", "Soru üç"), encoding="utf-8")
    assert main(replay) == 2
    assert len(server.requests) == calls


def test_compare_command(run, server):
    run()
    server.answers = {"Soru bir": "yanlış"}
    run()
    old, new = map(str, run.saved())
    assert main(["compare", old, new, "--max-drop", "0.2"]) == 1
    assert main(["compare", new, old, "--max-drop", "0"]) == 0


def test_judge(run, server, capsys):
    run.suite.write_text(
        "name: deneme\ncases:\n  - {id: a, question: S, expect: {judge: Kibar olmalı}}\n",
        encoding="utf-8",
    )
    assert run() == 2
    assert "--judge-model" in capsys.readouterr().err

    def verdict(value):
        content = {"ölçüt": "Kibar olmalı", "metin": "", "soru": "S", "cevap": "doğru"}
        server.answers = {json.dumps(content, ensure_ascii=False): value}

    verdict('{"reason": "kaba", "pass": false}')
    assert run("--judge-model", "h", "--min-accuracy", "1") == 1
    assert "hakem: kaba" in capsys.readouterr().out
    verdict('{"reason": "iyi", "pass": true}')
    assert run("--judge-model", "h", "--min-accuracy", "1") == 0
    verdict("karar yok")
    assert run("--judge-model", "h") == 2


def test_openai_provider_sends_key(run, server, monkeypatch):
    monkeypatch.setenv("LLMTEST_API_KEY", "test-degeri")
    assert run("--provider", "openai") == 0
    path, body, headers = server.requests[-1]
    assert path == "/chat/completions"
    assert body["model"] == "m1"
    assert headers["Authorization"] == "Bearer test-degeri"


@pytest.mark.parametrize("name", ["turkce.yaml", "hakem.yaml"])
def test_example_suites_are_valid(name):
    assert main(["check", str(ROOT / "examples" / name)]) == 0


@pytest.mark.parametrize(
    "text",
    [
        "",
        "name: x",
        "name: x\ncases: []",
        "cases: [",
        SUITE.replace("iki,", "bir,", 1),
        SUITE.replace("contains", "contians"),
        SUITE + "typo: 1",
    ],
)
def test_invalid_suites(tmp_path, text):
    path = tmp_path / "bad.yaml"
    path.write_text(text, encoding="utf-8")
    assert main(["check", str(path)]) == 2
