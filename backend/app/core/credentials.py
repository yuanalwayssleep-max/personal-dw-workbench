"""共享凭据加解密和 Git 日志脱敏。"""
from app.agent_engine.telemetry.logging import cleaner, redact

from cryptography.fernet import Fernet, InvalidToken


class CredentialError(Exception):
    pass


def encryption(config):
    key = config.code_dev_encryption_key
    if not key:
        raise CredentialError('请配置 CODE_DEV_ENCRYPTION_KEY 后使用加密凭据')
    try:
        return Fernet(key.get_secret_value().encode())
    except (ValueError, TypeError) as exc:
        raise CredentialError('CODE_DEV_ENCRYPTION_KEY 格式无效') from exc


def decrypt(config, value):
    if not value:
        return ''
    try:
        return encryption(config).decrypt(value.encode()).decode()
    except InvalidToken as exc:
        raise CredentialError('凭据无法解密，请核对部署密钥') from exc
