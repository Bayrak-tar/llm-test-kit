"""Modele bağlanan istemciler. Ek paket gerektirmez."""

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

SEED = 42
DEFAULT_URLS = {"ollama": "http://127.0.0.1:11434", "openai": "https://api.openai.com/v1"}


class ProviderError(RuntimeError):
    """Modele ulaşılamadı veya model hata döndürdü."""


@dataclass(frozen=True)
class Reply:
    text: str
    seconds: float


def _request(url: str, payload: dict | None, headers: dict, timeout: float) -> dict:
    request = urllib.request.Request(
        url,
        data=None if payload is None else json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **headers},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")[:300]
        raise ProviderError(f"HTTP {error.code}: {detail}") from error
    except (OSError, ValueError) as error:
        raise ProviderError(f"{url} adresinden cevap alınamadı: {error}") from error


def _context_size(messages: list[dict]) -> int:
    """Metnin sığacağı bağlam boyutu. Ollama sığmayan metni uyarı vermeden keser.

    Türkçede bir token en az yaklaşık iki karakterdir; cevap için ayrıca yer bırakılır.
    """
    needed = sum(len(message["content"]) for message in messages) // 2 + 1500
    for size in (4096, 8192, 16384, 32768):
        if needed <= size:
            return size
    raise ProviderError("Metin çok uzun, modelin belleğine sığmaz. Daha kısa bir bölüm kullanın.")


def list_ollama_models(base_url: str) -> list[str]:
    try:
        data = _request(f"{base_url.rstrip('/')}/api/tags", None, {}, 10)
        return sorted(model["name"] for model in data["models"])
    except (ProviderError, KeyError, TypeError) as error:
        raise ProviderError("Ollama'ya ulaşılamadı. Ollama uygulamasını açın.") from error


class Ollama:
    def __init__(self, model: str, base_url: str, timeout: float):
        self.model, self.base_url, self.timeout = model, base_url.rstrip("/"), timeout
        self.context_size = 0

    def prepare(self, prompts: list[list[dict]]) -> None:
        """Modeli önceden yükler; böylece açılış süresi ilk sorunun süresine karışmaz.

        Bağlam boyutu baştan en uzun soruya göre seçilir, çünkü değişirse model yeniden yüklenir.
        """
        self.context_size = max(map(_context_size, prompts))
        self._chat([{"role": "user", "content": "."}], {"num_predict": 1})

    def _chat(self, messages: list[dict], options: dict, **extra) -> dict:
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": False,
            "options": {
                "temperature": 0,
                "seed": SEED,
                "num_ctx": max(self.context_size, _context_size(messages)),
                **options,
            },
            **extra,
        }
        return _request(f"{self.base_url}/api/chat", payload, {}, self.timeout)

    def chat(self, messages: list[dict], as_json: bool | dict = False) -> Reply:
        extra = {"format": "json" if as_json is True else as_json} if as_json else {}
        start = time.perf_counter()
        data = self._chat(messages, {}, **extra)
        elapsed = time.perf_counter() - start
        try:
            # Model araya giren başka bir istek yüzünden yeniden yüklenirse o süre sayılmaz.
            loading = data.get("load_duration", 0) / 1e9
            return Reply(data["message"]["content"], max(elapsed - loading, 0.0))
        except (KeyError, TypeError, AttributeError) as error:
            raise ProviderError("Ollama beklenmeyen biçimde cevap verdi") from error


class OpenAICompatible:
    """OpenAI biçimindeki /chat/completions uçları (vLLM, LM Studio, bulut servisleri)."""

    def __init__(self, model: str, base_url: str, timeout: float):
        self.model, self.base_url, self.timeout = model, base_url.rstrip("/"), timeout
        key = os.environ.get("LLMTEST_API_KEY")
        self.headers = {"Authorization": f"Bearer {key}"} if key else {}

    def prepare(self, prompts: list[list[dict]]) -> None:
        pass

    def chat(self, messages: list[dict], as_json: bool = False) -> Reply:
        payload = {"model": self.model, "messages": messages, "temperature": 0}
        if as_json:
            payload["response_format"] = {"type": "json_object"}
        start = time.perf_counter()
        data = _request(f"{self.base_url}/chat/completions", payload, self.headers, self.timeout)
        elapsed = time.perf_counter() - start
        try:
            return Reply(data["choices"][0]["message"]["content"] or "", elapsed)
        except (KeyError, IndexError, TypeError) as error:
            raise ProviderError("Sunucu beklenmeyen biçimde cevap verdi") from error


def create_provider(kind: str, model: str, base_url: str | None, timeout: float):
    cls = {"ollama": Ollama, "openai": OpenAICompatible}[kind]
    return cls(model, base_url or DEFAULT_URLS[kind], timeout)
