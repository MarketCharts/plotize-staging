"""Bound bodies before multipart parsing, including chunked direct API calls."""

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from datareel.design_images import MAX_DESIGN_IMAGE_BYTES


class ImportBodyLimit:
    def __init__(self, app, maximum: int):
        self.app, self.maximum = app, maximum

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") not in ("POST", "PUT"):
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        maximum = self.maximum
        if scope["path"].endswith("/design-images"):
            maximum = min(maximum, MAX_DESIGN_IMAGE_BYTES + 64 * 1024)
        if scope["path"].rstrip("/") == "/v1/projects/from-template":
            maximum = min(maximum, 4096)
        declared = headers.get(b"content-length", b"")
        if declared and (
            len(declared) > 20 or not declared.isdigit() or int(declared) > maximum
        ):
            return await JSONResponse(
                {"detail": "The upload is too large."}, status_code=413
            )(scope, receive, send)
        count = 0

        async def bounded():
            nonlocal count
            message = await receive()
            count += len(message.get("body", b""))
            if count > maximum:
                raise HTTPException(status_code=413, detail="The upload is too large.")
            return message

        await self.app(scope, bounded, send)
