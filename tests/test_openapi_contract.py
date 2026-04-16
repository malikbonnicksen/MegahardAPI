import json
from pathlib import Path


def test_openapi_spec_includes_client_facing_routes():
    spec = json.loads(Path("openapi.json").read_text())
    paths = spec["paths"]

    assert "/health" in paths
    assert "/ready" in paths
    assert "/queue" in paths
    assert "/requests" in paths
    assert "/history" in paths
    assert "/search" in paths
    assert "/settings" in paths
    assert "/" in paths

    assert "get" in paths["/queue"]
    assert "post" in paths["/requests"]
    assert paths["/"]["get"]["deprecated"] is True
    assert paths["/"]["put"]["deprecated"] is True


def test_openapi_spec_documents_core_response_shapes():
    spec = json.loads(Path("openapi.json").read_text())
    schemas = spec["components"]["schemas"]

    health_required = set(schemas["HealthResponse"]["required"])
    queue_required = set(schemas["QueueResponse"]["required"])
    error_required = set(schemas["ErrorResponse"]["required"])
    ready_required = set(schemas["ReadyResponse"]["required"])
    not_ready_required = set(schemas["NotReadyResponse"]["required"])

    assert {"success", "service_status"} == health_required
    assert {"success", "playlist"} == queue_required
    assert {"success", "error"} == error_required
    assert {"success", "ready", "checks"} == ready_required
    assert {"success", "ready", "error", "checks"} == not_ready_required
