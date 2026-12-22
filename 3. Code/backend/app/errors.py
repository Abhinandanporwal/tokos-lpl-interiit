"""One error envelope, machine-readable.

The frontend owns every sentence a user reads (types.ts: `Reason {code, params}`
-- "the engine emits reason codes, the frontend owns the sentence"). So an error
here carries a stable `code` and structured `params`; `message` is for the
developer reading a network tab, not for the screen.

This is also where an engine's own error vocabulary stops. The fast engine
answers refusals with HTTP 200 and `status: "error"`; optengine exits 1 with a
traceback containing its own filenames. Neither shape reaches the browser.
"""

from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse


class ApiError(Exception):
    """A failure we can name. Anything unnamed is a 500 and a log line."""

    def __init__(
        self,
        code: str,
        message: str,
        status: int = 400,
        params: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.params = params or {}

    def body(self) -> dict:
        return {"error": {"code": self.code, "message": self.message, "params": self.params}}


# Codes the frontend may branch on. Keep this list short and stable: every
# entry is a promise, and a replacement engine must map its own failures onto
# these rather than inventing new ones.
BAD_INPUT = "bad_input"              # the request did not parse or validate
SCHEMA_INVALID = "schema_invalid"    # built a document the engine's schema refused
ENGINE_REFUSED = "engine_refused"    # the engine ran and declined, with a reason
ENGINE_FAILED = "engine_failed"      # the engine crashed or died
ENGINE_MISSING = "engine_missing"    # not installed / not configured on this machine
NOT_FOUND = "not_found"
RUN_FAILED = "run_failed"
NOT_COMPLETE = "run_not_complete"   # asked for results before there are any


def install(app) -> None:
    @app.exception_handler(ApiError)
    async def _handle(_: Request, e: ApiError):
        return JSONResponse(status_code=e.status, content=e.body())
