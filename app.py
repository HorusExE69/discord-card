"""WSGI entrypoint for Vercel: every path returns the live card."""
from card import error_card, render

HEADERS = [
    ("Content-Type", "image/svg+xml; charset=utf-8"),
    ("Cache-Control", "no-cache, no-store, must-revalidate, max-age=0"),
    ("CDN-Cache-Control", "max-age=10"),
]


def app(environ, start_response):
    if environ.get("PATH_INFO") == "/favicon.ico":
        start_response("204 No Content", [])
        return [b""]
    try:
        svg = render()
    except Exception:
        svg = error_card("something broke while drawing this card")
    body = svg.encode("utf-8")
    start_response("200 OK", HEADERS + [("Content-Length", str(len(body)))])
    return [body]
