"""Simple language helpers based on APP_LANGUAGE environment variable."""
import os


def get_language() -> str:
    value = os.getenv("APP_LANGUAGE", "zh").strip().lower()
    return value if value in {"zh", "en"} else "zh"


def t(zh: str, en: str) -> str:
    return zh if get_language() == "zh" else en
