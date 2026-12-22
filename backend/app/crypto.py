"""敏感信息加解密（设备管理密码）。"""
from cryptography.fernet import Fernet, InvalidToken

from .db import get_setting, set_setting

PREFIX = "enc:v1:"


def _key(conn) -> bytes:
    saved = get_setting(conn, "asset_secret")
    if saved:
        return saved.encode()
    key = Fernet.generate_key().decode()
    set_setting(conn, "asset_secret", key)
    conn.commit()
    return key.encode()


def encrypt(conn, text: str) -> str:
    if not text:
        return ""
    token = Fernet(_key(conn)).encrypt(text.encode("utf-8")).decode()
    return PREFIX + token


def decrypt(conn, value: str) -> str:
    if not value:
        return ""
    if not value.startswith(PREFIX):
        return value
    try:
        return Fernet(_key(conn)).decrypt(value[len(PREFIX):].encode()).decode()
    except (InvalidToken, ValueError):
        return ""
