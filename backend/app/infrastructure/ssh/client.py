"""纳管服务器的 SSH 连接配置和单次密码登录测试。"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Protocol
import asyncio

import asyncssh

from pydantic import SecretStr

from app.core.config import settings
from app.shared.ssh import SshTestResult


class PasswordTarget(Protocol):
    host: str
    port: int
    username: str
    password: SecretStr

SSH_TIMEOUT = 30


def connect(host: str, port: int, username: str, *, known_hosts: Path | None,
            password: str | Callable[[], str] | None = None, private_key: str | None = None):
    """只启用指定的认证方式，保留主机密钥校验并禁用本机代理和配置回退。"""
    if (password is None) == (private_key is None):
        raise ValueError('SSH 连接需提供一种认证方式')
    use_key = private_key is not None
    return asyncssh.connect(
        host, port=port, username=username, connect_timeout=SSH_TIMEOUT,
        config=None, agent_path=None, known_hosts=str(known_hosts) if known_hosts else (),
        client_keys=[asyncssh.import_private_key(private_key)] if use_key else None,
        password=password, preferred_auth='publickey' if use_key else 'password',
        password_auth=not use_key, public_key_auth=use_key, kbdint_auth=False,
        host_based_auth=False, gss_auth=False, gss_kex=False,
    )


async def check_password(target: PasswordTarget) -> SshTestResult:
    password_requested = False

    def provide_password() -> str:
        nonlocal password_requested
        password_requested = True
        return target.password.get_secret_value()

    try:
        # 单一截止时间覆盖 DNS、TCP、SSH 握手和认证。禁用本机 SSH 配置、代理与密钥回退。
        async with asyncio.timeout(SSH_TIMEOUT):
            async with connect(
                target.host, target.port, target.username,
                password=provide_password, known_hosts=settings.ssh_known_hosts,
            ):
                # 允许匿名登录的主机可能直接完成握手，此时并没有验证密码。
                return SshTestResult(code='SUCCESS' if password_requested else 'AUTH_FAILED')
    except TimeoutError:
        return SshTestResult(code='TIMEOUT')
    except asyncssh.PermissionDenied:
        return SshTestResult(code='AUTH_FAILED')
    except asyncssh.HostKeyNotVerifiable:
        return SshTestResult(code='INTERNAL', reason='HOST_KEY_UNVERIFIED', message='SSH 主机密钥未通过校验')
    except (FileNotFoundError, PermissionError):
        return SshTestResult(code='INTERNAL')
    except (OSError, asyncssh.ConnectionLost):
        return SshTestResult(code='UNREACHABLE')
    except Exception:
        return SshTestResult(code='INTERNAL')
