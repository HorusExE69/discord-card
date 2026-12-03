"""Serve the card locally: python3 dev.py, then open http://127.0.0.1:8766"""
import sys
from http.server import HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "api"))
from card import handler  # noqa: E402

print("http://127.0.0.1:8766")
HTTPServer(("127.0.0.1", 8766), handler).serve_forever()
