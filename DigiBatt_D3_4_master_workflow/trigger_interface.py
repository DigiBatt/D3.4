"""Laboratory test-trigger handover.

Replace only ``submit_test_request`` when the cycler or BMGen integration is
ready. Keep the input JSON contract stable so the DoE and hardware work can be
developed and tested independently.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping


def submit_test_request(request: Mapping[str, Any]) -> dict[str, Any]:
    """Submit a validated request to the laboratory control layer.

    The default implementation does not communicate with hardware. This is a
    deliberate safety boundary. A production implementation should perform
    operator authorisation, channel availability checks, cell/protocol limit
    checks, idempotency handling and audit logging before it starts a test.
    """

    return {
        "request_id": request["request_id"],
        "accepted": False,
        "status": "not_connected",
        "received_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "message": "No laboratory adapter has been installed. The request was not executed.",
    }
