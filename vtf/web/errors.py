"""The one error type the web API raises on purpose."""
from __future__ import annotations


class ApiError(Exception):
    """A request the server refuses or cannot complete.

    The message is written for the visitor and is always safe to return: it
    never contains request data or secrets. It may quote a provider's own error
    text, with the caller's key scrubbed out. `status` is the HTTP status to send.
    """

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status
