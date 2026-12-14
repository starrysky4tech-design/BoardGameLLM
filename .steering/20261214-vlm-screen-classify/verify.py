"""実装した経路(OpenAI 互換 API)で、測定と同じ 25 枚を分類する。

.venv\\Scripts\\python.exe .steering/20261214-vlm-screen-classify/verify.py
"""

import importlib.util
import time
from pathlib import Path

from bglm.application.diagnosis import classify_screen
from bglm.core.config import VlmConfig
from bglm.infrastructure.run_logger import read_png
from bglm.infrastructure.vlm_client import OpenAiVlmClient

BENCH = Path(__file__).parent.parent / "20261213-llm-vlm-measurement" / "bench.py"

spec = importlib.util.spec_from_file_location("bench", BENCH)
assert spec is not None and spec.loader is not None
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)

client = OpenAiVlmClient(VlmConfig())
hits = total = 0
for kind, paths in bench.SCREENS.items():
    for path in paths:
        start = time.perf_counter()
        got = classify_screen(client, read_png(path))
        hits, total = hits + (got == kind), total + 1
        print(path.name, kind, got, f"{time.perf_counter() - start:.1f}s", flush=True)
print(f"正解 {hits}/{total}")
