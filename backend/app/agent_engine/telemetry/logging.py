"""独立请求标识与日志脱敏，不读取宿主配置。"""
import base64
import logging
import re
from contextvars import ContextVar

request_id = ContextVar('request_id', default='-')


class RequestLogger(logging.LoggerAdapter):
    def process(self, msg, kwargs):
        rid = request_id.get()
        kwargs['extra'] = {**kwargs.get('extra', {}), 'request_id': rid}
        return f'request_id={rid} {msg}', kwargs


def get_logger(name: str) -> RequestLogger:
    return RequestLogger(logging.getLogger(name), {})


def redact(value, token=''):
    if token:
        for secret in (token, base64.b64encode(f'x-access-token:{token}'.encode()).decode()):
            value = value.replace(secret, '***')
    return re.sub(r'\b(?:gh[pousr]_[A-Za-z0-9_]+|github_pat_[A-Za-z0-9_]+)\b', '***', value)


def cleaner(*secrets):
    hidden = sorted({getattr(v, 'get_secret_value', lambda: v)() for v in secrets if v}, key=len, reverse=True)

    def clean(value):
        for secret in hidden:
            value = redact(value, secret)
        value = re.sub(r'(?i)\b([a-z][a-z0-9+.-]{0,30}://)[^\s/@]+@', r'\1***@', value)
        return re.sub(r'''(?i)(\b(?:password|passwd|api[_-]?key|access[_-]?token|authorization|secret|密码)["']?\s*[:=]\s*["']?)(?:bearer\s+)?[^\s"',;]+''',
                      r'\1***', redact(value)).replace('\x00', '�')
    return clean
