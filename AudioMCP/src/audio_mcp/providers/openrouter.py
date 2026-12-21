"""OpenRouter. Require positive modality evidence before every audio submission."""

import os

from .base import chat, request

KEY = "OPENROUTER_API_KEY"
ROOT = "https://openrouter.ai/api/v1"
MODELS = ("google/gemini-3.8-flash", "qwen/qwen3.8-omni-flash")
CHANNELS = (
    "Upstream channel preservation unverified. No use_multichannel forwarding assumed."
)


def catalog():
    rows = request(ROOT + "/models?input_modalities=audio")["data"]
    return {
        row["id"]: {
            "tools": "tools" in (row.get("supported_parameters") or []),
            "multichannel_flag": "use_multichannel"
            in (row.get("supported_parameters") or []),
        }
        for row in rows
        if "audio" in (row.get("architecture", {}).get("input_modalities") or [])
        and "text" in (row.get("architecture", {}).get("output_modalities") or [])
    }


def listen(key, model, audio, channels, prompt, tokens):
    if model not in catalog():
        raise ValueError(
            "OpenRouter model does not advertise audio input and text output."
        )
    routing = {"allow_fallbacks": False, "require_parameters": True}
    route = os.getenv("TU154_OPENROUTER_ROUTE")
    if route:
        routing["only"] = [route]
    return chat(
        ROOT + "/chat/completions",
        key,
        model,
        audio,
        prompt,
        tokens,
        {"provider": routing},
    )
