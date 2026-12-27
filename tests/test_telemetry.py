import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import api

ROUTE = "/api/stock/{sku}"


def requests_total(status, service="stock-api", route=ROUTE, method="GET"):
    labels = {"service": service, "method": method, "route": route, "status": status}
    return REGISTRY.get_sample_value("http_requests_total", labels) or 0


def refuse_connection(request):
    raise httpx.ConnectError("connection refused", request=request)


def time_out(request):
    raise httpx.ReadTimeout("timed out", request=request)


@pytest.mark.parametrize(
    ("handler", "outcome"),
    [(refuse_connection, "connection_error"), (time_out, "timeout")],
)
def test_dependency_failure_is_counted(handler, outcome):
    app = api.create_app(httpx.MockTransport(handler))
    labels = {"service": "stock-api", "dependency": "inventory", "outcome": outcome}
    before = requests_total("503")
    calls_before = REGISTRY.get_sample_value("dependency_requests_total", labels)

    with TestClient(app) as client:
        assert client.get("/api/stock/KB-1001").status_code == 503

    assert requests_total("503") == before + 1
    assert REGISTRY.get_sample_value("dependency_requests_total", labels) == calls_before + 1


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
