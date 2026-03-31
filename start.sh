#!/bin/bash
echo "============================================"
echo "  RSU Link — Starting Backend"
echo "============================================"

# ── Paste your Anthropic API key below ────────
export ANTHROPIC_API_KEY="paste-your-key-here"

# ── Start the Flask server ────────────────────
python3 backend.py
