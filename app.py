"""YouTube Watcher: paste a URL, get one Claude summary.

Run:
    .venv/bin/streamlit run app.py
"""

import sys
from pathlib import Path

import anthropic
import streamlit as st
from yt_dlp.utils import DownloadError
from youtube_transcript_api._errors import CouldNotRetrieveTranscript

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from summary import DEFAULT_MODEL, PRICES, Result, summarize  # noqa: E402

MODEL_LABELS = {
    "claude-opus-5-5": "Opus 5.5 (best)",
    "claude-sonnet-5-5": "Sonnet 5.5 (half the cost)",
    "claude-haiku-5-5": "Haiku 5.5 (cheapest)",
}


def md(text: str) -> str:
    """Stop Streamlit reading '$80M ... $5' as a maths formula."""
    return text.replace("$", r"\$")


def bullets(items: list[str]) -> None:
    st.markdown("\n".join(f"- {md(i)}" for i in items))


def show(r: Result) -> None:
    a = r.analysis
    st.header(md(r.title))
    st.caption(f"{md(r.channel)} · [Open on YouTube]({r.url})")

    st.subheader("Summary")
    bullets(a.summary)

    if a.flagged_claims:
        st.subheader("Flagged claims")
        bullets(a.flagged_claims)

    if a.on_screen:
        st.subheader("On screen")
        bullets(a.on_screen)

    if a.comments:
        c, s = a.comments, a.comments.sentiment
        st.subheader("Comment sentiment")
        col1, col2, col3 = st.columns(3)
        col1.metric("Positive", f"{s.positive_pct}%")
        col2.metric("Negative", f"{s.negative_pct}%")
        col3.metric("Neutral", f"{s.neutral_pct}%")
        st.caption(f"From {r.comments_sent} comments, {c.spam_ignored} ignored as spam.")
        for label, items in (("Praise", c.praise_themes), ("Criticism", c.criticism_themes),
                             ("Doubts", c.doubts)):
            if items:
                st.markdown(f"**{label}**")
                bullets(items)

    st.subheader("Verdict")
    st.markdown(md(a.verdict))

    for n in r.notes:
        st.info(md(n))
    st.caption(f"{MODEL_LABELS.get(r.model, r.model)} · {r.frames_sent} frames · "
               f"{r.comments_sent} comments · {r.input_tokens:,} in / {r.output_tokens:,} out "
               f"tokens · about \\${r.cost_usd:.3f}")


st.set_page_config(page_title="YouTube Watcher", page_icon="📺", layout="centered")
st.title("YouTube Watcher")

with st.form("run"):
    url = st.text_input("YouTube URL", placeholder="https://www.youtube.com/watch?v=...")
    c1, c2 = st.columns(2)
    use_frames = c1.checkbox("Include video frames", help="One frame every 10 s. Slower and costs more.")
    use_sentiment = c2.checkbox("Include comment sentiment")
    model = st.selectbox("Model", list(PRICES), index=list(PRICES).index(DEFAULT_MODEL),
                         format_func=lambda m: MODEL_LABELS.get(m, m))
    go = st.form_submit_button("Summarize", type="primary")

if go:
    if not url.strip():
        st.warning("Paste a YouTube URL first.")
    else:
        st.session_state.pop("result", None)
        with st.status("Working...", expanded=True) as status:
            try:
                result = summarize(url.strip(), use_frames, use_sentiment, model,
                                   progress=status.write)
                st.session_state["result"] = result
                status.update(label="Done", state="complete", expanded=False)
            except ValueError as e:
                status.update(label="Bad URL", state="error")
                st.error(str(e))
            except CouldNotRetrieveTranscript:
                status.update(label="No transcript", state="error")
                st.error("This video has no captions, so there is no transcript to summarize yet.")
            except DownloadError as e:
                status.update(label="YouTube error", state="error")
                st.error(f"YouTube refused the request: {e}")
            except anthropic.APIStatusError as e:
                status.update(label="Claude API error", state="error")
                st.error(f"Claude API error {e.status_code}: {e.message}")
            except anthropic.APIConnectionError:
                status.update(label="Claude API unreachable", state="error")
                st.error("Could not reach the Claude API. Check your internet connection.")
            except RuntimeError as e:
                status.update(label="Failed", state="error")
                st.error(str(e))

if "result" in st.session_state:
    show(st.session_state["result"])
