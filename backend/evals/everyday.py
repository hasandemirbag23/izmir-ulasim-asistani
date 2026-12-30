"""Eksik, belirsiz ve ağızla yazılmış soruları ölçer: uv run python -m evals.everyday [dosya]

Beklenen davranış: "sor" eksik bilgiyi sormak, "yok" bilmediğini söylemek, "cevap" cevaplamak.
"""

import json
import sys
from collections import Counter
from pathlib import Path

from app.assistant.limits import REFUSALS
from app.assistant.service import Assistant, ChatRequest
from app.db import Database
from app.main import get_now
from evals.pipeline import SilentModel


def outcome(assistant: Assistant, question: str) -> tuple[str, str]:
    text, asked = "", False
    for event in assistant.answer(ChatRequest(message=question), get_now()):
        if event.type in ("token", "replace", "error"):
            text = event.data["text"]
        elif event.type == "options":
            return "secenek", ", ".join(o.get("name") or o["label"] for o in event.data["options"])
        elif event.type == "result":
            text = str({k: v for k, v in event.data.items() if k in ("kind", "station", "route")})
        elif event.type == "done":
            asked = bool((event.data["context"] or {}).get("asked_slot"))
    return ("sor" if asked else "yok" if text in REFUSALS else "cevap"), text


def main() -> None:
    name = sys.argv[1] if len(sys.argv) > 1 else "gunluk_dil.json"
    questions = json.loads((Path(__file__).parent / name).read_text())
    db, model = Database(), SilentModel()
    model.writes = False
    db.open()
    model.warm_up()
    assistant = Assistant(db, model)
    seen: Counter[str] = Counter()
    right = 0
    for question, accepted in questions:
        got, text = outcome(assistant, question)
        seen[got] += 1
        # Seçenek sunmak da soru sormaktır, ama adı söylenmemiş bir durak önerilmişse yanlıştır.
        if got in accepted:
            right += 1
        else:
            print(f"    {question} | beklenen {'/'.join(accepted)} | {got}: {text[:90]}")
    print(f"{right}/{len(questions)} beklenen davranış; {dict(seen)}")
    db.close()
    model.close()


if __name__ == "__main__":
    main()
