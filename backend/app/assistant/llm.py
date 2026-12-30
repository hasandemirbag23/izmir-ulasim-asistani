"""Yerel dil modeli (Ollama) istemcisi."""

import json
import logging
import os
from collections.abc import Iterator
from dataclasses import dataclass

import httpx2 as httpx

from .prompts import answer_messages, tool_selection_messages
from .tools import TOOLS

logger = logging.getLogger("app.llm")


class ModelUnavailable(Exception):
    """Ollama'ya ulaşılamıyor ya da model yüklü değil."""


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict


class LanguageModel:
    def __init__(self) -> None:
        self.name = os.environ.get("LLM_MODEL", "qwen3:1.7b")
        self._client = httpx.Client(
            base_url=os.environ.get("OLLAMA_URL", "http://localhost:11434"),
            timeout=httpx.Timeout(120, connect=3),
        )

    def close(self) -> None:
        self._client.close()

    def select_tool(
        self,
        question: str,
        previous: tuple[str, str, dict] | None = None,
        excluded: tuple[str, ...] = (),
    ) -> ToolCall | None:
        """Soruya uyan fonksiyonu seçtirir. Model fonksiyon çağırmazsa None döner."""
        messages = tool_selection_messages(question, previous, excluded=excluded)
        tools = [t for t in TOOLS if t["function"]["name"] not in excluded]
        body = self._body(messages, max_tokens=128)
        try:
            response = self._client.post("/api/chat", json=body | {"tools": tools, "stream": False})
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise ModelUnavailable(str(error)) from error
        calls = response.json()["message"].get("tool_calls")
        function = calls[0]["function"] if calls else {}
        # Küçük model, kendisine tanıtılmamış bir fonksiyon adı da uydurabilir.
        if function.get("name") not in {t["function"]["name"] for t in tools}:
            return None
        return ToolCall(function["name"], function.get("arguments") or {})

    def write_answer(self, facts: str) -> Iterator[str]:
        """Sorgu sonucunu cümleye döktürür, metni parça parça verir."""
        body = self._body(answer_messages(facts), max_tokens=250)
        try:
            with self._client.stream("POST", "/api/chat", json=body) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if line and (text := json.loads(line)["message"].get("content")):
                        yield text
        except httpx.HTTPError as error:
            raise ModelUnavailable(str(error)) from error

    def warm_up(self) -> None:
        """Modeli belleğe alır ve sabit talimatları önbelleğe işletir."""
        self.select_tool("selam")
        for _ in self.write_answer("Hat: 54\nGün: bugün\nŞirinyer yönü | ilk 06:10 | son 23:45"):
            pass
        logger.info("model hazır: %s", self.name)

    def _body(self, messages: list[dict], max_tokens: int) -> dict:
        return {
            "model": self.name,
            "messages": messages,
            "think": False,
            "keep_alive": -1,  # model bellekte kalır, her istekte yeniden yüklenmez
            "options": {"temperature": 0, "seed": 1, "num_ctx": 4096, "num_predict": max_tokens},
        }
