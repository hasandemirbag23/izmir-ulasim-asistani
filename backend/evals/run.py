"""Modellerin fonksiyon seçme doğruluğunu ve hızını ölçer.

Kullanım: uv run python -m evals.run <gelistirme|sinav|200> qwen3:1.7b [başka modeller...]
Model adının sonuna "+orneksiz" eklenirse örnek çağrılar gönderilmez.
Talimatlar yalnızca "gelistirme" sorularına bakılarak düzeltilir; "sinav" soruları
modelin görmediği sorulardaki başarıyı ölçmek için ayrı tutulur.
"""

import json
import math
import os
import statistics
import sys
import urllib.request
from collections import Counter
from pathlib import Path

from app.assistant.prompts import tool_selection_messages
from app.assistant.resolve import _ROUTE_WORDS, _STATION_WORDS
from app.assistant.tools import TOOLS
from app.text import name_variants, normalize

URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
IGNORED_WORDS = {"durak", "duragi", "duragindan", "hatti", "numarali", "numara", "otobusu"}


def simplify(value: object) -> str:
    text = str(value).translate(str.maketrans("İIıÇçĞğÖöŞşÜüÂâ", "iiiccggoossuuaa")).lower()
    words = "".join(c if c.isalnum() else " " for c in text).split()
    return " ".join(w for w in words if w not in IGNORED_WORDS)


def accepted_by_app(key: str, given: object, expected: object) -> bool:
    """Uygulama "Konak durağı" ya da "Göztepe'ye" yazılsa da doğru kaydı bulur."""
    if key == "dakika":
        return str(given) == str(expected)
    words = _ROUTE_WORDS if key == "hat" else _STATION_WORDS
    return normalize(str(expected)) in name_variants(str(given), words)


def confidence(right: int, total: int) -> str:
    """Yüzde 95 güven aralığı (Wilson)."""
    z, p = 1.96, right / total
    middle = (p + z * z / (2 * total)) / (1 + z * z / total)
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total**2)) / (1 + z * z / total)
    return f"%{100 * (middle - half):.0f}-%{100 * (middle + half):.0f}"


def ask(model: str, question: str, with_examples: bool) -> dict:
    body = {
        "model": model,
        "messages": tool_selection_messages(question, with_examples=with_examples),
        "tools": TOOLS,
        "stream": False,
        "think": False,
        "keep_alive": -1,
        "options": {"temperature": 0, "seed": 1, "num_ctx": 4096, "num_predict": 128},
    }
    request = urllib.request.Request(f"{URL}/api/chat", json.dumps(body).encode())
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)


def evaluate(name: str, questions: list) -> None:
    model, _, option = name.partition("+")
    with_examples = option != "orneksiz"
    ask(model, "Merhaba", with_examples)  # model yüklenir, ilk soru yükleme süresini ölçmesin
    right_tool = right_all = in_app = 0
    by_tool: Counter[str] = Counter()
    times, failures = [], []
    for question, tool, expected in questions:
        answer = ask(model, question, with_examples)
        times.append(answer["total_duration"] / 1e6)
        calls = answer["message"].get("tool_calls") or []
        call = calls[0]["function"] if calls else {"name": None, "arguments": {}}
        given = {k: v for k, v in call["arguments"].items() if v not in (None, "")}
        tool_ok = call["name"] == tool
        args_ok = tool == "kapsam_disi" or all(
            simplify(given.get(key, "")) == simplify(value) for key, value in expected.items()
        )
        if "hat" in given and "hat" not in expected and tool == "yaklasan_seferler":
            args_ok = False  # sorulmayan bir hatta daraltmak cevabı eksiltir
        right_tool += tool_ok
        right_all += tool_ok and args_ok
        # Uygulamada: çağrı yoksa modelin metni gösterilmez, "bilmiyorum" denir.
        if tool == "kapsam_disi":
            app_ok = tool_ok or not calls
        else:
            extra_route = "hat" in given and "hat" not in expected
            app_ok = tool_ok and not extra_route and all(
                accepted_by_app(k, given.get(k, ""), v) for k, v in expected.items()
            )
        in_app += app_ok
        by_tool[tool] += app_ok
        if not app_ok:
            text = answer["message"].get("content", "")[:60]
            failures.append(f"    {question}\n      -> {call['name']} {given} {text}")
    total = len(questions)
    print(
        f"{name}: fonksiyon {right_tool}/{total}, parametrelerle {right_all}/{total}, "
        f"uygulamada {in_app}/{total} ({confidence(in_app, total)}), "
        f"medyan {statistics.median(times):.0f} ms, en yavaş {max(times):.0f} ms"
    )
    print("  tiplere göre:", dict(by_tool))
    print("\n".join(failures), flush=True)


if __name__ == "__main__":
    dataset, *models = sys.argv[1:]
    folder = Path(__file__).parent
    if dataset == "200":
        questions = json.loads((folder / "questions_200.json").read_text())
    else:
        questions = json.loads((folder / "questions.json").read_text())[dataset]
    for name in models:
        evaluate(name, questions)
