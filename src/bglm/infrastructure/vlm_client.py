"""OpenAI 互換 API(Ollama など)でローカルの VLM を呼ぶ(docs/02「VlmClient」)。

接続先が自分の PC だけであることは、設定の読み込み時に `VlmConfig` が確かめる。
"""

import base64
import http.client
import json
import urllib.request
from collections.abc import Callable

import cv2
import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel

from bglm.core.config import VlmConfig
from bglm.core.errors import VlmError

MAX_WIDTH = 1280  # これより広い画像は縮小して渡す(2026-12-13 の測定と同じ条件)
MAX_TOKENS = 600  # 応答は短い JSON。止まらない生成を打ち切る(測定と同じ値)

Send = Callable[[str, bytes, float], bytes]


def http_post(url: str, body: bytes, timeout_sec: float) -> bytes:
    request = urllib.request.Request(url, body, {"Content-Type": "application/json"})
    # システムのプロキシを経由すると、画面の画像が自分の PC の外へ出るので使わない
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=timeout_sec) as response:
        data: bytes = response.read()
    return data


def _data_url(image: NDArray[np.uint8]) -> str:
    height, width = image.shape[:2]
    if width > MAX_WIDTH:
        size = (MAX_WIDTH, round(height * MAX_WIDTH / width))
        image = np.asarray(cv2.resize(image, size, interpolation=cv2.INTER_AREA), dtype=np.uint8)
    ok, buffer = cv2.imencode(".png", image)
    if not ok:
        raise VlmError("画像を PNG にできない")
    return "data:image/png;base64," + base64.b64encode(buffer.tobytes()).decode("ascii")


class OpenAiVlmClient:
    def __init__(self, config: VlmConfig, send: Send = http_post) -> None:
        self._config = config
        self._send = send

    def ask[T: BaseModel](
        self,
        image: NDArray[np.uint8],
        prompt: str,
        schema: type[T],
        adapter: str | None = None,
    ) -> T:
        if adapter is not None:
            raise VlmError(f"アダプタは未対応: {adapter!r}")
        body = {
            "model": self._config.model,
            "temperature": 0,
            "max_tokens": MAX_TOKENS,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()},
            },
            "messages": [
                {
                    "role": "user",
                    # 画像を指示文より前に置く。後ろに置くと回答が変わり、測定の条件とずれる
                    "content": [
                        {"type": "image_url", "image_url": {"url": _data_url(image)}},
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
        }
        url = self._config.base_url.rstrip("/") + "/chat/completions"
        try:
            raw = self._send(url, json.dumps(body).encode(), self._config.timeout_sec)
        except (OSError, http.client.HTTPException) as e:  # URLError、時間切れを含む
            raise VlmError(f"VLM を呼べない({url}): {e}") from e
        try:
            content = json.loads(raw)["choices"][0]["message"]["content"]
            return schema.model_validate_json(content)
        except (ValueError, KeyError, IndexError, TypeError) as e:  # ValidationError を含む
            raise VlmError(f"VLM の応答がスキーマに合わない: {e}") from e
