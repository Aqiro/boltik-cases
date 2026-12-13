"""Кейсы с виртуальными призами, профиль /infouser, сайт и пополнение баланса владельцем."""
from .commands import setup
from .web import start as start_web

__all__ = ["setup", "start_web"]
