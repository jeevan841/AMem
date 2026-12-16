import os
import time

from dotenv import load_dotenv
from groq import Groq

from memory import recall

load_dotenv()

MODEL = "openai/gpt-oss-120b"
TIMEOUT = 30.0

SYSTEM = """You are an on-call incident assistant. Suggest next steps.
If past incidents are given, cite them by their labels (for example [M1], [M2]),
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


def _ask_llm(alert: str, memories: list[str]) -> str:
    llm = get_llm()
    messages = [
        {"role": "system", "content": SYSTEM},
        {
            "role": "user",
            "content": (
                f"Past incidents:\n{label_memories(memories)}\n\n"
                f"Alert:\n{alert}"
            ),
        },
    ]

    last_error = None
    for attempt in range(2):  # first call plus one retry
        try:
            response = llm.chat.completions.create(
                model=MODEL,
                messages=messages,
                temperature=0.2,
            )
            content = ""
            choices = getattr(response, "choices", None) or []
            if choices:
                message = getattr(choices[0], "message", None)
                content = (getattr(message, "content", None) or "").strip()
            if content:
                return content
            last_error = AgentError("The LLM returned an empty response.")
        except Exception as exc:
            last_error = AgentError(f"The LLM request failed: {exc}")
        if attempt == 0:
            time.sleep(1)
    raise last_error or AgentError("The LLM request failed.")


def advise(alert: str, use_memory: bool = True) -> tuple[str, list[str]]:
    """Return (answer, memories). Pulls relevant past incidents when use_memory is True."""
    memories = recall(alert) if use_memory else []
    try:
        answer = _ask_llm(alert, memories)
    except AgentError as exc:
        exc.memories = memories
        raise
    return answer, memories
