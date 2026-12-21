"""Gemini Developer API, inline PCM WAV. Model ID and generation method checked separately."""

from .base import request

KEY = "GEMINI_API_KEY"
ROOT = "https://generativelanguage.googleapis.com/v1beta/models"
MODELS = ("gemini-3.8-flash",)
CHANNELS = "Google combines channels to mono. Use local measurements for stereo."


def listen(key, model, audio, channels, prompt, tokens):
    if model not in MODELS:
        raise ValueError("Gemini ID outside reviewed audio model list.")
    headers = {"x-goog-api-key": key}
    url = f"{ROOT}/{model}"
    info = request(url, headers)
    if "generateContent" not in info.get("supportedGenerationMethods", ()):
        raise ValueError("Gemini generateContent unavailable for selected model.")
    body = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"inlineData": {"mimeType": "audio/wav", "data": audio}},
                    {"text": prompt},
                ],
            }
        ],
        "generationConfig": {
            "responseMimeType": "application/json",
            "maxOutputTokens": tokens,
        },
    }
    doc = request(url + ":generateContent", headers, body)
    candidate = doc["candidates"][0]
    if candidate.get("finishReason") != "STOP":
        raise ValueError("Gemini response incomplete. Check safety or token budget.")
    text = "".join(
        p.get("text", "") for p in candidate["content"]["parts"] if not p.get("thought")
    )
    return text, doc.get("modelVersion"), doc.get("usageMetadata"), "google"
