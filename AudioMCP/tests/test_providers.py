"""All provider traffic mocked. Credentials and history isolated from user settings."""

import base64
import io
import json

import httpx
import numpy as np
import pytest
import soundfile as sf

from audio_mcp import audio_io
from audio_mcp import providers as api


@pytest.fixture
def local(monkeypatch, tmp_path):
    monkeypatch.setattr(api, "LOGS", tmp_path)
    monkeypatch.setattr(audio_io, "INPUTS", [tmp_path])
    monkeypatch.setenv(api.base.NETWORK, "1")
    monkeypatch.setenv("DASHSCOPE_WORKSPACE_ID", "ws-test")
    for adapter in api.ADAPTERS.values():
        monkeypatch.setenv(adapter.KEY, "fake-key")

    calls = []

    def respond(client, method, url, content, headers):
        calls.append((url, json.loads(content) if content else None))
        if "/models?" in url:
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "test/model",
                            "architecture": {
                                "input_modalities": ["audio"],
                                "output_modalities": ["text"],
                            },
                        },
                        {"id": "text", "architecture": {"input_modalities": ["text"]}},
                    ]
                },
            )
        if method == "GET":
            return httpx.Response(
                200, json={"supportedGenerationMethods": ["generateContent"]}
            )
        result = json.dumps({"events": ["tone"]})
        if url.endswith("generateContent"):
            return httpx.Response(
                200,
                json={
                    "modelVersion": "mock",
                    "usageMetadata": {"totalTokenCount": 17},
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {"parts": [{"text": result}]},
                        }
                    ],
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": result}}],
                "model": "mock",
                "usage": {"cost": 0.001, "total_tokens": 25},
            },
        )

    monkeypatch.setattr(httpx.Client, "request", respond)
    t = np.arange(24000) / 24000
    path = tmp_path / "synthetic.wav"
    sf.write(path, 0.25 * np.sin(2 * np.pi * t[:, None] * [440, 880]), 24000)
    return str(path), calls


def test_consent_and_status(local, monkeypatch):
    path, calls = local
    status = api.audio_provider_status()
    assert "fake-key" not in repr(status)
    assert not status["providers"]["gemini"]["live_audio_tested"]
    with pytest.raises(ValueError, match="authorization"):
        api.audio_listen(path, "listen")
    monkeypatch.delenv("GEMINI_API_KEY")
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        api.audio_listen(path, "listen", authorize_upload=True)
    monkeypatch.delenv(api.base.NETWORK)
    with pytest.raises(ValueError, match="disabled"):
        api.audio_listen(path, "listen", authorize_upload=True)
    with pytest.raises(ValueError, match="disabled"):
        api.audio_provider_status(refresh=True)
    assert not calls


def test_gemini(local):
    path, calls = local
    result = api.audio_listen(
        path, "listen", start=0.1, end=0.6, channel=1, authorize_upload=True
    )
    assert result["sent"]["channels"] == 1
    assert result["usage"]["totalTokenCount"] == 17
    assert result["measured_by_clip_and_channel"][0][0]["dominant_hz_first_2s"] == 880
    data = calls[1][1]["contents"][0]["parts"][0]["inlineData"]
    assert data["mimeType"] == "audio/wav"
    assert sf.info(io.BytesIO(base64.b64decode(data["data"]))).frames == 12000
    assert api.audio_provider_status()["providers"]["gemini"]["last_success_utc"]


def test_native_qwen_and_comparison(local):
    path, calls = local
    result = api.audio_ai_compare(
        [path, path], "compare", "qwen", authorize_upload=True
    )
    assert result["rms_delta_db_vs_first"] == [[0, 0]]
    assert result["perceptual"]["events"] == ["tone"]
    assert result["clips"][1]["from_sec"] == 1.25
    assert result["cost"] == 0.001
    url, payload = calls[0]
    assert url.startswith("https://ws-test.ap-southeast-1.maas.aliyuncs.com/")
    assert payload["use_multichannel"] is True
    assert payload["messages"][0]["content"][0]["input_audio"]["data"].startswith(
        "data:audio/wav;base64,"
    )
    api.audio_listen(path, "test", "qwen", channel=0, authorize_upload=True)
    assert not calls[1][1]["use_multichannel"]


def test_router(local, monkeypatch):
    path, calls = local
    with pytest.raises(ValueError, match="advertise"):
        api.audio_listen(path, "test", "openrouter", "text", authorize_upload=True)
    assert len(calls) == 1
    monkeypatch.setenv("TU154_OPENROUTER_ROUTE", "test-route")
    result = api.audio_listen(
        path, "test", "openrouter", "test/model", authorize_upload=True
    )
    payload = calls[-1][1]
    assert payload["provider"] == {
        "allow_fallbacks": False,
        "require_parameters": True,
        "only": ["test-route"],
    }
    assert "use_multichannel" not in payload
    assert result["sent"]["channels"] == 2
    assert "base64" not in repr(result)
    assert [
        r["dominant_hz_first_2s"] for r in result["measured_by_clip_and_channel"][0]
    ] == [440, 880]


@pytest.mark.parametrize("code", [401, 413, 429, 500, 200])
def test_failure_sanitized(local, monkeypatch, code):
    path, _ = local
    monkeypatch.setattr(
        httpx.Client,
        "request",
        lambda *a, **k: httpx.Response(code, json={"error": "fake-key"}),
    )
    with pytest.raises(ValueError) as err:
        api.audio_listen(path, "test", provider="qwen", authorize_upload=True)
    assert "fake-key" not in str(err.value)
    assert not api.audio_provider_status()["providers"]["qwen"]["live_audio_tested"]


def test_success_does_not_prove_stereo(local, monkeypatch):
    with pytest.raises(ValueError, match="billing approval"):
        api.audio_provider_status(probe_provider="qwen")
    result = api.audio_provider_status(probe_provider="qwen", authorize_probe=True)
    assert result["probe"]["stereo_evidence"] == "inconclusive"
    monkeypatch.setattr(api.secrets, "randbits", lambda n: 0)
    monkeypatch.setattr(
        api.qwen,
        "listen",
        lambda *a: ('{"hz":[[440,880],[880,440]]}', "mock", None, None),
    )
    result = api.audio_provider_status(probe_provider="qwen", authorize_probe=True)
    assert result["probe"]["stereo_evidence"] == "matched one blind probe"
    assert result["providers"]["qwen"]["verified_channel_behavior"] == "unverified"


def test_reflected_credential_is_never_returned(local, monkeypatch):
    path, _ = local
    monkeypatch.setattr(
        api.qwen, "listen", lambda *a: ('{"events":["fake-key"]}', "mock", None, None)
    )
    with pytest.raises(ValueError, match="sensitive") as err:
        api.audio_listen(path, "test", "qwen", authorize_upload=True)
    assert "fake-key" not in str(err.value)


def test_reject_oversized_submission_before_network(local, monkeypatch):
    path, calls = local
    monkeypatch.setattr(api, "MAX_VALUES", 100)
    with pytest.raises(ValueError, match="shorter excerpts"):
        api.audio_listen(path, "test", "gemini", authorize_upload=True)
    assert not calls
