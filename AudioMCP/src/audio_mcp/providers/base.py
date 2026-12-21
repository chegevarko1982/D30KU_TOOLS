"""Small synchronous API transport. Never send provider errors to MCP clients."""

import json
import os

import httpx

NETWORK = "TU154_AUDIO_NETWORK"
MAX_BODY = 9_000_000


def enabled():
    return os.getenv(NETWORK) == "1"


def request(url, headers=None, body=None):
    if not enabled():
        raise ValueError(f"Network disabled. Set {NETWORK}=1 to opt in.")
    data = None
    if body is not None:
        data = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode()
        if len(data) > MAX_BODY:
            raise ValueError("Request exceeds 9 MB. Select a shorter interval.")
    try:
        # Fixed HTTPS endpoints only. No redirects, retries or implicit proxy credentials.
        with httpx.Client(
            timeout=httpx.Timeout(50, connect=8), trust_env=False
        ) as client:
            response = client.request(
                "GET" if data is None else "POST",
                url,
                content=data,
                headers={"Content-Type": "application/json", **(headers or {})},
            )
        if response.status_code != 200:
            hint = {
                401: "check key",
                403: "check access",
                413: "shorten clip",
                429: "quota or rate limit",
            }.get(response.status_code, "request rejected")
            raise ValueError(f"Provider HTTP {response.status_code} ({hint})")
        result = json.loads(response.content)
        if not isinstance(result, dict) or result.get("error"):
            raise ValueError("Provider returned an error or invalid response.")
        return result
    except (httpx.HTTPError, UnicodeError, json.JSONDecodeError):
        raise ValueError("Provider connection or response decoding failed.") from None


def chat(url, key, model, audio, prompt, tokens, options):
    body = {
        "model": model,
        "max_tokens": tokens,
        "stream": False,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "input_audio",
                        "input_audio": {"data": audio, "format": "wav"},
                    },
                    {"type": "text", "text": prompt},
                ],
            }
        ],
        **options,
    }
    doc = request(url, {"Authorization": f"Bearer {key}"}, body)
    choice = doc["choices"][0]
    if choice.get("finish_reason") not in ("stop", None) or choice.get("error"):
        raise ValueError(
            "Provider response blocked or incomplete. Check output token budget."
        )
    return (
        choice["message"]["content"],
        doc.get("model"),
        doc.get("usage"),
        doc.get("provider"),
    )
