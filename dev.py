"""Serve the card locally: python3 dev.py, then open http://127.0.0.1:8766"""
from wsgiref.simple_server import make_server

from app import app

print("http://127.0.0.1:8766")
make_server("127.0.0.1", 8766, app).serve_forever()
