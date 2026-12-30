"""Semt adıyla sorulan aktarmasız hat soruları.

    uv run python -m evals.areas             elle yazılmış 20 soru (semt.json)
    uv run python -m evals.areas 40 7        durak adlarından rastgele üretilen 40 soru (tohum 7)

Doğru sayılması için iki semt de doğru anlaşılmalı ve hat olup olmadığı, uygulamanınkinden
bağımsız bir sorguyla uyuşmalıdır. Semtin 500 metre yakınındaki duraklar da geçerlidir.
"Hangisi?" diye sorulan sorular ayrıca sayılır.
"""

import json
import logging
import random
import sys
from collections import Counter
from pathlib import Path

from app.assistant.llm import LanguageModel
from app.assistant.service import Assistant, ChatRequest
from app.db import Database
from app.main import get_now
from app.text import normalize

PATTERNS = (
    "{a} {b} nasıl giderim", "{a} {b} otobüs var mı", "{a} {b} hangi hat gider",
    "{a} {b} direkt giden var mı", "{a} {b} ne ile gidilir", "abi {a} {b} neyle gidicem",
)

_AREAS = """
SELECT split_part(name, ' ', 1) AS name FROM stations
WHERE name ~ '^[[:alpha:]]{4,} ' GROUP BY 1
HAVING count(*) >= 5 AND max(lat) - min(lat) < 0.08 AND max(lon) - min(lon) < 0.08
ORDER BY 1
"""

_EXISTS = """
SELECT EXISTS (
    SELECT 1 FROM stop_times a
    JOIN stop_times b ON b.trip_id = a.trip_id AND b.stop_sequence > a.stop_sequence
    WHERE a.stop_id IN (SELECT id FROM stops WHERE normalize_tr(name) ~ %(a)s)
      AND b.stop_id IN (SELECT id FROM stops WHERE normalize_tr(name) ~ %(b)s)) AS ok
"""

# Önerilen durak, adı semtle başlayan bir durağa en çok 500 metre uzakta mı?
_NEAR = """
SELECT EXISTS (
    SELECT 1 FROM stops p JOIN stops c ON normalize_tr(c.name) ~ %(area)s
    WHERE p.name = %(stop)s
      AND sqrt(power((p.lat - c.lat) * 111.3, 2) + power((p.lon - c.lon) * 87.2, 2)) <= 0.55) AS ok
"""


def ablative(name: str) -> str:
    return name + ("t" if name[-1] in "fstkçşhp" else "d") + _vowel(name) + "n"


def dative(name: str) -> str:
    if name[-1] in "aeıioöuü":
        return name + "y" + _vowel(name)
    return (name[:-1] + "ğ" if name[-1] == "k" else name) + _vowel(name)


def _vowel(name: str) -> str:
    last = [c for c in name.replace("I", "ı").replace("İ", "i").lower() if c in "aeıioöuü"][-1]
    return "a" if last in "aıou" else "e"


def generated(db: Database, count: int, seed: int) -> list[tuple[str, str, str]]:
    names = [row["name"] for row in db.fetch("semtler", _AREAS)]
    chosen = random.Random(seed)
    questions = []
    for _ in range(count):
        a, b = chosen.sample(names, 2)
        text = chosen.choice(PATTERNS).format(a=ablative(a), b=dative(b))
        questions.append((text, normalize(a), normalize(b)))
    return questions


def main() -> None:
    logging.disable(logging.INFO)
    db, llm = Database(), LanguageModel()
    db.open()
    if len(sys.argv) > 1:
        questions = generated(db, int(sys.argv[1]), int(sys.argv[2]))
    else:
        path = Path(__file__).parent / "semt.json"
        questions = json.loads(path.read_text(encoding="utf-8"))
    counts: Counter[str] = Counter()
    for question, origin, destination in questions:
        text, result, options = "", None, False
        for event in Assistant(db, llm).answer(ChatRequest(message=question), get_now()):
            if event.type in ("token", "replace", "error"):
                text = event.data["text"] if event.type != "token" else text + event.data["text"]
            result = event.data if event.type == "result" else result
            options = options or event.type == "options"
        pattern = {"a": rf"^{origin}\M", "b": rf"^{destination}\M"}
        there = db.fetch("karsilastirma", _EXISTS, pattern)[0]["ok"]
        if result and result["kind"] == "direct":
            said = [normalize(result[key] or "") for key in ("station", "destination")]
            stops = [(result["routes"][0][key], area) for key, area in zip(
                ("origin", "destination"), pattern.values(), strict=True)]
            near = all(
                stop is None or db.fetch("yakin", _NEAR, {"stop": stop, "area": area})[0]["ok"]
                for stop, area in stops
            )
            right = near and said == [origin, destination]
            outcome = "dogru" if right else "yanlis"
        elif text.startswith("Hayır") or (result and result["kind"] == "transfer"):
            # Aktarmalı yol da "aktarmasız hat yok" demektir.
            outcome = "yanlis" if there else "dogru"
        else:
            outcome = "sordu" if options else "yanlis"
        counts[outcome] += 1
        if outcome != "dogru":
            print(f"{outcome:7} {question} (hat var: {there})\n        {text[:140]}", flush=True)
    print(dict(counts))
    llm.close()
    db.close()


if __name__ == "__main__":
    main()
