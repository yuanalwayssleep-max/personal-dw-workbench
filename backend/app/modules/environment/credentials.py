"""新密码只写密文列，历史明文仅在密文列为空时兼容读取。"""
from fastapi import HTTPException

from app.core.config import settings
from app.core.credentials import CredentialError, decrypt, encryption

PREFIX = "v1:"


def seal_password(value: str, config=settings) -> str:
    return PREFIX + encryption(config).encrypt(value.encode()).decode()


def open_password(ciphertext: str | None, legacy: str | None, config=settings) -> str:
    if ciphertext is None:
        return legacy or ""
    if legacy or not ciphertext.startswith(PREFIX) or not ciphertext[len(PREFIX):]:
        raise CredentialError("环境凭据格式冲突或版本不受支持")
    return decrypt(config, ciphertext[len(PREFIX):])


def password_for_storage(password):
    if not password:
        return None
    try:
        return seal_password(password.get_secret_value())
    except CredentialError:
        raise HTTPException(503, "无法保存密码，请检查环境凭据加密密钥") from None


def password_for_connection(ciphertext, legacy, config=settings):
    try:
        return open_password(ciphertext, legacy, config)
    except CredentialError:
        raise HTTPException(503, "无法读取环境凭据，请检查密码配置和加密密钥") from None
