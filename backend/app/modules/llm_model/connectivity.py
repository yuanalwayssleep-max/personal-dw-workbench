"""只对已保存的服务发起一次独立检测，不进入业务 Agent 用量统计。"""
import asyncio
import json
import socket
from ipaddress import ip_address
from time import monotonic

import httpx
from pydantic import SecretStr

TIMEOUT = 15
ERRORS = {
    401: 'API Key 无效或已过期',
    403: '当前账号无模型访问权限',
    404: '模型名称或接口地址不存在',
    429: '请求频率受限或额度不足',
}


def _public(address: str) -> bool:
    ip = ip_address(address)
    return (ip.is_global and not ip.is_multicast and not ip.is_reserved
            and not getattr(ip, 'ipv4_mapped', None) and not getattr(ip, 'sixtofour', None))


def normalize_url(value: str) -> str:
    try:
        url = httpx.URL(value)
    except (httpx.InvalidURL, ValueError):
        raise ValueError('请填写有效的模型服务地址') from None
    if (url.scheme != 'https' or not url.host or url.port == 0 or url.userinfo
            or any(ch in value for ch in ('?', '#', '\\', '@')) or '%' in url.host
            or any(ch.isspace() for ch in value) or len(str(url)) > 512):
        raise ValueError('请填写不含账号、查询参数和片段的 HTTPS 地址')
    host = url.host.rstrip('.')
    try:
        address = ip_address(host)
    except ValueError:
        if not host or host == 'localhost' or host.endswith('.localhost'):
            raise ValueError('不允许访问本机地址') from None
    else:
        if not _public(str(address)):
            raise ValueError('不允许访问非公网地址')
    return str(url).rstrip('/')


async def _request(base_url: str, model_name: str, key: SecretStr) -> str | None:
    url = httpx.URL(normalize_url(base_url) + '/chat/completions')
    host = url.raw_host.decode('ascii')
    answers = await asyncio.get_running_loop().getaddrinfo(host, url.port or 443, type=socket.SOCK_STREAM)
    addresses = [answer[4][0] for answer in answers]
    if not addresses or not all(_public(ip) for ip in addresses):
        return '模型地址解析到非公网地址，已阻止连接'

    # 固定已验证的 IP，保留原始 Host、TLS SNI 和证书校验，避免连接时二次解析。
    target = url.copy_with(host=addresses[0])
    headers = {'Host': url.netloc.decode('ascii'), 'Authorization': 'Bearer ' + key.get_secret_value(),
               'Accept-Encoding': 'identity'}
    payload = {'model': model_name, 'messages': [{'role': 'user', 'content': '请仅回复 OK'}], 'stream': False}
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=TIMEOUT) as client:
        async with client.stream('POST', target, headers=headers, json=payload,
                                 extensions={'sni_hostname': host}) as response:
            if response.is_redirect:
                return '模型服务返回重定向，已阻止跳转'
            if not response.is_success:
                return ERRORS.get(response.status_code, f'模型请求失败（HTTP {response.status_code}）')
            data = bytearray()
            async for chunk in response.aiter_raw():
                if len(data) + len(chunk) > 1024 * 1024:
                    return '模型响应过大'
                data.extend(chunk)
    try:
        content = json.loads(data)['choices'][0]['message']['content']
    except (ValueError, TypeError, KeyError, IndexError, RecursionError):
        return '模型响应格式无效'
    if not isinstance(content, str) or not content.strip():
        return '模型未返回有效回复'
    return None


async def probe(base_url: str, model_name: str, key: SecretStr) -> tuple[str | None, int]:
    started = monotonic()
    try:
        async with asyncio.timeout(TIMEOUT):
            error = await _request(base_url, model_name, key)
    except (TimeoutError, httpx.TimeoutException):
        error = '模型请求超时'
    except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError):
        error = '无法连接模型服务，请检查地址和网络'
    return error, round((monotonic() - started) * 1000)
