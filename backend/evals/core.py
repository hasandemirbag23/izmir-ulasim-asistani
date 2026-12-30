"""Şartnamedeki dört soru tipi, serbest söyleyişle: uv run python -m evals.core [dosya]

Her soruda çağrılan fonksiyon ile parametreler beklenenle karşılaştırılır.
"""

import json
import logging
import sys
from pathlib import Path

from app.assistant.service import Assistant, ChatRequest
from app.db import Database
from app.main import get_now
from app.text import normalize
from evals.pipeline import SilentModel


def main() -> None:
    logging.disable(logging.INFO)
    path = Path(__file__).parent / (sys.argv[1] if len(sys.argv) > 1 else "core.json")
    questions = json.loads(path.read_text(encoding="utf-8"))
    db, model = Database(), SilentModel()
    model.writes = False
    db.open()
    assistant, right = Assistant(db, model), 0
    for question, tool, expected in questions:
        text, call = "", {}
        for event in assistant.answer(ChatRequest(message=question), get_now()):
            if event.type in ("token", "replace", "error"):
                text = event.data["text"]
            elif event.type == "done":
                call = json.loads(json.dumps(event.data["context"] or {}, default=str))
        call = call.get("call") or {}
        got = {key: normalize(str(call.get(key) or "")) for key in expected}
        wanted = {key: normalize(str(value)) for key, value in expected.items()}
        ok = call.get("tool") == tool and all(got[k].startswith(wanted[k]) for k in wanted)
        right += ok
        if not ok:
            print(f"  X {question}\n      {call.get('tool')} {got} | {text[:110]}", flush=True)
    print(f"{right}/{len(questions)}")
    model.close()
    db.close()


if __name__ == "__main__":
    main()
