#!/bin/bash
echo "============================================"
echo "  RSU Link — Backend Setup (Mac / Linux)"
echo "============================================"
echo ""
echo "Installing Python dependencies..."
pip3 install flask flask-cors numpy anthropic
echo ""
echo "============================================"
echo "  Setup complete!"
echo "  Next: edit start.sh and add your"
echo "        ANTHROPIC_API_KEY, then run it."
echo "============================================"
