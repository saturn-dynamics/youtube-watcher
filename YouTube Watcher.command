#!/bin/zsh
# Double-click to start YouTube Watcher. Close this window (or press Ctrl+C) to stop it.
cd "$(dirname "$0")"
exec .venv/bin/streamlit run app.py
