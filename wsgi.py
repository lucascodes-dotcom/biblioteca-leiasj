"""Entrada do Gunicorn usada pelo Render."""
from backend.app import app

__all__ = ["app"]
