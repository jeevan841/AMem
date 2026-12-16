import hashlib
from datetime import date, datetime, time, timezone

import streamlit as st

from agent import AgentError, advise
from memory import (
    MemoryServiceError,
    format_postmortem,
    reflect,
    remember,
)

def _format_warning(warning: dict) -> str:
    labels = ", ".join(f"[{label}]" for label in warning.get("labels", []))
    line = f"- **{warning.get('fix', 'Fix')}** ({labels})"
    root_cause = str(warning.get("root_cause") or "").strip()
    why = str(warning.get("why") or "").strip()

    if warning.get("different_root_cause"):
        detail = why or "Failed in a past incident."
        if "different root cause" not in detail.lower():
            prefix = "Failed for a different root cause"
            if root_cause:
                prefix += f": {root_cause}"
            detail = f"{prefix}. {detail}"
        line += f" — {detail}"
    elif why:
        line += f" — {why}"
    elif root_cause:
        line += f" — Failed in a past incident with root cause: {root_cause}"
    return line


st.set_page_config(page_title="Incident Memory Agent", layout="wide")
st.title("Incident Memory Agent")
st.caption(
    "An on-call assistant that remembers past incidents, including fixes that failed."
)

alert = st.text_area(
    "Alert or error log",
    key="alert_input",
    height=140,
    placeholder="Paste the alert or error log here...",
)

if st.button("Diagnose", type="primary"):
    alert_text = alert.strip()
    if not alert_text:
        st.error("Enter an alert or error log before diagnosing.")
    else:
        diagnosis = {
            "alert": alert_text,
            "off_answer": None,
            "off_error": None,
            "on_answer": None,
            "on_error": None,
            "on_warnings": [],
            "memories": [],
        }
        with st.spinner("Diagnosing without memory..."):
            try:
                diagnosis["off_answer"], _, _ = advise(alert_text, use_memory=False)
            except AgentError as exc:
                diagnosis["off_error"] = str(exc)
            except Exception as exc:
                diagnosis["off_error"] = f"Unexpected error: {exc}"

        with st.spinner("Recalling past incidents and diagnosing with memory..."):
            try:
                (
                    diagnosis["on_answer"],
                    diagnosis["memories"],
                    diagnosis["on_warnings"],
                ) = advise(alert_text, use_memory=True)
            except MemoryServiceError as exc:
                diagnosis["on_error"] = str(exc)
            except AgentError as exc:
                diagnosis["on_error"] = str(exc)
                diagnosis["memories"] = exc.memories
            except Exception as exc:
                diagnosis["on_error"] = f"Unexpected error: {exc}"

        st.session_state["diagnosis"] = diagnosis

diagnosis = st.session_state.get("diagnosis")
if diagnosis:
    st.caption("Same alert diagnosed with memory off (left) and memory on (right).")
    col_off, col_on = st.columns(2)

    with col_off:
        st.subheader("Memory off")
        if diagnosis.get("off_error"):
            st.error(diagnosis["off_error"])
        else:
            st.markdown(diagnosis.get("off_answer") or "")

    with col_on:
        st.subheader("Memory on")
        if diagnosis.get("on_error"):
            st.error(diagnosis["on_error"])
        else:
            warnings = diagnosis.get("on_warnings") or []
            if warnings:
                box = [
                    "**Do not repeat these fixes from similar past incidents:**",
                    "",
                ]
                box.extend(_format_warning(w) for w in warnings)
                st.error("\n".join(box))
            st.markdown(diagnosis.get("on_answer") or "")
        memories = diagnosis.get("memories") or []
        with st.expander(f"Memories used ({len(memories)})"):
            if memories:
                for i, memory in enumerate(memories, start=1):
                    st.write(f"- [M{i}] {memory}")
            else:
                st.write("No past incidents were recalled.")

st.divider()
st.subheader("Post-mortem")
st.caption(
    "Save what happened so future diagnoses learn from it, including fixes that did not work."
)

service = st.text_input("Service", placeholder="e.g. payments-api")
incident_date = st.date_input("Incident date", value=date.today())
cause = st.text_input("Root cause")
worked = st.text_input("Fix that worked")
failed = st.text_area(
    "Fixes that failed",
    height=80,
    placeholder="One per line, or separate with semicolons",
)

if st.button("Save to memory"):
    if not alert.strip() or not cause.strip():
        st.error("Enter an alert and a root cause before saving.")
    else:
        text = format_postmortem(
            service=service,
            date=incident_date.isoformat(),
            alert=alert.strip(),
            root_cause=cause.strip(),
            worked=worked,
            failed=failed,
        )
        document_id = (
            "postmortem-"
            + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        )
        timestamp = datetime.combine(incident_date, time.min, tzinfo=timezone.utc)
        with st.spinner("Saving post-mortem to memory..."):
            try:
                remember(
                    text,
                    document_id=document_id,
                    timestamp=timestamp,
                )
                st.success(
                    "Saved to memory. Diagnose the same alert again to see the answer change."
                )
            except MemoryServiceError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Could not save the post-mortem: {exc}")

st.divider()
with st.expander("What we've learned (Hindsight reflect)"):
    st.caption(
        "Ask Hindsight to summarize recurring root causes and fixes that did not work."
    )
    if st.button("Generate summary"):
        with st.spinner("Reflecting on past incidents..."):
            try:
                st.session_state["learned"] = reflect(
                    "What recurring root causes and fixes that did NOT work have we seen across incidents?"
                )
                st.session_state.pop("learned_error", None)
            except MemoryServiceError as exc:
                st.session_state["learned_error"] = str(exc)
                st.session_state.pop("learned", None)
            except Exception as exc:
                st.session_state["learned_error"] = (
                    f"Could not summarize past incidents: {exc}"
                )
                st.session_state.pop("learned", None)

    if st.session_state.get("learned_error"):
        st.error(st.session_state["learned_error"])
    if st.session_state.get("learned"):
        st.markdown(st.session_state["learned"])
