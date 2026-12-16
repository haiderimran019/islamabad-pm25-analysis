"""Minimal OpenAQ v3 client.

- Reads OPENAQ_API_KEY from the project's .env file.
- Never prints or logs the key; any error text is scrubbed before it is shown.
- Retries politely on rate limits (HTTP 429) and server errors (5xx).
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE_URL = "https://api.openaq.org"
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_api_key(env_path: Path = PROJECT_ROOT / ".env") -> str:
    for line in env_path.read_text().splitlines():
        if line.startswith("OPENAQ_API_KEY="):
            key = line.split("=", 1)[1].strip().strip('"').strip("'")
            if key:
                return key
    raise SystemExit("OPENAQ_API_KEY is empty or missing in .env")


class OpenAQClient:
    def __init__(self, api_key: str, pause_s: float = 1.1, max_retries: int = 5):
        self._key = api_key
        self.pause_s = pause_s          # wait between calls (OpenAQ allows ~60/min)
        self.max_retries = max_retries
        self.calls = 0

    def _scrub(self, text: str) -> str:
        return text.replace(self._key, "***")

    def get(self, path: str, params: dict | None = None) -> dict:
        query = urllib.parse.urlencode(params or {})
        url = f"{BASE_URL}{path}" + (f"?{query}" if query else "")
        for attempt in range(1, self.max_retries + 1):
            req = urllib.request.Request(
                url, headers={"X-API-Key": self._key, "Accept": "application/json"}
            )
            try:
                with urllib.request.urlopen(req, timeout=90) as resp:
                    body = resp.read().decode()
                self.calls += 1
                time.sleep(self.pause_s)
                return json.loads(body)
            except urllib.error.HTTPError as e:
                msg = self._scrub(e.read().decode(errors="replace"))[:300]
                if e.code == 429 or e.code >= 500:
                    wait = 60 if e.code == 429 else 5 * 3 ** (attempt - 1)
                    print(f"  HTTP {e.code} on attempt {attempt}; waiting {wait}s ({msg})")
                    time.sleep(wait)
                    continue
                raise RuntimeError(f"HTTP {e.code} for {path}: {msg}") from None
            except (urllib.error.URLError, TimeoutError) as e:
                wait = 5 * 3 ** (attempt - 1)
                print(f"  network error on attempt {attempt}: {self._scrub(str(e))}; waiting {wait}s")
                time.sleep(wait)
        raise RuntimeError(f"Gave up after {self.max_retries} attempts: {path}")
