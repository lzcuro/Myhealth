#!/usr/bin/env python3
"""개발용 LLM 서버: 에뮬레이터·기기의 시연 앱이 LLM 단계만 이 서버(GPU, PC 평가와 같은 모델)로 돌린다.

결정: docs/decisions/2026-11-30-emulator-qa-setup.md
- 앱이 만든 system/user 메시지를 받아 PC 평가와 같은 어댑터·생성 설정으로 생성하고 원문만 돌려준다.
  분석·프롬프트 조립·파싱·Grounding은 앱(Chaquopy) 안에서 한다.
- 합성 시연 시나리오만 받는다. 앱은 "개발 서버" 모드를 시연 데이터에서만 켠다(실데이터는 기기 밖으로 보내지 않는다).
- 127.0.0.1에만 연다. PC·에뮬레이터는 SSH 터널(ssh -L 8765:127.0.0.1:8765 서버), 기기는 그 위에 adb reverse로 닿는다.
- 요청·응답을 디스크에 남기지 않는다.

사용: CUDA_VISIBLE_DEVICES=6 .venv/bin/python scripts/serve_coaching_llm.py [--model gemma4-e4b-mobile-text] [--port 8765]
  GET  /health    {"model", "backend", "ready"}
  POST /generate  {"system": "...", "user": "..."} → {"text", "seconds", "prompt_tokens", "completion_tokens", "finish_reason"}
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from baymax.agent.adapters import get_adapter  # noqa: E402
from baymax.agent.backends import GenerationConfig, load_backend  # noqa: E402
from baymax.config import load_model_card  # noqa: E402

MAX_BODY = 200_000


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="gemma4-e4b-mobile-text")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--max-tokens", type=int, default=1536)
    a = p.parse_args()

    card = load_model_card(a.model)
    adapter = get_adapter(card["adapter"])
    gen = GenerationConfig(max_tokens=a.max_tokens, temperature=0.0, seed=0, stop=adapter.stop)
    lock = threading.Lock()  # GPU 하나에 생성 하나씩

    with load_backend(card, n_ctx=8192, n_threads=None, n_gpu_layers=0, seed=0) as backend:
        info = {"model": card["id"], "backend": card["backend"], "ready": True}
        print(f"ready: {info} on http://127.0.0.1:{a.port}", flush=True)

        class Handler(BaseHTTPRequestHandler):
            def _send(self, code: int, obj: dict) -> None:
                body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802
                self._send(200, info) if self.path == "/health" else self._send(404, {"error": "not found"})

            def do_POST(self) -> None:  # noqa: N802
                if self.path != "/generate":
                    return self._send(404, {"error": "not found"})
                n = int(self.headers.get("Content-Length", 0))
                if not 0 < n <= MAX_BODY:
                    return self._send(413, {"error": "body size"})
                try:
                    req = json.loads(self.rfile.read(n))
                    messages = [{"role": "system", "content": req["system"]}, {"role": "user", "content": req["user"]}]
                except (ValueError, KeyError):
                    return self._send(400, {"error": "need system, user"})
                prompt = adapter.render(messages, add_bos=not backend.adds_bos, thinking=False)
                t0 = time.time()
                with lock:
                    result = backend.generate(prompt, gen)
                g = result.to_dict()
                self._send(200, {"text": adapter.clean_output(result.text), "seconds": round(time.time() - t0, 2),
                                 "prompt_tokens": g.get("prompt_tokens"), "completion_tokens": g.get("completion_tokens"),
                                 "finish_reason": g.get("finish_reason")})
                print(f"generate: {g.get('prompt_tokens')}+{g.get('completion_tokens')} tokens "
                      f"{time.time() - t0:.1f}s", flush=True)

            def log_message(self, *args) -> None:  # 요청 내용을 남기지 않는다
                pass

        ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
