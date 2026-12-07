"""Deterministic provider-free worker used only by the dual-gateway regression."""

from __future__ import annotations

import os
import socket
import time

from hermes_cli import kanban_db as kb
from hermes_cli.kanban_db_connect import connect


def main() -> int:
    task_id = os.environ["HERMES_KANBAN_TASK"]
    profile = os.environ["HERMES_PROFILE"]
    run_id = int(os.environ["HERMES_KANBAN_RUN_ID"])
    # Docker assigns the hostname independently of Hermes-selected profile.
    gateway = socket.gethostname()
    if gateway != f"gateway-{profile}":
        raise RuntimeError(f"wrong gateway {gateway} for profile {profile}")

    # Let the native dispatcher persist the spawned PID before this fixture
    # performs the terminal transition; the real worker is also asynchronous.
    time.sleep(0.5)

    conn = connect()
    try:
        if profile == "developer":
            ok, reason = kb.request_review(
                conn,
                task_id,
                summary="provider-free fixture implementation complete",
                reviewer="reviewer",
                expected_run_id=run_id,
                with_reason=True,
            )
            if not ok:
                raise RuntimeError(f"developer handoff refused: {reason}")
            return 0

        if profile == "reviewer":
            ok = kb.complete_task(
                conn,
                task_id,
                result="provider-free fixture review approved",
                summary="review approved",
                expected_run_id=run_id,
                fire_lifecycle_hook=False,
            )
            if not ok:
                raise RuntimeError("review completion refused")
            return 0

        raise RuntimeError(f"unexpected fixture profile: {profile}")
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
