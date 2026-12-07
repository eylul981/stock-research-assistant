"""Streamlit chat UI.  Run:  streamlit run app.py"""
import pandas as pd
import streamlit as st

from src.agent import Agent

st.set_page_config(page_title="Stock Research Assistant", page_icon="📈", layout="wide")

EXAMPLES = [
    "Which stock had the best return over the last year?",
    "Compare the 1-year volatility and max drawdown of TSLA and NVDA.",
    "How has Apple's quarterly revenue and net margin changed over the last 2 years?",
    "Chart the adjusted close of MSFT, GOOGL and META over the last 6 months.",
    "Which company has the highest net margin in its latest quarter?",
    "Should I buy Netflix now?",
]


@st.cache_resource
def get_agent():
    return Agent()


def history_content(m: dict) -> str:
    """Answer text plus its tool note. Falls back to plain text for messages created by an older
    version of the code (still in the session after a code change)."""
    to_text = getattr(m.get("result"), "history_text", None)
    return to_text() if callable(to_text) else m["content"]


def render_chart(ch: dict):
    df = pd.DataFrame(ch["rows"], columns=ch["columns"])
    x, y, s = ch["x"], ch["y"], ch.get("series")
    if df[x].dtype == object:
        try:
            df[x] = pd.to_datetime(df[x])
        except (ValueError, TypeError):
            pass
    df[y] = pd.to_numeric(df[y], errors="coerce")
    data = df.pivot_table(index=x, columns=s, values=y) if s else df.set_index(x)[[y]]
    st.caption(ch.get("title", ""))
    (st.bar_chart if ch.get("kind") == "bar" else st.line_chart)(data)


def render_result(res):
    for ch in res.charts:
        render_chart(ch)
    if res.steps:
        with st.expander(f"How I answered ({len(res.steps)} tool calls)"):
            for i, stp in enumerate(res.steps, 1):
                inp, out = stp["input"], stp["output"]
                label = inp.get("purpose") or inp.get("title") or ""
                st.markdown(f"**{i}. {stp['tool']}**" + (f" · {label}" if label else ""))
                st.code(inp.get("sql", ""), language="sql")
                if "error" in out:
                    st.error(out["error"])
                elif "rows" in out:
                    st.dataframe(pd.DataFrame(out["rows"], columns=out["columns"]), hide_index=True)


# ------------------------------------------------------------------ layout
with st.sidebar:
    st.title("📈 Stock Research Assistant")
    st.write("Ask about prices, returns, risk and financials for "
             "AAPL, MSFT, NVDA, GOOGL, AMZN, META, TSLA, JPM, V, NFLX.")
    st.subheader("Try")
    for q in EXAMPLES:
        if st.button(q, use_container_width=True):
            st.session_state.pending = q
    st.divider()
    if st.button("Clear chat"):
        st.session_state.messages = []
    st.caption("Data: SEC EDGAR, Yahoo Finance. Not investment advice.")

if "messages" not in st.session_state:
    st.session_state.messages = []

for m in st.session_state.messages:
    with st.chat_message(m["role"]):
        st.markdown(m["content"])
        if m.get("result"):
            render_result(m["result"])

question = st.chat_input("Ask a question about these stocks…") or st.session_state.pop("pending", None)
if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        with st.spinner("Looking it up…"):
            history = [{"role": m["role"], "content": history_content(m)}
                       for m in st.session_state.messages[:-1]][-6:]
            try:
                res = get_agent().ask(question, history)
            except Exception as e:
                st.error(f"{type(e).__name__}: {e}")
                st.stop()
        st.markdown(res.answer)
        render_result(res)
    st.session_state.messages.append({"role": "assistant", "content": res.answer, "result": res})
