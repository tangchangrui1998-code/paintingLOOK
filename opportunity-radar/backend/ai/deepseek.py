"""Factual first pass over Chat Completions using a pinned local profile.

https://api-docs.deepseek.com/zh-cn/guides/json_mode/
https://api-docs.deepseek.com/zh-cn/guides/thinking_mode/
"""

import http.client
import json
import socket
import time
from contextlib import closing
from urllib.parse import urlsplit

from .. import config
from ..config import DEFAULT_MODEL
from ..common import ROOT
from .policy import AnalysisError, SYSTEM, parse_object, public_fields, validate_output

_TIMEOUT = 30
_MAX_BYTES = 65536


def configured(root=ROOT):
    return config.load_provider(root).configured


def _post(body, provider):
    # HTTPSConnection neither follows redirects nor forwards the bearer token to
    # an endpoint supplied by a source, a browser request or a model response.
    endpoint = urlsplit(provider.base_url)
    if endpoint.scheme != "https" or not provider.configured:
        raise AnalysisError("not_configured", stop_batch=True)
    try:
        with closing(http.client.HTTPSConnection(endpoint.netloc, timeout=_TIMEOUT)) as conn:
            conn.request("POST", endpoint.path.rstrip("/") + "/chat/completions", body=body, headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + provider.key,
            })
            with conn.getresponse() as response:
                status = response.status
                if status != 200:
                    # Avoid consuming provider error bodies. They may echo input.
                    return status, response.getheader("Retry-After"), b""
                return status, None, response.read(_MAX_BYTES + 1)
    except (TimeoutError, socket.timeout):
        raise AnalysisError("timeout", stop_batch=True) from None
    except (http.client.HTTPException, OSError):
        raise AnalysisError("network_error", stop_batch=True) from None


def _complete(raw, fields):
    if len(raw) > _MAX_BYTES:
        raise AnalysisError("response_too_large")
    choices = parse_object(raw).get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        raise AnalysisError("invalid_response")
    choice = choices[0]
    if choice.get("finish_reason") != "stop":
        raise AnalysisError("incomplete_output")
    message = choice.get("message")
    if not isinstance(message, dict) or message.get("tool_calls"):
        raise AnalysisError("invalid_response")
    return validate_output(message.get("content"), fields)


def analyze(item, *, provider=None, attempts=2):
    """Return validated descriptive fields. At most two attempts per observation."""
    fields = public_fields(item)
    provider = provider or config.load_provider()
    if not provider.configured:
        raise AnalysisError("not_configured", stop_batch=True)
    key = provider.key
    if not key.isascii() or not key.isprintable() or any(c.isspace() for c in key):
        raise AnalysisError("invalid_key", stop_batch=True)
    public_text = json.dumps(fields, ensure_ascii=False)
    if key in public_text:
        raise AnalysisError("sensitive_input")
    request = {
        "model": provider.model,
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": public_text}],
        "max_tokens": 1024,
        "stream": False,
    }
    if provider.provider == "official":
        request.update(thinking={"type": "disabled"}, response_format={"type": "json_object"})
    body = json.dumps(request, ensure_ascii=False).encode("utf-8")

    for attempt in range(2 if attempts == 2 else 1):
        delay = 1
        try:
            status, retry_after, raw = _post(body, provider)
            if status == 200:
                if key.encode() in raw:
                    raise AnalysisError("invalid_output")
                return _complete(raw, fields)
            if status in (401, 403):
                raise AnalysisError("authentication_failed", stop_batch=True)
            if status == 402:
                raise AnalysisError("insufficient_balance", stop_batch=True)
            if status not in (408, 429, 500, 502, 503, 504):
                raise AnalysisError("request_rejected", stop_batch=True)
            code = "rate_limited" if status == 429 else "service_unavailable"
            if retry_after:
                if retry_after not in ("0", "1", "2", "3", "4", "5"):
                    # Defer longer or non-numeric Retry-After to the scheduler.
                    raise AnalysisError("retry_later", stop_batch=True)
                delay = max(1, int(retry_after))
            raise AnalysisError(code, stop_batch=True)
        except AnalysisError as exc:
            if attempts != 2 or attempt or exc.code not in {
                "empty_output", "network_error", "timeout", "rate_limited", "service_unavailable"
            }:
                raise
            time.sleep(delay)
