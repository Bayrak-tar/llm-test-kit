import json
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from llm_test_kit.app import AppServer, serve
from llm_test_kit.generate import build_suite, suggest_questions, verify_questions
from llm_test_kit.providers import ProviderError, Reply, _context_size
from llm_test_kit.suite import SuiteError, load_suite

TEXT = "Siparişler 3 iş günü içinde kargoya verilir. Kargo ücreti 1.250 TL olur."


class Writer:
    """Kolay soru isteğine data, zor soru isteğine hard ile cevap verir."""

    def __init__(self, data, hard=None):
        self.data, self.hard = data, hard or {"questions": []}

    def chat(self, messages, as_json=False):
        data = self.data if "unanswerable" in as_json["properties"] else self.hard
        return Reply(data if isinstance(data, str) else json.dumps(data), 0.1)


def test_suggestions_drop_answers_missing_from_text():
    data = {
        "questions": [
            {"question": "Kaç günde kargolanır?", "answer": "3 iş günü"},
            {"question": "kaç günde kargolanır?", "answer": "3 iş günü"},
            {"question": "Kargo firması hangisi?", "answer": "Hızlı Kargo"},
        ],
        "unanswerable": ["İade süresi nedir?", "Mağaza nerede?", "Fazladan soru?"],
    }
    result = suggest_questions(Writer(data), TEXT)
    assert [q["answer"] for q in result["questions"]] == ["3 iş günü", "Metinde yok", "Metinde yok"]
    assert result["dropped"] == 2


def test_questions_with_invented_numbers_are_dropped():
    data = {"questions": [], "unanswerable": ["Şirketin 2025 planları nedir?", "Mağaza nerede?"]}
    hard = {
        "questions": [
            {"question": "2 kargo kaç TL?", "solution": "2 x 1.250", "answer": "2.500 TL"},
            {"question": "Eksik soru?", "solution": "", "answer": ""},
        ]
    }
    result = suggest_questions(Writer(data, hard), TEXT)
    assert [(q["kind"], q["answer"]) for q in result["questions"]] == [
        ("hard", "2.500 TL"),
        ("missing", "Metinde yok"),
    ]
    assert result["dropped"] == 2


def test_second_model_flags_disputed_questions():
    class Checker:
        def prepare(self, prompts):
            assert len(prompts) == 2

        def chat(self, messages):
            asked = messages[-1]["content"]
            return Reply("3 gün" if "Süre" in asked else "Bozcaada'da istasyon açacak", 0.1)

    questions = [
        {"question": "Süre?", "answer": "3 iş günü"},
        {"question": "Planlar?", "answer": "Metinde yok"},
    ]
    verdicts = verify_questions(Checker(), TEXT, questions)
    assert [v["agrees"] for v in verdicts] == [True, False]
    assert "Bozcaada" in verdicts[1]["answer"]


@pytest.mark.parametrize(
    "data",
    [
        "bozuk",
        {},
        {"questions": ["x", None], "unanswerable": 3},
        {"questions": [], "unanswerable": []},
    ],
)
def test_unusable_suggestions_are_reported(data):
    with pytest.raises(ProviderError):
        suggest_questions(Writer(data), TEXT)


def test_built_suite_loads_with_shared_text(tmp_path):
    questions = [
        {"question": "Ücret?", "answer": "1.250"},
        {"question": "Süre?", "answer": "3 iş günü; üç iş günü"},
        {"question": "İade?", "answer": "Metinde yok"},
    ]
    path = tmp_path / "s.yaml"
    path.write_text(build_suite(TEXT, questions)[1], encoding="utf-8")
    cases = load_suite(path).cases
    assert cases[0].expect == {"answer": ["1.250"], "no_foreign_letters": True}
    assert cases[1].expect["answer"] == ["3 iş günü", "üç iş günü"]
    assert cases[2].category == "uydurmama"
    assert all(case.context == TEXT for case in cases)


@pytest.mark.parametrize(
    ("text", "questions"),
    [
        ("", [{"question": "a", "answer": "b"}]),
        (TEXT, []),
        (TEXT, [{"question": "a", "answer": ";"}]),
        (TEXT, [{"question": " ", "answer": "b"}]),
        ("a" * 30_001, [{"question": "a", "answer": "b"}]),
    ],
)
def test_incomplete_input_is_rejected(text, questions):
    with pytest.raises(SuiteError):
        build_suite(text, questions)


def test_context_grows_with_text_and_refuses_overflow():
    def size(length):
        return _context_size([{"content": "a" * length}])

    assert size(100) == 4096
    assert size(30_000) == 32768
    with pytest.raises(ProviderError):
        size(100_000)


@pytest.fixture
def app(tmp_path):
    class FakeOllama(BaseHTTPRequestHandler):
        def _reply(self, data):
            raw = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            self._reply({"models": [{"name": "b"}, {"name": "a"}]})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            answer = "3 iş günü" if body["model"] == "a" else "5 gün"
            if "format" in body:
                question = {"question": "Kaç günde?", "answer": "3 iş günü"}
                answer = json.dumps({"questions": [question], "unanswerable": []})
            self._reply({"message": {"content": answer}})

        def log_message(self, *args):
            pass

    ollama = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
    server = AppServer(0, f"http://127.0.0.1:{ollama.server_port}", tmp_path)
    for item in (ollama, server):
        threading.Thread(target=item.serve_forever, daemon=True).start()
    yield server
    for item in (server, ollama):
        item.shutdown()
        item.server_close()


def call(app, path, body=None, headers=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(
        app.url + path, data, {"Content-Type": "application/json", **(headers or {})}
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()


def test_paste_approve_compare(app, tmp_path):
    assert "Metnini yapıştır" in call(app, "/")[1]
    assert json.loads(call(app, "/api/models")[1]) == {"models": ["a", "b"]}
    questions = json.loads(call(app, "/api/questions", {"text": TEXT, "model": "a"})[1])
    body = {"text": TEXT, "questions": questions["questions"]}
    verdicts = json.loads(call(app, "/api/verify", {**body, "model": "b"})[1])["verdicts"]
    assert verdicts == [{"agrees": False, "answer": "5 gün"}]
    suite = json.loads(call(app, "/api/suite", body)[1])["suite"]
    scores = [
        json.loads(call(app, "/api/run", {"suite": suite, "model": model})[1])["summary"]["passed"]
        for model in ("a", "b")
    ]
    assert scores == [1, 0]
    assert len(list((tmp_path / "results").rglob("*.json"))) == 2

    # "Doğru say": kabul edilen cevap eklenir, kayıtlı cevaplar modelsiz yeniden değerlendirilir.
    app.ollama_url = "http://127.0.0.1:9"
    body["questions"][0]["answer"] += "; 5 gün"
    accepted = json.loads(call(app, "/api/suite", body)[1])["suite"]
    replay = {"suite": accepted, "model": "b", "replay": suite}
    assert json.loads(call(app, "/api/run", replay)[1])["summary"]["passed"] == 1
    assert call(app, "/api/run", {**replay, "model": "c"})[0] == 400


def test_second_copy_on_same_port_is_refused(app):
    with pytest.raises(SuiteError, match="eski pencereyi kapatın"):
        serve(app.server_port, app.ollama_url, open_browser=False)


def test_app_rejects_bad_requests(app):
    assert call(app, "/api/models", headers={"Host": "kotu.example"})[0] == 403
    assert call(app, "/api/suite", {}, {"Content-Type": "text/plain"})[0] == 415
    assert call(app, "/api/run", {"suite": "../x.yaml", "model": "a"})[0] == 400
    assert call(app, "/api/questions", {"text": "", "model": "a"})[0] == 400
    assert call(app, "/api/suite", [])[0] == 400
