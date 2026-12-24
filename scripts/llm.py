"""Minimal stdlib-only chat-completions client (OpenAI or Azure OpenAI), with retries and token accounting.

Configuration (environment variables):
  OpenAI or any OpenAI-compatible server:
    OPENAI_API_KEY      API key
    OPENAI_BASE_URL     default https://api.openai.com/v1
  Azure OpenAI (used when AZURE_OPENAI_ENDPOINT is set):
    AZURE_OPENAI_ENDPOINT   e.g. https://<resource>.openai.azure.com  (v1 API; `model` = deployment name)
    AZURE_OPENAI_API_KEY    optional; if unset, an Entra ID token is taken from `az account get-access-token`
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request

STATS = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0}
_stats_lock = threading.Lock()
_tok_lock = threading.Lock()
_tok: tuple[str, float] = ("", 0.0)


def _azure_token() -> str:
    global _tok
    with _tok_lock:
        if time.time() > _tok[1] - 300:
            az = shutil.which("az.cmd") or shutil.which("az")
            if not az:
                raise RuntimeError("AZURE_OPENAI_API_KEY is unset and the Azure CLI (az) was not found")
            out = subprocess.run([az, "account", "get-access-token", "--resource",
                                  "https://cognitiveservices.azure.com", "-o", "json"],
                                 capture_output=True, text=True, check=True).stdout
            data = json.loads(out)
            _tok = (data["accessToken"], float(data.get("expires_on") or time.time() + 3000))
        return _tok[0]


def _endpoint() -> tuple[str, dict]:
    az = os.environ.get("AZURE_OPENAI_ENDPOINT", "").rstrip("/")
    if az:
        key = os.environ.get("AZURE_OPENAI_API_KEY")
        auth = {"api-key": key} if key else {"Authorization": f"Bearer {_azure_token()}"}
        return f"{az}/openai/v1/chat/completions", auth
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("Set OPENAI_API_KEY (or AZURE_OPENAI_ENDPOINT); see README")
    base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    return f"{base}/chat/completions", {"Authorization": f"Bearer {key}"}


def chat(messages, *, model: str, tools=None, max_retries: int = 8, **kw) -> dict:
    body = {"model": model, "messages": messages, **kw}
    if tools:
        body["tools"] = tools
    data = json.dumps(body).encode()
    for attempt in range(max_retries):
        url, auth = _endpoint()
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **auth})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                resp = json.loads(r.read())
            u = resp.get("usage") or {}
            with _stats_lock:
                STATS["calls"] += 1
                STATS["prompt_tokens"] += u.get("prompt_tokens", 0)
                STATS["completion_tokens"] += u.get("completion_tokens", 0)
            return resp
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < max_retries - 1:
                time.sleep(float(e.headers.get("retry-after") or min(2 ** attempt, 60)))
                continue
            raise RuntimeError(f"chat {e.code}: {e.read()[:800]!r}") from e
        except (urllib.error.URLError, TimeoutError):
            if attempt < max_retries - 1:
                time.sleep(min(2 ** attempt, 60))
                continue
            raise
