"""The live demo's web API. See app.py for the routes and the security rules."""
from .app import App, get_app, handle
from .config import Settings
from .errors import ApiError

MAX_BODY = Settings().max_body_bytes

__all__ = ["App", "ApiError", "MAX_BODY", "Settings", "get_app", "handle"]
