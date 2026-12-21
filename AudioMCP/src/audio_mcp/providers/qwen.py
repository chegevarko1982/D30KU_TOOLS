"""Alibaba Cloud Model Studio workspace, Singapore, Chat Completions."""

import os
import re

from .base import chat

KEY = "DASHSCOPE_API_KEY"
MODELS = ("qwen3.8-omni-flash",)
CHANNELS = (
    "Native use_multichannel for stereo or FOA (WYZX only). Check with a blind probe."
)


def workspace():
    value = os.getenv("DASHSCOPE_WORKSPACE_ID", "")
    return value if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", value) else None


def listen(key, model, audio, channels, prompt, tokens):
    if model not in MODELS:
        raise ValueError("Qwen ID outside reviewed audio model list.")
    if not workspace():
        raise ValueError("Configure DASHSCOPE_WORKSPACE_ID for Singapore.")
    if channels not in (1, 2, 4):
        raise ValueError("Qwen supports mono, stereo or 4-channel FOA WYZX.")
    url = f"https://{workspace()}.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1/chat/completions"
    options = {
        "modalities": ["text"],
        "response_format": {"type": "json_object"},
        "reasoning_effort": "none",
        "use_multichannel": channels > 1,
    }
    return chat(
        url, key, model, "data:audio/wav;base64," + audio, prompt, tokens, options
    )
