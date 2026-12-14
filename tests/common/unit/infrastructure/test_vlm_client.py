import base64
import json
import urllib.error
from typing import Literal

import cv2
import numpy as np
import pytest
from pydantic import BaseModel

from bglm.core.config import VlmConfig
from bglm.core.errors import VlmError
from bglm.infrastructure.vlm_client import MAX_WIDTH, OpenAiVlmClient, Send


class Answer(BaseModel):
    kind: Literal["a", "b"]


def reply(content: str) -> bytes:
    return json.dumps({"choices": [{"message": {"content": content}}]}).encode()


def image(width: int = 200, height: int = 100) -> np.ndarray:
    return np.zeros((height, width, 3), dtype=np.uint8)


def test_sends_the_image_and_returns_the_validated_answer() -> None:
    sent: list[tuple[str, dict, float]] = []

    def send(url: str, body: bytes, timeout_sec: float) -> bytes:
        sent.append((url, json.loads(body), timeout_sec))
        return reply('{"kind": "b"}')

    answer = OpenAiVlmClient(VlmConfig(), send).ask(image(2432, 1080), "どれ?", Answer)

    assert answer == Answer(kind="b")
    url, body, timeout_sec = sent[0]
    assert url == "http://127.0.0.1:11434/v1/chat/completions"
    assert timeout_sec == VlmConfig().timeout_sec
    assert body["model"] == VlmConfig().model
    picture, text = body["messages"][0]["content"]
    assert text["text"] == "どれ?"
    data = base64.b64decode(picture["image_url"]["url"].split(",", 1)[1])
    decoded = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    assert decoded is not None
    assert decoded.shape[:2] == (568, MAX_WIDTH)


def failing(error: Exception) -> Send:
    def send(url: str, body: bytes, timeout_sec: float) -> bytes:
        raise error

    return send


@pytest.mark.parametrize(
    "error", [urllib.error.URLError("接続できない"), TimeoutError(), ConnectionResetError()]
)
def test_connection_failures_become_vlm_error(error: Exception) -> None:
    with pytest.raises(VlmError):
        OpenAiVlmClient(VlmConfig(), failing(error)).ask(image(), "?", Answer)


@pytest.mark.parametrize(
    "raw",
    [
        b"not json",
        b"{}",
        b'{"choices": []}',
        b'{"choices": null}',
        reply("kind is a"),
        reply('{"kind": "c"}'),
    ],
)
def test_unexpected_responses_become_vlm_error(raw: bytes) -> None:
    client = OpenAiVlmClient(VlmConfig(), lambda url, body, timeout_sec: raw)

    with pytest.raises(VlmError):
        client.ask(image(), "?", Answer)


def test_adapter_is_not_supported() -> None:
    client = OpenAiVlmClient(VlmConfig(), failing(AssertionError("呼ばれてはいけない")))

    with pytest.raises(VlmError):
        client.ask(image(), "?", Answer, adapter="lora")
