"""Tick periodico das presencas (executado pelo timer systemd a cada 5 minutos)."""

from __future__ import annotations

import logging
import sys
from datetime import datetime, timezone

from appgenesis.db.session import SessionLocal
from appgenesis.services.attendance_jobs import run_attendance_tick

logger = logging.getLogger("attendance_tick")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with SessionLocal() as session:
        result = run_attendance_tick(session, now=datetime.now(timezone.utc))
        session.commit()
    logger.info("attendance_tick %s", " ".join(f"{k}={v}" for k, v in result.items()))
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
