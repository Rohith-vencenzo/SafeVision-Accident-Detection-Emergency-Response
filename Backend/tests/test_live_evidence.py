import json
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.routers import alerts
from app.routers.incidents import safe_result


def test_live_review_proof_round_trip(tmp_path, monkeypatch):
    payload = dict(schema=alerts.SUPPORTED_SCHEMA, run_token="abcdefgh", source_path="clip",
                   source_sha256="a" * 64, confirmed_count=1, confirmed_at_seconds=.5, frame_index=5)
    assert alerts.LiveAlertRequest(**payload).confirmation_evidence is None
    proof = dict(observed_frames=6, supporting_frames=6, support_span_seconds=.5,
                 current_consecutive_support_frames=6, maximum_sample_gap_seconds=.1,
                 positive_ratio=1, window_start_seconds=0, window_end_seconds=.5, confirmed_at_seconds=.5)
    with pytest.raises(ValidationError):
        alerts.LiveAlertRequest(**payload, confirmation_evidence={**proof, "supporting_frames": 7})
    monkeypatch.setattr(alerts, "get_settings", lambda: SimpleNamespace(private_data_dir=tmp_path, detector_alert_token="test"))
    monkeypatch.setattr(alerts, "_owner_or_503", lambda db: SimpleNamespace(id=uuid4()))
    monkeypatch.setattr(alerts, "enqueue_incident_notifications", lambda db, incident: 0)
    db = MagicMock()
    db.scalar.return_value = None
    alerts.receive_alert(alerts.LiveAlertRequest(**payload, confirmation_evidence=proof), db, "test")
    result = safe_result(json.loads(next(tmp_path.rglob("result.json")).read_text()))
    assert result["incidents"][0]["confirmation_evidence"] == proof
    assert result["human_review_required"] and not result["emergency_action_authorized"]
