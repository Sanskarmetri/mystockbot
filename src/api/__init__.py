"""Read-only research API (no orders, no auth, no payments)."""
from src.api.app import app, create_app

__all__ = ["app", "create_app"]
