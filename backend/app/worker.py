"""Optional standalone CLI runner for the 2-worker PostgreSQL queue.

Usage:
    python -m backend.app.worker
"""

from __future__ import annotations

import logging
import signal
import sys
import time

from backend.app.config import get_settings
from backend.app.db.migrate import apply_schema
from backend.app.services.job_handlers import register_default_handlers
from backend.app.services.job_queue import get_worker_pool


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    apply_schema()
    register_default_handlers()
    settings = get_settings()
    pool = get_worker_pool()
    pool.start()
    logging.info("Standalone worker pool active (concurrency=%d). Press Ctrl+C to stop.", settings.worker_concurrency)

    stop = False

    def _handle_sig(_sig: int, _frame: object) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)

    try:
        while not stop:
            time.sleep(0.5)
    finally:
        pool.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
