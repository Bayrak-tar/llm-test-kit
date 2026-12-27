"""Metni yapıştırıp modelleri karşılaştırmak için yerel web sayfası.

Yalnız bu bilgisayardan erişilir; metin dışarı gönderilmez, yerel Ollama'ya gider.
"""

import json
import os
import re
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path

from .generate import build_suite, suggest_questions, verify_questions
from .providers import Ollama, ProviderError, list_ollama_models
from .runner import Replay, run_suite
from .storage import load_result, save_result, slug, write_text
from .suite import SuiteError, load_suite

MAX_BODY = 1_000_000


class AppServer(ThreadingHTTPServer):
    daemon_threads = True
    # Windows aksi hâlde aynı portta ikinci kopyaya izin verir ve istekler eskisine gider.
    allow_reuse_address = os.name != "nt"

    def __init__(self, port: int, ollama_url: str, folder: Path, timeout: float = 300):
        super().__init__(("127.0.0.1", port), Handler)
        self.ollama_url, self.folder, self.model_timeout = ollama_url, folder, timeout

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}"

    def provider(self, body: dict) -> Ollama:
        model = body.get("model")
        if not isinstance(model, str) or not model:
            raise SuiteError("Model seçin.")
        return Ollama(model, self.ollama_url, self.model_timeout)

    def questions(self, body: dict) -> dict:
        return suggest_questions(self.provider(body), body.get("text"))

    def verify(self, body: dict) -> dict:
        provider = self.provider(body)
        return {"verdicts": verify_questions(provider, body.get("text"), body.get("questions"))}

    def save_suite(self, body: dict) -> dict:
        name, content = build_suite(body.get("text"), body.get("questions"))
        file = f"{slug(name)}-{datetime.now():%Y%m%d-%H%M%S-%f}.yaml"
        path = self.folder / "testlerim" / file
        write_text(path, content)
        load_suite(path)
        return {"suite": file}

    def _results(self, file) -> Path:
        if not isinstance(file, str) or not re.fullmatch(r"[\w.-]+\.yaml", file):
            raise SuiteError("Test dosyası bulunamadı.")
        return self.folder / "results" / Path(file).stem

    def run(self, body: dict) -> dict:
        """Testi çalıştırır; "replay" verilirse kayıtlı cevapları yeniden değerlendirir."""
        folder, provider = self._results(body.get("suite")), self.provider(body)
        suite = load_suite(self.folder / "testlerim" / body["suite"])
        if body.get("replay"):
            saved = [load_result(path) for path in self._results(body["replay"]).glob("*.json")]
            saved = [result for result in saved if result["model"] == provider.model]
            if not saved:
                raise SuiteError(
                    f"{provider.model} için kayıtlı cevap yok; testi yeniden başlatın."
                )
            provider = Replay(max(saved, key=lambda result: result["created_at"]))
        result = run_suite(suite, provider)
        save_result(result, folder)
        return result


class Handler(BaseHTTPRequestHandler):
    server: AppServer

    def _send(self, status: int, content: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def _json(self, status: int, data: dict) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json")

    def _local(self) -> bool:
        """Başka bir sitenin tarayıcı üzerinden bu sunucuyu kullanmasını engeller."""
        port = self.server.server_port
        if self.headers.get("Host") in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            return True
        self._json(403, {"error": "İzin verilmeyen adres."})
        return False

    def _answer(self, action) -> None:
        try:
            self._json(200, action())
        except (SuiteError, ProviderError) as error:
            self._json(400, {"error": str(error)})

    def do_GET(self) -> None:
        if not self._local():
            return
        if self.path == "/":
            page = files(__package__).joinpath("app.html").read_bytes()
            self._send(200, page, "text/html")
        elif self.path == "/api/models":
            self._answer(lambda: {"models": list_ollama_models(self.server.ollama_url)})
        else:
            self._json(404, {"error": "Sayfa bulunamadı."})

    def _body(self) -> bytes | None:
        """İstek gövdesini okur. Okunmadan cevap verilirse Windows bağlantıyı koparabilir."""
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return None
        return self.rfile.read(length) if 0 <= length <= MAX_BODY else None

    def do_POST(self) -> None:
        raw = self._body()
        if not self._local():
            return
        action = {
            "/api/questions": self.server.questions,
            "/api/verify": self.server.verify,
            "/api/suite": self.server.save_suite,
            "/api/run": self.server.run,
        }.get(self.path)
        if action is None:
            self._json(404, {"error": "Sayfa bulunamadı."})
            return
        # Tarayıcılar başka siteden JSON gönderirken izin ister; bu sunucu o izni vermez.
        if self.headers.get_content_type() != "application/json":
            self._json(415, {"error": "JSON bekleniyordu."})
            return
        try:
            body = json.loads(raw or b"")
        except ValueError:
            body = None
        if not isinstance(body, dict):
            self._json(400, {"error": "İstek okunamadı."})
            return
        self._answer(lambda: action(body))

    def log_message(self, *args) -> None:
        pass


def serve(port: int, ollama_url: str, open_browser: bool = True) -> int:
    try:
        server = AppServer(port, ollama_url, Path.cwd())
    except OSError as error:
        raise SuiteError(
            f"{port} numaralı port kullanımda. Program zaten açıksa önce eski pencereyi "
            f"kapatın. ({error})"
        ) from error
    print(f"Sayfa açık: {server.url}\nKapatmak için Ctrl+C")
    if open_browser:
        webbrowser.open(server.url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
