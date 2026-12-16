import os
import re
from datetime import datetime

from dotenv import load_dotenv
from hindsight_client import Hindsight

load_dotenv()

BANK = "incidents"


class MemoryServiceError(Exception):
    """Raised when saving to or reading from Hindsight memory fails."""


_client = None


def get_client():
    """Create the Hindsight client on first use."""
    global _client
    if _client is None:
        base_url = os.getenv("HINDSIGHT_URL")
        if not base_url:
            raise MemoryServiceError(
                "HINDSIGHT_URL is missing. Add it to .env and restart the app."
            )
        try:
            _client = Hindsight(
                base_url=base_url,
                api_key=os.getenv("HINDSIGHT_API_KEY") or None,
                timeout=30,
            )
        except Exception as exc:
            raise MemoryServiceError(
                f"Could not create the Hindsight client: {exc}"
            ) from exc
    return _client


def _clean(text) -> str:
    return str(text or "").strip().rstrip(".")


def _split_fixes(fixes) -> list[str]:
    if not fixes:
        return []
    if isinstance(fixes, str):
        parts = re.split(r"[\n;]+", fixes)
    else:
        parts = [str(fix) for fix in fixes]
    return [part.strip().rstrip(".") for part in parts if part and part.strip()]


def format_postmortem(
    service: str,
    date: str,
    alert: str,
    root_cause: str,
    worked: str = "",
    failed=None,
) -> str:
    """Turn a post-mortem into full sentences for Hindsight to remember."""
    service_name = _clean(service) or "unspecified"
    if not service_name.lower().endswith("service"):
        service_name = f"{service_name} service"

    sentences = [
        f"On {_clean(date)}, the {service_name} raised this alert: {_clean(alert)}."
    ]

    cause = _clean(root_cause)
    if cause:
        sentences.append(f"The root cause was: {cause}.")
    else:
        sentences.append("The root cause was not recorded.")

    fixed = worked
    if isinstance(fixed, (list, tuple)):
        fixed = "; ".join(_clean(item) for item in fixed if _clean(item))
    fixed = _clean(fixed)
    if fixed:
        sentences.append(f"The fix that worked was: {fixed}.")
    else:
        sentences.append("No working fix was identified.")

    failed_fixes = _split_fixes(failed)
    if failed_fixes:
        sentences.append(
            "The following fixes did NOT work: " + "; ".join(failed_fixes) + "."
        )
    else:
        sentences.append("No failed fixes were recorded.")

    return "\n".join(sentences)


def remember(
    text: str,
    document_id: str | None = None,
    timestamp: datetime | None = None,
):
    """Store a post-mortem in Hindsight, optionally with a stable id and date."""
    try:
        kwargs = {
            "bank_id": BANK,
            "content": text,
            "context": "incident post-mortem",
        }
        if document_id:
            kwargs["document_id"] = document_id
        if timestamp is not None:
            kwargs["timestamp"] = timestamp
        get_client().retain(**kwargs)
    except MemoryServiceError:
        raise
    except Exception as exc:
        raise MemoryServiceError(
            f"Could not save to Hindsight memory: {exc}"
        ) from exc


def recall(query: str) -> list[str]:
    """Return the text of memories relevant to the query."""
    try:
        response = get_client().recall(bank_id=BANK, query=query)
        results = getattr(response, "results", None) or []
        return [
            result.text
            for result in results
            if getattr(result, "text", None)
        ]
    except MemoryServiceError:
        raise
    except Exception as exc:
        raise MemoryServiceError(
            f"Could not recall memories from Hindsight: {exc}"
        ) from exc


def reflect(query: str) -> str:
    """Ask Hindsight to synthesize what it has learned across incidents."""
    try:
        response = get_client().reflect(bank_id=BANK, query=query, budget="low")
        text = str(getattr(response, "text", "") or "").strip()
        if not text:
            raise MemoryServiceError("Hindsight returned an empty summary.")
        return text
    except MemoryServiceError:
        raise
    except Exception as exc:
        raise MemoryServiceError(
            f"Could not reflect on Hindsight memory: {exc}"
        ) from exc
