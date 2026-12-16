import hashlib
import html
import os
import re
from datetime import date, datetime, time, timezone

import streamlit as st

import auth
from agent import AgentError, advise
from memory import (
    MemoryServiceError,
    format_postmortem,
    reflect,
    remember,
)

SAMPLE_ALERT = "payments-api: p99 latency > 2s and 502 rate 8% on /charge"

st.set_page_config(
    page_title="Incident Memory Agent",
    layout="wide",
    initial_sidebar_state="expanded",
)

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Hanken+Grotesk:wght@400;500;600;700&display=swap');

:root {
  --am-line: rgba(128, 128, 128, .30);
  --am-blue: #4c7fe0;
  --am-red: #cf4a43;
  --am-amber: #b0770f;
  --am-mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}

.stApp, .stApp p, .stApp label, .stApp li, .stApp input, .stApp textarea,
.stApp button, .stApp h1, .stApp h2, .stApp h3, .stApp summary {
  font-family: 'Hanken Grotesk', system-ui, -apple-system, 'Segoe UI', sans-serif;
}
.stApp textarea[aria-label="Alert or error log"] {
  font-family: var(--am-mono);
  font-size: 13.5px;
  line-height: 1.5;
}

#MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"] { display: none; }
header[data-testid="stHeader"] { background: transparent; }
.block-container, [data-testid="stMainBlockContainer"] {
  max-width: 1200px;
  padding-top: 2.4rem;
  padding-bottom: 4rem;
}

/* title row */
.am-top { display: flex; justify-content: space-between; align-items: flex-end; gap: 1rem; margin-bottom: 1.6rem; }
.am-title { font-size: 1.8rem; font-weight: 700; letter-spacing: -.015em; line-height: 1.15; margin: 0; }
.am-lede { margin: .4rem 0 0; opacity: .72; max-width: 60ch; }
.am-by { font-size: .85rem; opacity: .55; white-space: nowrap; }

/* buttons */
.stButton button, .stFormSubmitButton button { white-space: nowrap; border-radius: 6px; font-weight: 500; }
.stButton button[kind="primary"], .stButton button[data-testid="stBaseButton-primary"],
.stFormSubmitButton button[kind="primaryFormSubmit"], .stFormSubmitButton button[data-testid="stBaseButton-primaryFormSubmit"] {
  background: var(--am-blue); border-color: var(--am-blue); color: #fff;
}
.stButton button[kind="primary"]:hover, .stButton button[data-testid="stBaseButton-primary"]:hover,
.stFormSubmitButton button[kind="primaryFormSubmit"]:hover, .stFormSubmitButton button[data-testid="stBaseButton-primaryFormSubmit"]:hover {
  filter: brightness(.92); border-color: var(--am-blue); color: #fff;
}
section[data-testid="stSidebar"] .stButton button, .stFormSubmitButton button { width: 100%; }

/* results */
.am-summary { margin: 1.4rem 0 1rem; opacity: .75; font-size: .95rem; }
.am-col-head { border-top: 2px solid var(--am-line); padding-top: .6rem; margin-bottom: .9rem; }
.am-col-head.on { border-top-color: var(--am-blue); }
.am-col-name { font-size: 1.08rem; font-weight: 600; }
.am-col-note { font-size: .88rem; opacity: .65; }

.am-ledger {
  border-left: 3px solid var(--am-red);
  background: rgba(207, 74, 67, .07);
  border-radius: 0 4px 4px 0;
  padding: .75rem .95rem .45rem;
  margin-bottom: 1rem;
}
.am-ledger-title { font-weight: 600; font-size: .95rem; margin-bottom: .35rem; }
.am-fix { padding: .55rem 0; }
.am-fix + .am-fix { border-top: 1px solid var(--am-line); }
.am-fixname {
  font-weight: 600;
  text-decoration: line-through;
  text-decoration-thickness: 1.5px;
  text-decoration-color: var(--am-red);
}
.am-diff { color: var(--am-amber); font-size: .82rem; font-weight: 600; margin-left: .55rem; }
.am-why { font-size: .9rem; opacity: .85; margin-top: .2rem; }
.am-ref {
  font-family: var(--am-mono);
  font-size: .74rem;
  border: 1px solid var(--am-line);
  border-radius: 3px;
  padding: 0 .35rem;
  margin-right: .3rem;
}
.am-refs { margin-top: .35rem; }

.stMarkdown code {
  font-size: .78em;
  padding: .05rem .35rem;
  border-radius: 3px;
  background: rgba(76, 127, 224, .16);
  color: inherit;
}

/* recalled incidents */
.am-mem { display: grid; grid-template-columns: 3rem 1fr; gap: 0 .8rem; padding: .85rem 0; }
.am-mem + .am-mem { border-top: 1px solid var(--am-line); }
.am-mem-meta { font-size: .82rem; opacity: .65; }
.am-mem-line { font-size: .92rem; margin-top: .25rem; }
.am-mem-line b { font-weight: 600; }
.am-mem-raw { font-size: .92rem; }
.am-flag { color: var(--am-red); font-size: .8rem; font-weight: 600; margin-top: .3rem; }

.am-empty {
  border: 1px dashed var(--am-line);
  border-radius: 8px;
  padding: 1.1rem 1.3rem;
  max-width: 62ch;
  opacity: .85;
  margin-top: 1.4rem;
}
.am-empty b { font-weight: 600; }

/* login page */
.am-auth-pitch { padding-top: 2.4rem; }
.am-auth-pitch .am-title { font-size: 2.2rem; }
.am-auth-pitch .am-lede { margin-bottom: 1.8rem; }
.am-auth-eg { max-width: 46ch; }
.am-auth-eg-note { font-size: .88rem; opacity: .65; margin-top: .6rem; }

/* sidebar */
.am-who { font-size: .9rem; opacity: .8; margin-bottom: .5rem; }
.am-who b { font-weight: 600; }
.am-side-h { font-size: 1.15rem; font-weight: 700; margin-bottom: .2rem; }
.am-side-note { font-size: .86rem; opacity: .68; margin-bottom: .8rem; }
.am-alertbox {
  font-family: var(--am-mono);
  font-size: .78rem;
  border: 1px solid var(--am-line);
  border-radius: 6px;
  padding: .45rem .6rem;
  margin-bottom: .8rem;
  word-break: break-word;
  opacity: .85;
}
.am-setup { font-size: .82rem; opacity: .7; line-height: 1.6; }
.am-setup .bad { color: var(--am-red); font-weight: 600; opacity: 1; }
</style>
"""


def esc(value) -> str:
    return html.escape(str(value or ""), quote=True)


def plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def warning_detail(warning: dict) -> str:
    root_cause = str(warning.get("root_cause") or "").strip()
    why = str(warning.get("why") or "").strip()
    if warning.get("different_root_cause"):
        detail = why or "Failed in a past incident."
        if "different root cause" not in detail.lower():
            prefix = "Failed for a different root cause"
            if root_cause:
                prefix += f": {root_cause}"
            detail = f"{prefix}. {detail}"
        return detail
    if why:
        return why
    if root_cause:
        return f"Failed in a past incident with root cause: {root_cause}"
    return ""


def ledger_html(warnings: list[dict]) -> str:
    rows = []
    for w in warnings:
        refs = "".join(f'<span class="am-ref">{esc(l)}</span>' for l in w.get("labels", []))
        diff = '<span class="am-diff">different root cause</span>' if w.get("different_root_cause") else ""
        detail = warning_detail(w)
        why = f'<div class="am-why">{esc(detail)}</div>' if detail else ""
        rows.append(
            f'<div class="am-fix"><span class="am-fixname">{esc(w.get("fix", "Fix"))}</span>'
            f'{diff}{why}<div class="am-refs">{refs}</div></div>'
        )
    return (
        '<div class="am-ledger"><div class="am-ledger-title">Fixes that failed before</div>'
        + "".join(rows)
        + "</div>"
    )


def parse_memory(text: str) -> dict:
    """Pull fields out of memories written by format_postmortem().

    Hindsight may hand back the original text or a rewritten fact, so this is
    best effort. Anything we can't parse is shown as plain text.
    """
    out = {}
    for line in str(text).splitlines():
        line = line.strip()
        m = re.match(r"On (.+?), the (.+?) raised this alert:\s*(.+)$", line)
        if m:
            out["date"], out["service"], out["alert"] = m.group(1), m.group(2), m.group(3).rstrip(".")
            continue
        m = re.match(r"The root cause was:\s*(.+)$", line)
        if m:
            out["cause"] = m.group(1).rstrip(".")
            continue
        m = re.match(r"The fix that worked was:\s*(.+)$", line)
        if m:
            out["worked"] = m.group(1).rstrip(".")
            continue
        m = re.match(r"The following fixes did NOT work:\s*(.+)$", line)
        if m:
            out["failed"] = [p.strip() for p in m.group(1).rstrip(".").split(";") if p.strip()]
    return out


def memories_html(memories: list[str], cited: set[str]) -> str:
    items = []
    for i, memory in enumerate(memories, start=1):
        label = f"M{i}"
        fields = parse_memory(memory)
        if "cause" in fields or "alert" in fields:
            meta = " on ".join(
                p for p in (esc(fields.get("service")), esc(fields.get("date"))) if p
            )
            lines = []
            if fields.get("alert"):
                lines.append(f'<div class="am-mem-line"><b>Alert</b> {esc(fields["alert"])}</div>')
            if fields.get("cause"):
                lines.append(f'<div class="am-mem-line"><b>Root cause</b> {esc(fields["cause"])}</div>')
            if fields.get("worked"):
                lines.append(f'<div class="am-mem-line"><b>Worked</b> {esc(fields["worked"])}</div>')
            if fields.get("failed"):
                lines.append(
                    f'<div class="am-mem-line"><b>Did not work</b> {esc("; ".join(fields["failed"]))}</div>'
                )
            body = (f'<div class="am-mem-meta">{meta}</div>' if meta else "") + "".join(lines)
        else:
            body = f'<div class="am-mem-raw">{esc(memory)}</div>'
        flag = '<div class="am-flag">Cited in the failed-fix list above</div>' if label in cited else ""
        items.append(
            f'<div class="am-mem"><div><span class="am-ref">{label}</span></div><div>{body}{flag}</div></div>'
        )
    return "".join(items)


def with_citation_chips(text: str) -> str:
    return re.sub(r"\[(M\d+)\]", r"`\1`", text or "")


def load_sample():
    st.session_state["alert_input"] = SAMPLE_ALERT


def run_diagnosis(alert_text: str) -> dict:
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

    return diagnosis


def log_out():
    for key in ("user", "diagnosis", "learned", "learned_error", "alert_input"):
        st.session_state.pop(key, None)


def render_login():
    st.markdown(
        """<style>
        section[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"] { display: none; }
        </style>""",
        unsafe_allow_html=True,
    )
    pitch, forms = st.columns([1.15, 1], gap="large")

    with pitch:
        example = [
            {
                "fix": "Restarted the pods",
                "labels": ["M1"],
                "root_cause": "A retry loop queued requests without a timeout",
                "different_root_cause": False,
                "why": "Failed in a past incident: the retry loop kept refilling the queue.",
            }
        ]
        st.markdown(
            '<div class="am-auth-pitch">'
            '<h1 class="am-title">Incident Memory Agent</h1>'
            '<p class="am-lede">Log in to diagnose alerts against your team\'s past incidents, '
            "and to record what you learn from the next one.</p>"
            f'<div class="am-auth-eg">{ledger_html(example)}'
            '<div class="am-auth-eg-note">This is what you see when a fix has already failed '
            "for a similar alert.</div></div>"
            '<div class="am-by" style="text-align:left;margin-top:2rem">Built by The Shapers</div>'
            "</div>",
            unsafe_allow_html=True,
        )

    with forms:
        st.write("")
        st.write("")
        tab_in, tab_up = st.tabs(["Log in", "Create account"])

        with tab_in:
            with st.form("login_form"):
                email = st.text_input("Email", key="login_email")
                password = st.text_input("Password", type="password", key="login_password")
                go = st.form_submit_button("Log in", type="primary")
            if go:
                try:
                    st.session_state["user"] = auth.log_in(email, password)
                    st.rerun()
                except auth.AuthError as exc:
                    st.error(str(exc))

        with tab_up:
            with st.form("signup_form"):
                name = st.text_input("Name", key="signup_name")
                email = st.text_input("Email", key="signup_email")
                password = st.text_input(
                    "Password",
                    type="password",
                    key="signup_password",
                    help=f"At least {auth.MIN_PASSWORD} characters.",
                )
                confirm = st.text_input("Confirm password", type="password", key="signup_confirm")
                go = st.form_submit_button("Create account", type="primary")
            if go:
                try:
                    st.session_state["user"] = auth.sign_up(name, email, password, confirm)
                    st.rerun()
                except auth.AuthError as exc:
                    st.error(str(exc))


st.markdown(CSS, unsafe_allow_html=True)

if not st.session_state.get("user"):
    render_login()
    st.stop()

user = st.session_state["user"]

st.markdown(
    '<div class="am-top"><div>'
    '<h1 class="am-title">Incident Memory Agent</h1>'
    '<p class="am-lede">An on-call assistant that remembers past incidents, '
    "including the fixes that failed, so you don't try them twice.</p>"
    '</div><div class="am-by">Built by The Shapers</div></div>',
    unsafe_allow_html=True,
)

alert = st.text_area(
    "Alert or error log",
    key="alert_input",
    height=130,
    placeholder="Paste the alert or error log here...",
)

btn_run, btn_sample, _ = st.columns([1.3, 1.9, 5])
with btn_run:
    run_clicked = st.button("Diagnose", type="primary")
with btn_sample:
    st.button("Load sample alert", on_click=load_sample)

if run_clicked:
    alert_text = alert.strip()
    if not alert_text:
        st.error("Paste an alert or error log first, then run Diagnose.")
    else:
        st.session_state["diagnosis"] = run_diagnosis(alert_text)

diagnosis = st.session_state.get("diagnosis")

if not diagnosis:
    st.markdown(
        '<div class="am-empty"><b>No diagnosis yet.</b><br>'
        "Paste an alert above and run Diagnose. You'll get two answers to the same "
        "alert: one with no history, and one that draws on saved post-mortems. "
        "Use the panel on the left to add what you learn afterwards.</div>",
        unsafe_allow_html=True,
    )
else:
    memories = diagnosis.get("memories") or []
    warnings = diagnosis.get("on_warnings") or []
    cited = {label for w in warnings for label in w.get("labels", [])}

    st.markdown(
        f'<p class="am-summary">Recalled {plural(len(memories), "past incident", "past incidents")} '
        f'and flagged {plural(len(warnings), "fix", "fixes")} that failed before.</p>',
        unsafe_allow_html=True,
    )

    col_off, col_on = st.columns(2, gap="large")

    with col_off:
        st.markdown(
            '<div class="am-col-head"><div class="am-col-name">Without memory</div>'
            '<div class="am-col-note">General advice, no history of your services.</div></div>',
            unsafe_allow_html=True,
        )
        if diagnosis.get("off_error"):
            st.error(diagnosis["off_error"])
        else:
            with st.container(border=True):
                st.markdown(diagnosis.get("off_answer") or "")

    with col_on:
        st.markdown(
            '<div class="am-col-head on"><div class="am-col-name">With memory</div>'
            '<div class="am-col-note">Uses saved post-mortems and cites them as M1, M2...</div></div>',
            unsafe_allow_html=True,
        )
        if diagnosis.get("on_error"):
            st.error(diagnosis["on_error"])
        else:
            if warnings:
                st.markdown(ledger_html(warnings), unsafe_allow_html=True)
            with st.container(border=True):
                st.markdown(with_citation_chips(diagnosis.get("on_answer") or ""))

    with st.expander(f"Past incidents used ({len(memories)})", expanded=bool(memories)):
        if memories:
            st.markdown(memories_html(memories, cited), unsafe_allow_html=True)
        else:
            st.write("No past incidents matched this alert.")

st.write("")
with st.expander("What we've learned (Hindsight reflect)"):
    st.caption(
        "Ask Hindsight to summarize recurring root causes and the fixes that did not work."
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


with st.sidebar:
    st.markdown(
        f'<div class="am-who">Signed in as <b>{esc(user["name"])}</b></div>',
        unsafe_allow_html=True,
    )
    st.button("Log out", on_click=log_out)
    st.divider()

    st.markdown(
        '<div class="am-side-h">Add a post-mortem</div>'
        '<div class="am-side-note">Saved incidents are used the next time you diagnose, '
        "including the fixes that didn't work.</div>",
        unsafe_allow_html=True,
    )

    current = alert.strip()
    if current:
        shown = current if len(current) <= 140 else current[:140] + "..."
        st.markdown(
            f'<div class="am-alertbox">{esc(shown)}</div>', unsafe_allow_html=True
        )
    else:
        st.markdown(
            '<div class="am-side-note">The alert from the main panel is saved with this post-mortem.</div>',
            unsafe_allow_html=True,
        )

    service = st.text_input("Service", placeholder="e.g. payments-api")
    incident_date = st.date_input("Incident date", value=date.today())
    cause = st.text_input("Root cause")
    worked = st.text_input("Fix that worked")
    failed = st.text_area(
        "Fixes that failed",
        height=90,
        placeholder="One per line, or separate with semicolons",
    )

    if st.button("Save to memory"):
        if not alert.strip() or not cause.strip():
            st.error("Add an alert in the main panel and a root cause here before saving.")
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
                        "Saved to memory. Run Diagnose again on the same alert to see the answer change."
                    )
                except MemoryServiceError as exc:
                    st.error(str(exc))
                except Exception as exc:
                    st.error(f"Could not save the post-mortem: {exc}")

    st.divider()
    missing = [
        name
        for name, ok in (
            ("HINDSIGHT_URL", bool(os.getenv("HINDSIGHT_URL"))),
            ("GROQ_API_KEY", bool(os.getenv("GROQ_API_KEY"))),
        )
        if not ok
    ]
    if missing:
        st.markdown(
            '<div class="am-setup"><span class="bad">Missing in .env:</span> '
            + esc(", ".join(missing))
            + "</div>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            '<div class="am-setup">Hindsight and Groq are configured.</div>',
            unsafe_allow_html=True,
        )
