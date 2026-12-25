import logging
import traceback

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("app.errors")

GENERIC_MESSAGES = {
    400: "Bad request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not found",
    405: "Method not allowed",
    409: "Conflict",
    413: "Payload too large",
    422: "Invalid input",
    428: "Two-factor code required",
    429: "Too many requests",
    503: "Service busy, retry shortly",
}
ERROR_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    422: "invalid_input",
    428: "totp_required",
    429: "too_many_requests",
    503: "service_busy",
}
FALLBACK_CODE = "request_failed"
INTERNAL_ERROR_MESSAGE = "Internal server error"
INTERNAL_ERROR_CODE = "internal_error"


class NotFoundError(StarletteHTTPException):
    def __init__(self):
        super().__init__(status_code=404)


class ApiError(StarletteHTTPException):
    status = 400

    def __init__(self):
        super().__init__(status_code=self.status)


class BadRequestError(ApiError):
    status = 400


class UnauthorizedError(ApiError):
    status = 401


class ForbiddenError(ApiError):
    status = 403


class ConflictError(ApiError):
    status = 409


class UnprocessableError(ApiError):
    status = 422


class PayloadTooLargeError(ApiError):
    status = 413


class TotpRequiredError(ApiError):
    status = 428


class TooManyRequestsError(ApiError):
    status = 429


def _error_response(status_code: int, message: str, code: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse({"detail": message, "code": code}, status_code=status_code, headers=headers)


async def http_exception_handler(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    message = GENERIC_MESSAGES.get(exc.status_code, "Request failed")
    code = ERROR_CODES.get(exc.status_code, FALLBACK_CODE)
    return _error_response(exc.status_code, message, code, getattr(exc, "headers", None))


async def validation_exception_handler(_request: Request, _exc: RequestValidationError | ValidationError) -> JSONResponse:
    return _error_response(422, GENERIC_MESSAGES[422], ERROR_CODES[422])


async def out_of_range_handler(_request: Request, _exc: OverflowError) -> JSONResponse:
    return _error_response(404, GENERIC_MESSAGES[404], ERROR_CODES[404])


async def database_busy_handler(_request: Request, exc: OperationalError) -> JSONResponse:
    if "locked" not in str(exc.orig).lower():
        return await unhandled_exception_handler(_request, exc)
    return _error_response(503, GENERIC_MESSAGES[503], ERROR_CODES[503], {"Retry-After": "5"})


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    trace = "".join(traceback.format_tb(exc.__traceback__))
    logger.error("Unhandled %s on %s %s\n%s", type(exc).__name__, request.method, request.url.path, trace)
    return _error_response(500, INTERNAL_ERROR_MESSAGE, INTERNAL_ERROR_CODE)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(ValidationError, validation_exception_handler)
    app.add_exception_handler(OverflowError, out_of_range_handler)
    app.add_exception_handler(OperationalError, database_busy_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
