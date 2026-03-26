import time
import uuid
from datetime import UTC, datetime

from fastapi import Request
from starlette.responses import Response

REQUEST_ID_HEADER = "X-Request-Id"


def now_utc():
    return datetime.now(UTC)


async def observability_middleware(request: Request, call_next) -> Response:
    trace_id = request.headers.get(REQUEST_ID_HEADER) or uuid.uuid4().hex
    request.state.trace_id = trace_id

    # это для latency
    start = time.perf_counter()
    request.state.started_at = start

    # timestamp для тела ошибки
    request.state.request_ts = now_utc()

    response: Response = await call_next(request)

    # тут после
    duration_ms = int((time.perf_counter() - start) * 1000)

    response.headers[REQUEST_ID_HEADER] = trace_id
    response.headers["X-Response-Time-ms"] = str(duration_ms)

    return response
