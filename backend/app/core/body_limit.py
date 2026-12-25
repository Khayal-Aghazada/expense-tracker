from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import GENERIC_MESSAGES, ERROR_CODES

MAX_JSON_BYTES = 1024 * 1024
UPLOAD_PREFIX = "/api/data/import"
TOO_LARGE = 413


class BodyTooLarge(Exception):
    pass


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, limit: int = MAX_JSON_BYTES):
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"].startswith(UPLOAD_PREFIX):
            await self.app(scope, receive, send)
            return
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and (not declared.isdigit() or int(declared) > self.limit):
            await self._reject(send)
            return
        received = 0
        exceeded = False
        rejected = False

        async def limited_receive() -> Message:
            nonlocal received, exceeded
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.limit:
                exceeded = True
                raise BodyTooLarge()
            return message

        async def tracking_send(message: Message) -> None:
            nonlocal rejected
            if not exceeded:
                await send(message)
            elif not rejected:
                rejected = True
                await self._reject(send)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except BodyTooLarge:
            pass
        if exceeded and not rejected:
            await self._reject(send)

    @staticmethod
    async def _reject(send: Send) -> None:
        body = f'{{"detail":"{GENERIC_MESSAGES[TOO_LARGE]}","code":"{ERROR_CODES[TOO_LARGE]}"}}'.encode()
        await send({"type": "http.response.start", "status": TOO_LARGE, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
