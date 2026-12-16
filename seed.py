import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from memory import MemoryServiceError, format_postmortem, remember

DATA_FILE = Path(__file__).resolve().parent / "data" / "incidents.json"


def load_incidents(path: Path = DATA_FILE) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        incidents = json.load(f)
    if not isinstance(incidents, list):
        raise ValueError("data/incidents.json must contain a list of incidents")
    return incidents


def parse_timestamp(date_str: str) -> datetime:
    timestamp = datetime.fromisoformat(date_str)
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return timestamp


def incident_document_id(incident: dict) -> str:
    """Build a stable document id so rerunning the seed does not duplicate incidents."""
    parts = [
        str(incident.get(field, ""))
        for field in ("date", "service", "alert", "root_cause", "worked")
    ]
    failed = incident.get("failed", [])
    if isinstance(failed, (list, tuple)):
        parts.extend(str(fix) for fix in failed)
    else:
        parts.append(str(failed))
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:16]
    return f"incident-{incident.get('date', 'unknown')}-{digest}"


def seed() -> int:
    incidents = load_incidents()
    saved = 0
    failed = 0

    for incident in incidents:
        document_id = incident_document_id(incident)
        text = format_postmortem(
            service=incident.get("service", ""),
            date=incident["date"],
            alert=incident["alert"],
            root_cause=incident["root_cause"],
            worked=incident.get("worked", ""),
            failed=incident.get("failed", []),
        )
        try:
            remember(
                text,
                document_id=document_id,
                timestamp=parse_timestamp(incident["date"]),
            )
        except MemoryServiceError as exc:
            failed += 1
            print(f"Failed {document_id}: {exc}")
            continue
        except Exception as exc:
            failed += 1
            print(f"Failed {document_id}: unexpected error: {exc}")
            continue
        saved += 1
        print(f"Saved {document_id}")

    print(f"Done: {saved} saved, {failed} failed, {len(incidents)} total.")
    return saved


if __name__ == "__main__":
    seed()
