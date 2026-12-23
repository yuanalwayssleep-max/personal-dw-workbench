"""模型正文只接受可解析结构，禁止原始响应回退。"""
import json
import re

from app.core.config import settings
from app.core.credentials import cleaner

_PRIVATE = re.compile(r"password|passwd|secret|apikey|token$|accesstoken|refreshtoken|authorization|cookie|privatekey|credential|密码|密钥|附件|attachment|imageurl|base64|reasoning|thinking|signature|headers", re.I)
_INLINE = re.compile(r"(?i)bearer\s+[^\s,\"]+|\bsk-[\w-]{8,}|data:[^,\s]+;base64,[\w+/=]+|-----BEGIN [^-]*PRIVATE KEY-----[\s\S]*?-----END [^-]*PRIVATE KEY-----")
_BLOB = re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{512,}={0,2}")


def sanitize(value):
    clean = cleaner(settings.deepseek_api_key, settings.custom_api_key, settings.github_access_token)

    def visit(item, depth=0):
        if depth > 40:
            return "***"
        if isinstance(item, dict):
            if item.get("type") in ("image_url", "input_image", "file", "thinking", "reasoning", "image"):
                return "***"
            return {clean(k): "***" if _PRIVATE.search(re.sub(r"[-_ ]", "", k))
                    else visit(v, depth + 1) for k, v in item.items()}
        if isinstance(item, list):
            return [visit(v, depth + 1) for v in item]
        if isinstance(item, str):
            if item.lstrip().startswith(("{", "[")):
                try:
                    return json.dumps(visit(json.loads(item), depth + 1), ensure_ascii=False)
                except ValueError:
                    if "附件" in item or _PRIVATE.search(item):
                        return "***"
            if "-----BEGIN" in item and "PRIVATE KEY" in item:
                return "***"
            return clean(_INLINE.sub("***", _BLOB.sub("***", item)))
        return item

    return visit(value)
