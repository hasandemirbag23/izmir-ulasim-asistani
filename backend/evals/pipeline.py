"""Soruları asistanın gerçek akışından geçirir: model, ad eşleştirme ve veritabanı birlikte.

Kullanım: uv run python -m evals.pipeline questions_200.json [kaç soruda bir cevap da yazılsın]
Cevap yazdırılan sorularda modelin cümlesinin denetimden geçme oranı ve süreler de ölçülür.
"""

import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

from app.assistant.limits import REFUSALS
from app.assistant.llm import LanguageModel
from app.assistant.service import Assistant, ChatRequest
from app.db import Database
from app.main import get_now
from app.text import normalize
from evals.run import confidence

FIELDS = {"durak": "station", "baslangic": "station", "varis": "destination", "hat": "route"}


class SilentModel(LanguageModel):
    """Yalnızca soruyu anlama kısmı ölçülürken cevap yazdırılmaz."""

    writes = True

    def write_answer(self, facts: str):
        return super().write_answer(facts) if self.writes else iter(())


def run(assistant: Assistant, question: str) -> dict:
    """Belirsiz durak sorulursa ilk seçenek seçilerek sonuna kadar gidilir."""
    context, choice, asked, seen = None, None, False, {}
    for _ in range(4):
        out = {"text": "", "options": [], "replaced": False}
        for event in assistant.answer(
            ChatRequest(message=question, context=context, choice=choice), get_now()
        ):
            if event.type in ("token", "error"):
                out["text"] += event.data["text"]
            elif event.type == "replace":
                out |= {"rejected": out["text"], "text": event.data["text"], "replaced": True}
            elif event.type == "options":
                out["options"] = event.data["options"]
            else:
                out[event.type] = event.data
        seen = {**seen, **out}
        if not out["options"]:
            break
        asked, context, choice = True, out["done"]["context"], out["options"][0]["id"]
    return seen | {"asked": asked}


def is_right(out: dict, tool: str, expected: dict) -> bool:
    if tool == "kapsam_disi":
        return out["text"] in REFUSALS
    call = (out["done"]["context"] or {}).get("call") or {}
    if call.get("tool") != tool:
        return False
    for key, value in expected.items():
        if key == "dakika":
            if call["minutes"] != value:
                return False
        elif normalize(call.get(FIELDS[key]) or "") != normalize(str(value)):
            return False
    return "hat" in expected or not (tool == "yaklasan_seferler" and call.get("route"))


def main() -> None:
    questions = json.loads((Path(__file__).parent / sys.argv[1]).read_text())
    write_every = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    db, model = Database(), SilentModel()
    db.open()
    model.warm_up()
    assistant = Assistant(db, model)
    right: Counter[str] = Counter()
    total: Counter[str] = Counter()
    asked = written = rejected = 0
    select, first, whole, database = [], [], [], []
    for i, (question, tool, expected) in enumerate(questions):
        model.writes = bool(write_every) and i % write_every == 0
        out = run(assistant, question)
        timings = out["done"]["timings"]
        ok = is_right(out, tool, expected)
        total[tool] += 1
        right[tool] += ok
        asked += out["asked"]
        if not ok:
            print(f"    {question}\n      -> {out.get('tool')} | {out['text'][:90]}")
        if "select_tool_ms" in timings:
            select.append(timings["select_tool_ms"])
        database.append(timings["db_ms"])
        if model.writes and "result" in out:
            written += 1
            rejected += out["replaced"]
            if "first_token_ms" in timings:
                first.append(timings["first_token_ms"])
            whole.append(timings["total_ms"])
            if out["replaced"]:
                print(f"    [reddedildi] {out['rejected'][-90:]}")
    n, r = sum(total.values()), sum(right.values())
    print(f"{model.name}: {r}/{n} doğru ({confidence(r, n)}), {asked} soruda hangi durak soruldu")
    print("  tiplere göre:", {tool: f"{right[tool]}/{total[tool]}" for tool in total})
    print(f"  soruyu anlama medyan {statistics.median(select):.0f} ms, "
          f"veritabanı medyan {statistics.median(database):.1f} ms, "
          f"en yavaş {max(database):.0f} ms")
    if written:
        print(f"  yazılan cevap {written}, denetimin reddettiği {rejected}; "
              f"ilk sözcük medyan {statistics.median(first):.0f} ms, "
              f"toplam medyan {statistics.median(whole):.0f} ms")
    db.close()
    model.close()


if __name__ == "__main__":
    started = time.time()
    main()
    print(f"  ({time.time() - started:.0f} sn)")
