"""Envía los tickets de ejemplo a un webhook de Make o directamente a la API.

Uso:
    python -m scripts.send_samples https://hook.us1.make.com/xxxx
    python -m scripts.send_samples http://localhost:8000/api/tickets --api-key TU_API_KEY
"""
import argparse
import json
from pathlib import Path

import httpx

SAMPLES = Path(__file__).resolve().parent.parent / "make" / "ejemplos" / "tickets-prueba.json"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--file", default=str(SAMPLES))
    args = parser.parse_args()

    headers = {"X-API-Key": args.api_key} if args.api_key else {}
    tickets = json.loads(Path(args.file).read_text(encoding="utf-8"))
    with httpx.Client(timeout=20) as client:
        for t in tickets:
            r = client.post(args.url, json=t, headers=headers)
            try:
                data = r.json()
                summary = f"{data.get('code', '')} {data.get('priority', '')} · {data.get('category', '')}"
            except ValueError:
                summary = r.text[:60]
            print(f"[{r.status_code}] {t['subject']:<32} {summary}")


if __name__ == "__main__":
    main()
