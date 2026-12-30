"""Asistana uçtan uca soru sorar: uv run python -m evals.chat "soru" "devam sorusu" ..."""

import json
import os
import sys
import urllib.request

URL = os.environ.get("API_URL", "http://localhost:8010")


def ask(message: str, context: dict | None = None, choice: int | None = None) -> dict:
    body = json.dumps({"message": message, "context": context, "choice": choice}).encode()
    request = urllib.request.Request(
        f"{URL}/api/chat", body, {"Content-Type": "application/json"}
    )
    out = {"text": "", "tool": None, "options": [], "replaced": False}
    with urllib.request.urlopen(request, timeout=300) as response:
        event = ""
        for raw in response:
            line = raw.decode().rstrip("\n")
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
                if event in ("token", "error"):
                    out["text"] += data["text"]
                elif event == "replace":
                    out |= {"rejected": out["text"], "text": data["text"], "replaced": True}
                elif event in ("tool", "result", "done"):
                    out[event] = data
                elif event == "options":
                    out["options"] = data["options"]
    return out


if __name__ == "__main__":
    context = None
    for question in sys.argv[1:]:
        answer = ask(question, context)
        context = answer["done"]["context"]
        print(f"\n> {question}\n  {answer['tool']}\n  {answer['text']}")
        for i, option in enumerate(answer["options"], 1):
            print(f"    {i}. {option.get('name') or option['label']} {option.get('routes', '')}")
        if answer["replaced"]:
            print("  (model cümlesi reddedildi)", answer["rejected"])
        print("  ", answer["done"]["timings"])
