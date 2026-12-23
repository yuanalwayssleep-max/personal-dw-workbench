import json
import re

import zstandard as zstd

from app.core.config import settings
from .sanitizer import sanitize

MAX_DECODE = 64 * 1024 * 1024


def unpack(data, compression="zstd", version=1):
    if version != 1 or compression != "zstd":
        raise ValueError("不支持的正文格式")
    if data is None:
        return None
    if not 0 <= zstd.frame_content_size(data) <= MAX_DECODE:
        raise ValueError("正文大小超限")
    return json.loads(zstd.ZstdDecompressor().decompress(data, max_output_size=MAX_DECODE))


def merge_stream(raw):
    result, choices, tools = {}, {}, {}
    done = False
    for line in raw.splitlines():
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if data == b"[DONE]":
            done = True
            break
        event = json.loads(data)
        for key in ("id", "model", "usage"):
            if event.get(key) is not None:
                result[key] = event[key]
        for part in event.get("choices", []):
            i = part.get("index", 0)
            choice = choices.setdefault(i, dict(index=i, message={}))
            msg = choice["message"]
            delta = part.get("delta") or {}
            if delta.get("role"):
                msg["role"] = delta["role"]
            if delta.get("content"):
                msg.setdefault("content", []).append(delta["content"])
            if part.get("finish_reason"):
                choice["finish_reason"] = part["finish_reason"]
            for call in delta.get("tool_calls") or []:
                j = call.get("index", 0)
                tool = tools.setdefault((i, j), dict(index=j, function={}))
                for key in ("type", "id"):
                    if call.get(key):
                        tool[key] = call[key]
                for key in ("name", "arguments"):
                    value = (call.get("function") or {}).get(key)
                    if value:
                        tool["function"].setdefault(key, []).append(value)
    for choice in choices.values():
        msg = choice["message"]
        if "content" in msg:
            msg["content"] = "".join(msg["content"])
    for (i, _), tool in tools.items():
        tool["function"] = {k: "".join(v) for k, v in tool["function"].items()}
        choices[i]["message"].setdefault("tool_calls", []).append(tool)
    result["choices"] = list(choices.values())
    return result, done


def encode(event, capture):
    blobs = [None, None]
    provider_id = None
    for side, raw in enumerate(capture.data):
        if not raw or capture.partial[side]:
            capture.partial[side] = True
            continue
        try:
            if side and capture.stream and not raw.lstrip().startswith(b"{"):
                value, done = merge_stream(raw)
                capture.partial[side] = not done
            else:
                value = json.loads(raw)
            if not isinstance(value, dict) or (side and "error" in value):
                raise ValueError()
            value = sanitize(value)
            if side and re.fullmatch(r"[\w.:-]{1,200}", str(value.get("id", ""))):
                provider_id = str(value["id"])
            payload = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
            if len(payload) > MAX_DECODE:
                raise ValueError()
            blobs[side] = zstd.ZstdCompressor(level=settings.model_log_compression_level).compress(payload)
        except (ValueError, TypeError, AttributeError, RecursionError):
            capture.partial[side] = True
    error = capture.error
    if event["status"] != "succeeded" and not error:
        error = f"HTTP {capture.http_status}" if event["status"] == "failed" else event["status"]
    return dict(request_id=event["request_id"], conversation_id=capture.conversation_id,
                input_content=blobs[0], output_content=blobs[1], provider_request_id=provider_id,
                input_size=capture.sizes[0], output_size=capture.sizes[1],
                compressed_size=sum(len(b) for b in blobs if b), input_truncated=capture.partial[0],
                output_truncated=capture.partial[1], http_status=capture.http_status,
                is_stream=capture.stream, error_message=error,
                created_by=event["user_id"], updated_by=event["user_id"])
