import json
import os
import sys
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from opentelemetry import trace
from opentelemetry.logs import LogRecord, SeverityNumber
from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ALWAYS_ON
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

OPERATIONAL_ROUTES = {"/healthz", "/readyz", "/metrics"}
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


class Telemetry:
    def __init__(self, service: str):
        self.service = service
        resource = Resource.create({"service.name": service})
        # Every trace is kept in the lab, whatever sampling flag a caller sends.
        self.tracer_provider = TracerProvider(resource=resource, sampler=ALWAYS_ON)
        self.logger_provider = LoggerProvider(resource=resource)
        if os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
            self.tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
            self.logger_provider.add_log_record_processor(
                BatchLogRecordProcessor(OTLPLogExporter())
            )
        self.logger = self.logger_provider.get_logger("http")

    def instrument(self, app: FastAPI) -> None:
        @app.get("/metrics", include_in_schema=False)
        async def metrics():
            return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

        app.add_middleware(RequestTelemetry, telemetry=self)
        FastAPIInstrumentor.instrument_app(
            app,
            tracer_provider=self.tracer_provider,
            excluded_urls="/healthz$,/readyz$,/metrics$",
            exclude_spans=["receive", "send"],
        )

    @asynccontextmanager
    async def lifespan(self, app: FastAPI):
        yield
        # Uvicorn re-raises the stop signal, which skips the SDK's atexit flush.
        self.tracer_provider.shutdown()
        self.logger_provider.shutdown()

    def log_request(self, method, route, status, duration, error_type) -> None:
        severity = SeverityNumber.ERROR if status >= 500 else SeverityNumber.INFO
        attributes = {
            "http.request.method": method,
            "http.route": route,
            "http.response.status_code": status,
            "duration_seconds": round(duration, 6),
        }
        if error_type:
            attributes["error.type"] = error_type
        now = time.time_ns()
        message = f"{method} {route} returned {status}"
        self.logger.emit(
            LogRecord(
                timestamp=now,
                observed_timestamp=now,
                severity_number=severity,
                severity_text=severity.name,
                body=message,
                attributes=attributes,
            )
        )
        span = trace.get_current_span().get_span_context()
        line = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now / 1e9)),
            "severity": severity.name,
            "service": self.service,
            "message": message,
            **attributes,
            "trace_id": trace.format_trace_id(span.trace_id),
            "span_id": trace.format_span_id(span.span_id),
        }
        print(json.dumps(line), file=sys.stdout, flush=True)


class RequestTelemetry:
    def __init__(self, app, telemetry: Telemetry):
        self.app = app
        self.telemetry = telemetry

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        # An exception that escapes the application is answered with a 500 further out.
        status = 500
        error_type = None
        start = time.perf_counter()

        async def record_status(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, record_status)
        except Exception as exc:
            error_type = type(exc).__name__
            raise
        finally:
            duration = time.perf_counter() - start
            # The template, never the raw path, which would create a series per SKU.
            route = getattr(scope.get("route"), "path", "unmatched")
            method = scope["method"] if scope["method"] in KNOWN_METHODS else "OTHER"
            labels = (self.telemetry.service, method, route, str(status))
            REQUESTS.labels(*labels).inc()
            DURATION.labels(*labels).observe(duration)
            if route not in OPERATIONAL_ROUTES:
                error_type = error_type or scope.get("state", {}).get("error_type")
                self.telemetry.log_request(method, route, status, duration, error_type)
