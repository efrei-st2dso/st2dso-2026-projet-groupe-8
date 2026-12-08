"""Tâche planifiée de purge des dossiers clôturés depuis plus de 30 jours."""
import json
import logging
from datetime import datetime, timezone

from portelune.storage import VaultStorage

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("portelune.purge")


def main() -> None:
    storage = VaultStorage()
    purged_ids = storage.purge_expired_dossiers()
    logger.info(
        json.dumps(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "service": "portelune-purge-worker",
                "event_type": "RETENTION_PURGE_RUN",
                "purged_count": len(purged_ids),
                "purged_dossiers": purged_ids,
            }
        )
    )


if __name__ == "__main__":
    main()
