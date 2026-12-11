"""Check that the Claude API key in .env works (costs well under 1 cent).

Usage:
    .venv/bin/python src/check_api.py
"""

from pathlib import Path

import anthropic
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

try:
    r = anthropic.Anthropic().messages.create(
        model="claude-opus-5-5",
        max_tokens=1024,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": "Reply with just the word: ready"}],
    )
    text = "".join(b.text for b in r.content if b.type == "text").strip()
    u = r.usage
    cost = u.input_tokens * 4 / 1e6 + u.output_tokens * 20 / 1e6
    print(f"OK | {r.model} replied {text!r} | {u.input_tokens} in / "
          f"{u.output_tokens} out tokens | about ${cost:.5f}")
except anthropic.AuthenticationError:
    print("Key rejected (401): check the whole key was copied into .env")
except anthropic.PermissionDeniedError as e:
    print("Permission denied (403):", e.message)
except anthropic.BadRequestError as e:
    print("Bad request (400), often means no credits yet:", e.message)
except anthropic.APIStatusError as e:
    print(f"API error {e.status_code}:", e.message)
except anthropic.APIConnectionError as e:
    print("Could not connect to the API:", e)
