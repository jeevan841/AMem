import json
import os
import re
import time

from dotenv import load_dotenv
from groq import Groq

from memory import recall

load_dotenv()

MODEL = "openai/gpt-oss-120b"
TIMEOUT = 30.0

SYSTEM = """You are an on-call incident assistant. Respond with a single JSON object and nothing else.
Return JSON with this shape:
{
  "advice": "Markdown advice for the on-call engineer.",
  "do_not_repeat": [
    {
      "fix": "Name of a fix that failed in a past incident",
      "labels": ["M1"],
      "root_cause": "The past incident's root cause",
      "different_root_cause": false,
      "why": "Why the fix failed"
    }
  ]
}

Rules for "advice":
- Suggest next steps. If past incidents are given, cite them by their labels (for example [M1], [M2]),
  rank fixes that worked first, and explicitly warn against fixes that failed.
- Never invent past incidents. If no past incidents are given, say that no past
  incidents were provided and rely on general incident-response best practice.

Rules for "do_not_repeat":
- Include only fixes that actually failed in the provided past incidents and are relevant to this alert.
- Each item must cite at least one label from the provided past incidents, and every label must exist in
  the provided past incidents. Never invent labels.
- Group references to the same failed fix into one item and include all supporting labels.
- Set "different_root_cause" to true when the failed fix comes from an incident whose root cause differs
  from the likely root cause of the current alert. In that case "why" MUST explicitly say it failed for
  a different root cause and name that root cause.
- Return an empty "do_not_repeat" list when no past failed fix is relevant."""

PLAIN_SYSTEM = """You are an on-call incident assistant. Reply in plain Markdown text, not JSON.
Suggest next steps. If past incidents are given, cite them by their labels (for example [M1], [M2]),
rank fixes that worked first, and explicitly warn against fixes that failed.
Never invent past incidents. If no past incidents are given, say that no past
incidents were provided and rely on general incident-response best practice."""


class AgentError(Exception):
    """Raised when the LLM cannot produce a diagnosis."""

    def __init__(self, message: str, memories: list[str] | None = None):
        super().__init__(message)
        self.memories = memories or []


_llm = None


def get_llm():
    """Create the Groq client on first use."""
    global _llm
    if _llm is None:
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise AgentError(
                "GROQ_API_KEY is missing. Add it to .env and restart the app."
            )
        try:
            _llm = Groq(api_key=api_key, timeout=TIMEOUT, max_retries=0)
        except Exception as exc:
            raise AgentError(f"Could not create the Groq client: {exc}") from exc
    return _llm


def label_memories(memories: list[str]) -> str:
    """Label memories [M1], [M2], ... so the LLM can cite them."""
    if not memories:
        return "None"
    return "\n".join(
        f"[M{i}] {memory}" for i, memory in enumerate(memories, start=1)
    )


def _normalize_label(label) -> str:
    return str(label or "").strip().strip("[]").strip().upper()


def _clean_warnings(raw_items, memories: list[str]) -> list[dict]:
    """Keep only well-formed warnings that cite recalled memory labels."""
    valid_labels = {f"M{i}" for i in range(1, len(memories) + 1)}
    if not isinstance(raw_items, list):
        return []

    warnings = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        fix = str(item.get("fix") or "").strip()
        raw_labels = item.get("labels")
        if isinstance(raw_labels, str):
            raw_labels = [raw_labels]
        if not isinstance(raw_labels, list):
            continue

        labels = []
        for raw_label in raw_labels:
            label = _normalize_label(raw_label)
            if label and label not in labels:
                labels.append(label)

        # Drop the item if it has no fix, cites no labels, or cites any label
        # that was not recalled.
        if not fix or not labels:
            continue
        if any(label not in valid_labels for label in labels):
            continue

        warnings.append(
            {
                "fix": fix,
                "labels": labels,
                "root_cause": str(item.get("root_cause") or "").strip(),
                "different_root_cause": bool(item.get("different_root_cause")),
                "why": str(item.get("why") or "").strip(),
            }
        )
    return warnings


def parse_llm_response(content: str, memories: list[str]) -> tuple[str, list[dict]]:
    """Parse the LLM JSON into (advice, warnings); fall back to raw text if invalid."""
    raw = (content or "").strip()
    candidates = [raw]

    fenced = re.sub(
        r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE | re.DOTALL
    ).strip()
    if fenced != raw:
        candidates.insert(0, fenced)

    start, end = raw.find("{"), raw.rfind("}")
    if start != -1 and end > start:
        candidates.append(raw[start : end + 1])

    parsed = None
    for candidate in candidates:
        try:
            obj = json.loads(candidate)
        except (TypeError, ValueError):
            continue
        if isinstance(obj, dict):
            parsed = obj
            break

    if parsed is None:
        return raw, []

    advice = parsed.get("advice")
    if not isinstance(advice, str) or not advice.strip():
        return raw, []

    warnings = _clean_warnings(parsed.get("do_not_repeat", []), memories)
    return advice.strip(), warnings


def _response_content(response) -> str:
    choices = getattr(response, "choices", None) or []
    if not choices:
        return ""
    message = getattr(choices[0], "message", None)
    return (getattr(message, "content", None) or "").strip()


def _ask_llm(alert: str, memories: list[str]) -> tuple[str, bool]:
    """Return (content, is_json_mode). Falls back to one plain-text call."""
    llm = get_llm()
    user_message = (
        f"Past incidents:\n{label_memories(memories)}\n\n"
        f"Alert:\n{alert}"
    )
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": user_message},
    ]

    last_error = None
    for attempt in range(2):  # first JSON-mode call plus one retry
        try:
            response = llm.chat.completions.create(
                model=MODEL,
                messages=messages,
                temperature=0.2,
                response_format={"type": "json_object"},
            )
            content = _response_content(response)
            if content:
                return content, True
            last_error = AgentError("The LLM returned an empty response.")
        except Exception as exc:
            last_error = AgentError(f"The LLM request failed: {exc}")
        if attempt == 0:
            time.sleep(1)

    # Both JSON-mode attempts failed: try once more as plain text, with no
    # response_format and a plain-text system prompt.
    plain_messages = [
        {"role": "system", "content": PLAIN_SYSTEM},
        {"role": "user", "content": user_message},
    ]
    try:
        response = llm.chat.completions.create(
            model=MODEL,
            messages=plain_messages,
            temperature=0.2,
        )
        content = _response_content(response)
        if content:
            return content, False
        raise AgentError(
            f"{last_error} Plain-text fallback returned an empty response."
        )
    except AgentError:
        raise
    except Exception as exc:
        raise AgentError(
            f"{last_error} Plain-text fallback failed: {exc}"
        ) from exc


def advise(
    alert: str, use_memory: bool = True
) -> tuple[str, list[str], list[dict]]:
    """Return (advice, memories, warnings) for the alert."""
    memories = recall(alert) if use_memory else []
    try:
        content, is_json_mode = _ask_llm(alert, memories)
    except AgentError as exc:
        exc.memories = memories
        raise
    if is_json_mode:
        advice, warnings = parse_llm_response(content, memories)
    else:
        advice, warnings = content, []
    if not use_memory:
        warnings = []
    return advice, memories, warnings
