import time

from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

KNOWN_METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}

LABELS = ("service", "method", "route", "status")
REQUESTS = Counter("http_requests", "Completed HTTP requests.", LABELS)
# 0.3 is the latency objective, so it must stay an exact bucket boundary.
DURATION = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds.",
    LABELS,
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 1.5, 2.5, 5.0),
)
DEPENDENCY_CALLS = Counter(
    "dependency_requests",
    "Calls to a dependency by outcome.",
    ("service", "dependency", "outcome"),
)


def start_series(service: str, route: str, statuses: tuple[int, ...]) -> None:
    """Create series at zero so that increase() sees the first request of each status."""
    for status in statuses:
        labels = (service, "GET", route, str(status))
        REQUESTS.labels(*labels)
        DURATION.labels(*labels)


def instrument(app: FastAPI, service: str) -> None:
    @app.get("/metrics", include_in_schema=False)
    async def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    app.add_middleware(RequestMetrics, service=service)


class RequestMetrics:
    def __init__(self, app, service: str):
        self.app = app
        self.service = service

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        # An exception that escapes the application is answered with a 500 further out.
        status = 500
        start = time.perf_counter()

        async def record_status(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, record_status)
        finally:
            # The template, never the raw path, which would create a series per SKU.
            route = getattr(scope.get("route"), "path", "unmatched")
            method = scope["method"] if scope["method"] in KNOWN_METHODS else "OTHER"
            labels = (self.service, method, route, str(status))
            REQUESTS.labels(*labels).inc()
            DURATION.labels(*labels).observe(time.perf_counter() - start)
