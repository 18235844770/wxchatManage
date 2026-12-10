from __future__ import annotations

import logging
import re
from pathlib import Path

from app.core.config import data_dir, get_settings

_SECRET_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE)


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        if "Bearer " in message or "session.token" in message:
            record.msg = _SECRET_RE.sub(r"\1[redacted]", message)
            record.args = ()
        return True


def configure_logging() -> logging.Logger:
    logger = logging.getLogger("group_insight")
    logger.setLevel(getattr(logging, get_settings().log_level.upper(), logging.INFO))
    logger.handlers.clear()
    logger.propagate = False
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    log_path = Path(data_dir()) / "app.log"
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    file_handler.addFilter(RedactFilter())
    stream = logging.StreamHandler()
    stream.setFormatter(formatter)
    stream.addFilter(RedactFilter())
    logger.addHandler(file_handler)
    logger.addHandler(stream)
    # Access logs include request URLs. Search text must not be written there.
    logging.getLogger("uvicorn.access").disabled = True
    for name in ("uvicorn", "uvicorn.error"):
        logging.getLogger(name).addFilter(RedactFilter())
    return logger


def get_logger() -> logging.Logger:
    return logging.getLogger("group_insight")
