import json
import logging

from app.services.monitoring import JsonFormatter, Metrics
from app.worker import handle_event, metrics, parse_event


def test_parse_event_valid():
    assert parse_event('{"order_id": 1, "status": "filled"}') == {
        "order_id": 1,
        "status": "filled",
    }
    assert parse_event(b'{"order_id": 2}') == {"order_id": 2}


def test_parse_event_malformed():
    assert parse_event("not json") is None
    assert parse_event("[1, 2]") is None


def test_handle_event_counts_metrics():
    before = metrics.snapshot().get("riskdesk_worker_events_total", 0)
    handle_event({"order_id": 3, "status": "filled"})
    after = metrics.snapshot()
    assert after["riskdesk_worker_events_total"] == before + 1
    assert after["riskdesk_worker_events_filled_total"] >= 1


def test_metrics_prometheus_rendering():
    m = Metrics()
    m.increment("example_total", 2)
    rendered = m.render_prometheus()
    assert "# TYPE example_total counter" in rendered
    assert "example_total 2" in rendered


def test_json_formatter():
    record = logging.LogRecord(
        name="riskdesk.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="hello",
        args=(),
        exc_info=None,
    )
    payload = json.loads(JsonFormatter().format(record))
    assert payload["level"] == "INFO"
    assert payload["message"] == "hello"
    assert payload["logger"] == "riskdesk.test"
