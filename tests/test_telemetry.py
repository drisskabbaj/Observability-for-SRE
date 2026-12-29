import asyncio
import contextvars
import json
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from opentelemetry.logs import SeverityNumber
from opentelemetry.sdk.logs.export import InMemoryLogRecordExporter, SimpleLogRecordProcessor
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind, StatusCode
from prometheus_client import REGISTRY

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import api
import inventory
import webhook

TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
TRACEPARENT = {"traceparent": f"00-{TRACE_ID}-00f067aa0ba902b7-01"}
ROUTE = "/api/stock/{sku}"


def capture(app):
    spans, logs = InMemorySpanExporter(), InMemoryLogRecordExporter()
    observed = app.state.telemetry
    observed.tracer_provider.add_span_processor(SimpleSpanProcessor(spans))
    observed.logger_provider.add_log_record_processor(SimpleLogRecordProcessor(logs))
    return spans, logs


class SeparateProcess(httpx.ASGITransport):
    """Drop the caller's context, so only the HTTP headers can carry the trace."""

    async def handle_async_request(self, request):
        call = super().handle_async_request(request)
        return await asyncio.create_task(call, context=contextvars.Context())


def requests_total(status, service="stock-api", route=ROUTE, method="GET"):
    labels = {"service": service, "method": method, "route": route, "status": status}
    return REGISTRY.get_sample_value("http_requests_total", labels) or 0


def refuse_connection(request):
    raise httpx.ConnectError("connection refused", request=request)


def time_out(request):
    raise httpx.ReadTimeout("timed out", request=request)


def test_trace_context_crosses_the_service_boundary():
    backend = inventory.create_app()
    frontend = api.create_app(SeparateProcess(app=backend))
    api_spans, _ = capture(frontend)
    inventory_spans, _ = capture(backend)
    with TestClient(frontend) as client:
        assert client.get("/api/stock/KB-1001", headers=TRACEPARENT).status_code == 200
        found = api_spans.get_finished_spans()
        downstream = inventory_spans.get_finished_spans()

    assert sorted(s.kind.name for s in found) == ["CLIENT", "SERVER"]
    assert [s.kind for s in downstream] == [SpanKind.SERVER]
    assert {f"{s.context.trace_id:032x}" for s in (*found, *downstream)} == {TRACE_ID}
    client_span = next(s for s in found if s.kind is SpanKind.CLIENT)
    assert downstream[0].parent.span_id == client_span.context.span_id


@pytest.mark.parametrize(
    ("handler", "outcome", "error_type"),
    [
        (refuse_connection, "connection_error", "ConnectError"),
        (time_out, "timeout", "ReadTimeout"),
    ],
)
def test_dependency_failure_is_visible_in_every_signal(handler, outcome, error_type):
    app = api.create_app(httpx.MockTransport(handler))
    spans, logs = capture(app)
    labels = {"service": "stock-api", "dependency": "inventory", "outcome": outcome}
    before = requests_total("503")
    calls_before = REGISTRY.get_sample_value("dependency_requests_total", labels)

    with TestClient(app) as client:
        assert client.get("/api/stock/KB-1001").status_code == 503
        by_kind = {s.kind: s for s in spans.get_finished_spans()}
        (log,) = [entry.log_record for entry in logs.get_finished_logs()]

    server, call = by_kind[SpanKind.SERVER], by_kind[SpanKind.CLIENT]
    assert call.status.status_code is StatusCode.ERROR
    assert server.status.status_code is StatusCode.ERROR
    assert server.attributes["dependency.name"] == "inventory"
    assert server.attributes["dependency.outcome"] == outcome

    assert log.severity_number is SeverityNumber.ERROR
    assert log.trace_id == server.context.trace_id
    assert log.span_id == server.context.span_id
    assert log.attributes["http.route"] == ROUTE
    assert log.attributes["http.response.status_code"] == 503
    assert log.attributes["error.type"] == error_type
    assert log.attributes["duration_seconds"] >= 0

    assert requests_total("503") == before + 1
    assert REGISTRY.get_sample_value("dependency_requests_total", labels) == calls_before + 1


def test_stdout_log_is_json_without_the_raw_path_or_headers(capsys):
    app = api.create_app(httpx.MockTransport(refuse_connection))
    with TestClient(app) as client:
        client.get("/api/stock/KB-1001", headers={"Authorization": "Bearer secret-value"})
    output = capsys.readouterr().out
    entry = json.loads(output)
    assert entry["service"] == "stock-api"
    assert entry["severity"] == "ERROR"
    assert len(entry["trace_id"]) == 32 and int(entry["trace_id"], 16) != 0
    assert "secret-value" not in output
    assert "KB-1001" not in output


def test_health_checks_create_no_spans_or_logs():
    app = api.create_app(httpx.MockTransport(lambda request: httpx.Response(200)))
    spans, logs = capture(app)
    with TestClient(app) as client:
        for path in ("/healthz", "/readyz", "/metrics"):
            assert client.get(path).status_code == 200
        assert spans.get_finished_spans() == ()
        assert logs.get_finished_logs() == ()


def test_metric_labels_stay_bounded():
    app = api.create_app(httpx.MockTransport(lambda request: httpx.Response(404)))
    with TestClient(app) as client:
        client.get("/api/stock/RAW-SKU-1")
        client.get("/no/such/RAW-PATH")
        client.request("BREW", "/api/stock/KB-1001")
        text = client.get("/metrics").text
    assert "RAW-SKU-1" not in text
    assert "RAW-PATH" not in text
    assert "BREW" not in text
    assert requests_total("404", route="unmatched") >= 1


def test_histogram_has_the_objective_bucket_and_zeroed_series():
    app = api.create_app(httpx.MockTransport(lambda request: httpx.Response(404)))
    with TestClient(app) as client:
        text = client.get("/metrics").text
    buckets = [x for x in text.splitlines() if x.startswith("http_request_duration_seconds_bucket")]
    assert any('le="0.3"' in x and 'service="stock-api"' in x for x in buckets)
    for status in ("200", "503"):
        assert any(f'status="{status}"' in x and ROUTE in x for x in buckets)


def test_webhook_keeps_firing_and_resolved_notifications():
    alert = {
        "labels": {"alertname": "Example"},
        "annotations": {"summary": "Example"},
        "startsAt": "2026-01-01T00:00:00Z",
        "endsAt": "0001-01-01T00:00:00Z",
    }
    webhook.received.clear()
    with TestClient(webhook.app) as client:
        for status in ("firing", "resolved"):
            body = {"alerts": [{**alert, "status": status}]}
            assert client.post("/alerts", json=body).json() == {"accepted": 1}
        assert [a["status"] for a in client.get("/alerts").json()] == ["firing", "resolved"]
