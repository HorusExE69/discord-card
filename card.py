"""Live Discord card for my GitHub profile, in the Verdant palette.

app.py serves it on Vercel. Each request reads my presence from Lanyard
(https://github.com/Phineas/lanyard) and draws an animated SVG.
Run `python3 dev.py` to see it locally on http://127.0.0.1:8766.

To use your own banner, drop `assets/banner.jpg` (or .png / .webp / .gif),
about 840x180. Without one, the card draws its own.
"""
import base64
import html
import io
import json
import random
import re
import time
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

DISCORD_ID = "898498706788212746"
LOCATION = "Lyon, France"
# shown in the card; "discord" takes the Discord username
SOCIALS = [("youtube", "@Horus_exe"), ("instagram", "@hanseption"), ("discord", None)]

ASSETS = Path(__file__).resolve().parent / "assets"
FONTS = {
    400: ASSETS / "fonts/jbmono-regular.ttf",
    700: ASSETS / "fonts/jbmono-bold.ttf",
    800: ASSETS / "fonts/jbmono-extrabold.ttf",
}

# Verdant
BG = "#1b1720"
BG2 = "#17141b"
CARD = "#201b25"
BORDER = "#2e2833"
FG = "#f2e6ee"
MUTED = "#9b91a5"
GREY = "#786c82"
MINT = "#a8dcc5"
PINK = "#f2a7c3"
LPINK = "#ffbed3"
LAV = "#b9a7e8"
MAG = "#d9a0d5"
YELLOW = "#f5d6a5"

MONO = "V,'JetBrains Mono',ui-monospace,SFMono-Regular,Menlo,Consolas,'DejaVu Sans Mono',monospace"
CW = 0.6
EASE = "cubic-bezier(.2,.7,.2,1)"
UA = {"User-Agent": "verdant-discord-card"}

STATUS = {
    "online": (MINT, "online"),
    "idle": (YELLOW, "away"),
    "dnd": (PINK, "do not disturb"),
    "offline": (GREY, "offline"),
}
VERBS = {0: "playing", 1: "streaming", 2: "listening to", 3: "watching", 5: "competing in"}

PETAL = (
    '<path id="petal" d="M0 -4.2L-1.4 -6.5C-4.5 -6.5 -6 -2 -4.6 1.5C-3.4 4.4 -1.4 6 0 7'
    'C1.4 6 3.4 4.4 4.6 1.5C6 -2 4.5 -6.5 1.4 -6.5Z"/>'
)
LEAF = '<path id="leaf" d="M0 12C0 5 5 0 12 0C12 7 7 12 0 12Z"/>'


# --------------------------------------------------------------------------
# text helpers
# --------------------------------------------------------------------------

_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")
_NARROW = re.compile("^[\x20-\x7e\xa0-\xff·•…–—‘’“”→★●▸]*$")


def fx(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


def esc(s):
    return html.escape(_BAD.sub("", s), quote=False)


def cols(s):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def fit(s, size, width):
    """Cut `s` with an ellipsis so it fits in `width` pixels."""
    s = " ".join((s or "").split())
    room = int(width / (size * CW))
    if cols(s) <= room:
        return s
    out = ""
    for c in s:
        if cols(out + c) > room - 1:
            break
        out += c
    return out.rstrip() + "…"


def T(x, y, content, size, fill=None, weight=400, anchor="start", attrs=""):
    """One line of text; `content` is a string or [(text, color)]."""
    spans = [(content, None)] if isinstance(content, str) else content
    plain = "".join(s for s, _ in spans)
    inner = "".join(f'<tspan fill="{c}">{esc(s)}</tspan>' if c else esc(s) for s, c in spans)
    length = ""
    if _NARROW.match(plain):  # only force the width when the embedded font has every glyph
        length = f' textLength="{fx(len(plain) * size * CW)}" lengthAdjust="spacing"'
    fill_attr = f' fill="{fill}"' if fill else ""
    return (
        f'<text x="{fx(x)}" y="{fx(y)}" font-size="{size}" font-weight="{weight}"{fill_attr} '
        f'text-anchor="{anchor}"{length} xml:space="preserve" {attrs}>{inner}</text>'
    )


def width(s, size):
    return cols(s) * size * CW


def woff(weight, text):
    font = TTFont(FONTS[weight])
    opts = subset.Options()
    opts.layout_features = []
    opts.hinting = False
    opts.notdef_outline = True
    sub = subset.Subsetter(opts)
    sub.populate(text=text + " ")
    sub.subset(font)
    font.flavor = "woff"
    buf = io.BytesIO()
    font.save(buf)
    return base64.b64encode(buf.getvalue()).decode()


def page(w, h, title, body, css="", defs=""):
    doc = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'role="img" aria-labelledby="t"><title id="t">{esc(title)}</title>'
        f"<style>@@FONTS@@text{{font-family:{MONO}}}{css}</style><defs>{defs}</defs>{body}</svg>"
    )
    by_weight = {}
    for attrs, inner in re.findall(r"<text\b([^>]*)>(.*?)</text>", doc, re.S):
        m = re.search(r'font-weight="(\d+)"', attrs)
        wt = int(m.group(1)) if m else 400
        by_weight.setdefault(wt, set()).update(html.unescape(re.sub(r"<[^>]+>", "", inner)))
    faces = "".join(
        f"@font-face{{font-family:V;font-weight:{wt};"
        f"src:url(data:font/woff;base64,{woff(wt, ''.join(sorted(chars)))}) format('woff')}}"
        for wt, chars in sorted(by_weight.items())
    )
    return doc.replace("@@FONTS@@", faces)


# --------------------------------------------------------------------------
# data
# --------------------------------------------------------------------------

def get(url, timeout=4):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers.get_content_type()


def data_uri(url):
    if not url:
        return None
    try:
        body, kind = get(url)
    except Exception:
        return None
    if not kind.startswith("image/"):
        return None
    return f"data:{kind};base64,{base64.b64encode(body).decode()}"


def presence():
    try:
        body, _ = get(f"https://api.lanyard.rest/v1/users/{DISCORD_ID}", timeout=5)
    except urllib.error.HTTPError as e:
        body = e.read()
    data = json.loads(body)
    if not data.get("success"):
        raise LookupError((data.get("error") or {}).get("code", "unknown"))
    return data["data"]


def asset_url(app_id, key):
    if not key:
        return None
    if key.startswith("mp:"):
        return "https://media.discordapp.net/" + key[3:]
    if key.startswith("spotify:"):
        return "https://i.scdn.co/image/" + key[8:]
    if app_id:
        return f"https://cdn.discordapp.com/app-assets/{app_id}/{key}.png"
    return None


def avatar_url(user):
    if user.get("avatar"):
        return f"https://cdn.discordapp.com/avatars/{user['id']}/{user['avatar']}.png?size=256"
    return f"https://cdn.discordapp.com/embed/avatars/{(int(user['id']) >> 22) % 6}.png"


def since(ms):
    secs = max(0, int(time.time() - ms / 1000))
    h, m = divmod(secs // 60, 60)
    if h:
        return f"for {h}h {m:02d}m"
    if m:
        return f"for {m} min"
    return "just started"


def clock(secs):
    secs = max(0, int(secs))
    return f"{secs // 60}:{secs % 60:02d}"


def main_activity(p):
    """What goes in the big panel: music first, then any other activity."""
    acts = [a for a in p.get("activities") or [] if a.get("type") != 4]
    if p.get("listening_to_spotify") and p.get("spotify"):
        sp = p["spotify"]
        ts = sp.get("timestamps") or {}
        return dict(music=True, label="listening to Spotify", title=sp.get("song", ""),
                    line2="by " + (sp.get("artist") or "").replace(";", ","),
                    image=sp.get("album_art_url"), small=None,
                    start=ts.get("start"), end=ts.get("end"), more=len(acts))
    if not acts:
        return None
    a = acts[0]
    kind = a.get("type", 0)
    app = a.get("application_id")
    assets = a.get("assets") or {}
    ts = a.get("timestamps") or {}
    image = asset_url(app, assets.get("large_image"))
    if not image and app:
        image = f"https://dcdn.dstn.to/app-icons/{app}"
    if kind == 2:  # Apple Music and other players through a rich presence app
        return dict(music=True, label=f"listening to {a.get('name', '')}", title=a.get("details") or a.get("name", ""),
                    line2=("by " + a["state"]) if a.get("state") else "", image=image,
                    small=asset_url(app, assets.get("small_image")),
                    start=ts.get("start"), end=ts.get("end"), more=len(acts) - 1)
    return dict(music=False, label=VERBS.get(kind, "playing"), title=a.get("name", ""),
                line2=a.get("details") or "", line3=a.get("state") or "", image=image,
                small=asset_url(app, assets.get("small_image")),
                start=ts.get("start"), end=None, more=len(acts) - 1)


# --------------------------------------------------------------------------
# drawing
# --------------------------------------------------------------------------

W, BH = 840, 110


def banner(rnd, image):
    clip = (f'<clipPath id="bn"><path d="M18 0H{W - 18}A18 18 0 0 1 {W} 18V{BH}H0V18A18 18 0 0 1 18 0Z"/></clipPath>')
    defs = clip + (
        f'<linearGradient id="sky" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0" stop-color="#2b2233"/><stop offset=".55" stop-color="#211c27"/>'
        f'<stop offset="1" stop-color="#1d2925"/></linearGradient>'
        f'<linearGradient id="fade" x1="0" x2="0" y1="0" y2="1">'
        f'<stop offset="0" stop-color="{BG}" stop-opacity="0"/><stop offset="1" stop-color="{BG}"/></linearGradient>'
        + "".join(
            f'<radialGradient id="g{k}"><stop offset="0" stop-color="{c}" stop-opacity=".55"/>'
            f'<stop offset="1" stop-color="{c}" stop-opacity="0"/></radialGradient>'
            for k, c in (("p", PINK), ("m", MINT), ("l", LAV))
        )
    )
    b = ['<g clip-path="url(#bn)">']
    if image:
        b.append(f'<image href="{image}" x="0" y="0" width="{W}" height="{BH}" preserveAspectRatio="xMidYMid slice"/>')
    else:
        b.append(f'<rect width="{W}" height="{BH}" fill="url(#sky)"/>')
        b.append(f'<circle class="br" cx="{W - 120}" cy="10" r="230" fill="url(#gp)"/>')
        b.append(f'<circle class="br d2" cx="90" cy="{BH}" r="220" fill="url(#gm)"/>')
        b.append(f'<circle class="br d3" cx="{W / 2}" cy="-40" r="200" fill="url(#gl)" opacity=".7"/>')
        for _ in range(18):  # tiny stars
            b.append(
                f'<circle cx="{fx(rnd.uniform(0, W))}" cy="{fx(rnd.uniform(0, BH - 30))}" '
                f'r="{fx(rnd.uniform(.6, 1.4))}" fill="{FG}" opacity="0">'
                f'<animate attributeName="opacity" values="0;{fx(rnd.uniform(.3, .8))};0" '
                f'dur="{fx(rnd.uniform(2.5, 5))}s" begin="{fx(-rnd.uniform(0, 5))}s" repeatCount="indefinite"/></circle>'
            )
    for i in range(14):  # falling petals, over the banner either way
        x = rnd.uniform(-20, W)
        dur = rnd.uniform(8, 14)
        color = MINT if i % 5 == 4 else rnd.choice([PINK, LPINK, MAG])
        shape = (f'<use href="#leaf" fill="{color}" transform="translate(-6 -6)"/>' if i % 5 == 4
                 else f'<use href="#petal" fill="{color}"/>')
        b.append(
            f'<g opacity="{fx(rnd.uniform(.35, .85))}"><g>'
            f'<animateTransform attributeName="transform" type="translate" '
            f'values="{fx(x)} -20;{fx(x + rnd.uniform(40, 150))} {BH + 20}" dur="{fx(dur)}s" '
            f'begin="{fx(-rnd.uniform(0, dur))}s" repeatCount="indefinite"/>'
            f'<g transform="scale({fx(rnd.uniform(.6, 1.1))})"><g>'
            f'<animateTransform attributeName="transform" type="rotate" from="0" to="{rnd.choice(["360", "-360"])}" '
            f'dur="{fx(rnd.uniform(5, 11))}s" repeatCount="indefinite"/>{shape}</g></g></g></g>'
        )
    b.append(f'<rect y="{BH - 50}" width="{W}" height="50" fill="url(#fade)"/>')
    b.append("</g>")
    return "".join(b), defs


def pin(x, y, color):
    return (f'<g transform="translate({fx(x)} {fx(y)})" fill="{color}">'
            f'<path d="M5 0A5 5 0 0 1 10 5C10 9 5 13 5 13C5 13 0 9 0 5A5 5 0 0 1 5 0Z"/>'
            f'<circle cx="5" cy="5" r="1.8" fill="{BG}"/></g>')


ICONS = {
    # drawn in a 22x22 box
    "youtube": lambda c: (f'<rect x="0" y="3" width="22" height="16" rx="5" fill="{c}"/>'
                          f'<path d="M9 7.5L15 11L9 14.5Z" fill="{CARD}"/>'),
    "instagram": lambda c: (f'<rect x="2" y="2" width="18" height="18" rx="5.5" fill="none" stroke="{c}" stroke-width="2.4"/>'
                            f'<circle cx="11" cy="11" r="4.2" fill="none" stroke="{c}" stroke-width="2.4"/>'
                            f'<circle cx="16.2" cy="5.8" r="1.4" fill="{c}"/>'),
    "discord": lambda c: (f'<path d="M4.5 5C7 3.6 9 3.3 9.6 3.6L10.2 4.8Q11 4.7 11.8 4.8L12.4 3.6C13 3.3 15 3.6 17.5 5'
                          f'C19.6 8.4 20.4 12 20 15.6C18.4 16.9 16.6 17.8 14.9 18.2L14 16.6Q15.4 16 16.3 15.3'
                          f'Q11 17.6 5.7 15.3Q6.6 16 8 16.6L7.1 18.2C5.4 17.8 3.6 16.9 2 15.6C1.6 12 2.4 8.4 4.5 5Z" fill="{c}"/>'
                          f'<ellipse cx="8.3" cy="11.6" rx="1.6" ry="1.8" fill="{CARD}"/>'
                          f'<ellipse cx="13.7" cy="11.6" rx="1.6" ry="1.8" fill="{CARD}"/>'),
}
SOCIAL_COLORS = {"youtube": PINK, "instagram": MINT, "discord": LAV}


def equalizer(x, y, color):
    bars = []
    for k, (lo, hi, dur) in enumerate(((3, 12, .9), (5, 16, 1.1), (2, 10, .8), (4, 14, 1.0))):
        bars.append(
            f'<rect x="{fx(x + k * 5)}" width="3" rx="1.5" fill="{color}" y="{y - hi}" height="{hi}">'
            f'<animate attributeName="height" values="{lo};{hi};{lo}" dur="{dur}s" repeatCount="indefinite"/>'
            f'<animate attributeName="y" values="{y - lo};{y - hi};{y - lo}" dur="{dur}s" repeatCount="indefinite"/></rect>'
        )
    return "".join(bars)


def card(p):
    rnd = random.Random(42)
    user = p["discord_user"]
    status = p.get("discord_status", "offline")
    scolor, sword = STATUS.get(status, STATUS["offline"])
    act = main_activity(p)
    custom = next((a for a in p.get("activities") or [] if a.get("type") == 4), None)
    guild = user.get("primary_guild") or {}
    show_tag = guild.get("identity_enabled") and guild.get("tag")
    custom_emoji = (custom or {}).get("emoji") or {}

    banner_file = next((f for f in sorted(ASSETS.glob("banner.*"))
                        if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".gif")), None)
    jobs = {
        "avatar": avatar_url(user),
        "badge": (f"https://cdn.discordapp.com/clan-badges/{guild['identity_guild_id']}/{guild['badge']}.png?size=32"
                  if show_tag and guild.get("badge") else None),
        "image": act and act.get("image"),
        "small": act and act.get("small"),
        "emoji": (f"https://cdn.discordapp.com/emojis/{custom_emoji['id']}.png?size=32"
                  if custom_emoji.get("id") else None),
    }
    with ThreadPoolExecutor(5) as pool:
        imgs = dict(zip(jobs, pool.map(data_uri, jobs.values())))
    banner_img = None
    if banner_file:
        kind = {".jpg": "jpeg", ".jpeg": "jpeg"}.get(banner_file.suffix.lower(), banner_file.suffix[1:].lower())
        banner_img = f"data:image/{kind};base64,{base64.b64encode(banner_file.read_bytes()).decode()}"

    py, ph = BH + 100, 100
    H = py + ph + 22
    body, defs = banner(rnd, banner_img)
    defs += PETAL + LEAF
    b = [f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="18" fill="{BG}" stroke="{BORDER}"/>', body]

    # avatar with its status
    cx, cy, r = 84, BH + 4, 52
    defs += f'<clipPath id="av"><circle cx="{cx}" cy="{cy}" r="{r}"/></clipPath>'
    b.append(f'<circle cx="{cx}" cy="{cy}" r="{r + 7}" fill="{BG}"/>')
    b.append(
        f'<g><animateTransform attributeName="transform" type="rotate" from="0 {cx} {cy}" to="360 {cx} {cy}" '
        f'dur="14s" repeatCount="indefinite"/><circle cx="{cx}" cy="{cy}" r="{r + 4}" fill="none" stroke="{scolor}" '
        f'stroke-width="2" stroke-dasharray="31 7" stroke-linecap="round" opacity=".85"/></g>'
    )
    if imgs["avatar"]:
        b.append(f'<image href="{imgs["avatar"]}" x="{cx - r}" y="{cy - r}" width="{2 * r}" height="{2 * r}" clip-path="url(#av)"/>')
    else:
        b.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{CARD}"/>')
    dx, dy = cx + r * .7, cy + r * .7
    if status == "online":
        b.append(f'<circle cx="{fx(dx)}" cy="{fx(dy)}" r="10" fill="none" stroke="{scolor}" stroke-width="2">'
                 f'<animate attributeName="r" values="10;20" dur="2s" repeatCount="indefinite"/>'
                 f'<animate attributeName="opacity" values=".7;0" dur="2s" repeatCount="indefinite"/></circle>')
    b.append(f'<circle cx="{fx(dx)}" cy="{fx(dy)}" r="10" fill="{scolor}" stroke="{BG}" stroke-width="4"/>')

    # right column: status chip, then my socials under it
    where = [k for k in ("desktop", "mobile", "web") if p.get(f"active_on_discord_{k}")]
    chip = sword + (" on " + " and ".join(where) if where and status != "offline" else "")
    chw = width(chip, 12) + 34
    chx = W - 24 - chw
    b.append(
        f'<g class="rise d1"><rect x="{fx(chx)}" y="{BH + 14}" width="{fx(chw)}" height="26" rx="13" fill="{CARD}" stroke="{BORDER}"/>'
        f'<circle cx="{fx(chx + 15)}" cy="{BH + 27}" r="4.5" fill="{scolor}"/>'
        + T(chx + 26, BH + 31.5, chip, 12, FG) + "</g>"
    )
    socials = [(kind, handle or user.get("username", "")) for kind, handle in SOCIALS]
    sws = [width(h, 11.5) + 36 for _, h in socials]
    sx = W - 24 - sum(sws) - 8 * (len(sws) - 1)
    col_left = min(chx, sx)
    for k, ((kind, handle), sw) in enumerate(zip(socials, sws)):
        b.append(
            f'<g class="rise" style="animation-delay:{fx(.25 + k * .08)}s">'
            f'<rect x="{fx(sx)}" y="{BH + 50}" width="{fx(sw)}" height="26" rx="13" fill="{CARD}" stroke="{BORDER}"/>'
            f'<g transform="translate({fx(sx + 11)} {BH + 56}) scale(.64)">{ICONS[kind](SOCIAL_COLORS[kind])}</g>'
            + T(sx + 30, BH + 67, handle, 11.5, FG) + "</g>"
        )
        sx += sw + 8

    # name, server tag, handle, location
    x0 = 158
    room = col_left - x0 - 16
    tag = guild.get("tag") if show_tag else None
    tag_w = width(tag, 12) + (34 if imgs["badge"] else 18) if tag else 0
    name = fit(user.get("global_name") or user.get("username", ""), 28, room - (tag_w + 14 if tag else 0))
    nw = width(name, 28)
    defs += (
        f'<linearGradient id="name" gradientUnits="userSpaceOnUse" x1="{x0}" x2="{fx(x0 + max(nw, 60))}" y1="0" y2="0" spreadMethod="repeat">'
        f'<stop offset="0" stop-color="{MINT}"/><stop offset=".33" stop-color="{PINK}"/>'
        f'<stop offset=".66" stop-color="{LAV}"/><stop offset="1" stop-color="{MINT}"/>'
        f'<animateTransform attributeName="gradientTransform" type="translate" from="0 0" to="{fx(max(nw, 60))} 0" '
        f'dur="6s" repeatCount="indefinite"/></linearGradient>'
    )
    b.append(T(x0, BH + 38, name, 28, "url(#name)", 800, attrs='class="rise"'))
    if tag:
        tx = x0 + nw + 14
        b.append(f'<g class="rise d1"><rect x="{fx(tx)}" y="{BH + 17}" width="{fx(tag_w)}" height="24" rx="8" fill="{CARD}" stroke="{BORDER}"/>')
        if imgs["badge"]:
            b.append(f'<image href="{imgs["badge"]}" x="{fx(tx + 8)}" y="{BH + 22}" width="14" height="14"/>')
        b.append(T(tx + (28 if imgs["badge"] else 9), BH + 33.5, tag, 12, FG, 700) + "</g>")

    handle = "@" + user.get("username", "")
    line2 = T(x0, BH + 62, handle, 13, MUTED)
    lx = x0 + width(handle, 13) + 18
    line2 += f'<circle cx="{fx(lx - 9)}" cy="{BH + 57.5}" r="1.6" fill="{GREY}"/>'
    line2 += pin(lx, BH + 50.5, PINK) + T(lx + 16, BH + 62, LOCATION, 13, MUTED)
    b.append(f'<g class="rise d2">{line2}</g>')

    if custom and (custom.get("state") or custom_emoji):
        cxx = x0
        parts = ""
        if imgs["emoji"]:
            parts += f'<image href="{imgs["emoji"]}" x="{cxx}" y="{BH + 73}" width="16" height="16"/>'
            cxx += 22
        elif custom_emoji.get("name"):
            parts += T(cxx, BH + 86, custom_emoji["name"], 14, FG)
            cxx += 24
        if custom.get("state"):
            parts += T(cxx, BH + 86, fit(custom["state"], 13, col_left - cxx - 16), 13, FG)
        b.append(f'<g class="rise d3">{parts}</g>')

    # the panel
    px, pw = 24, W - 48
    defs += (
        f'<clipPath id="pn"><rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="16"/></clipPath>'
        f'<linearGradient id="sh" gradientUnits="userSpaceOnUse" x1="{px}" x2="{px + pw}" y1="0" y2="0" spreadMethod="repeat">'
        f'<stop offset="0" stop-color="{MINT}" stop-opacity="0"/><stop offset=".5" stop-color="{PINK}"/>'
        f'<stop offset="1" stop-color="{MINT}" stop-opacity="0"/>'
        f'<animateTransform attributeName="gradientTransform" type="translate" from="0 0" to="{pw} 0" dur="6s" repeatCount="indefinite"/>'
        f'</linearGradient>'
        f'<linearGradient id="bar" x1="0" x2="1"><stop offset="0" stop-color="{MINT}"/><stop offset="1" stop-color="{PINK}"/></linearGradient>'
        f'<clipPath id="art"><rect x="{px + 16}" y="{py + 16}" width="68" height="68" rx="12"/></clipPath>'
    )
    b.append(f'<g class="rise d3"><rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="16" fill="{CARD}" stroke="{BORDER}"/>')
    b.append(f'<g clip-path="url(#pn)"><rect x="{px}" y="{py}" width="{pw}" height="2" fill="url(#sh)"/></g>')
    tx = px + 100
    room = pw - 100 - 24
    if act:
        if imgs["image"]:
            b.append(f'<image href="{imgs["image"]}" x="{px + 16}" y="{py + 16}" width="68" height="68" '
                     f'preserveAspectRatio="xMidYMid slice" clip-path="url(#art)"/>')
        else:
            b.append(f'<rect x="{px + 16}" y="{py + 16}" width="68" height="68" rx="12" fill="{BG2}"/>'
                     f'<use href="#leaf" fill="{MINT}" transform="translate({px + 36} {py + 36}) scale(2.3)"/>')
        if imgs["small"]:
            sx, sy = px + 78, py + 78
            defs += f'<clipPath id="sm"><circle cx="{sx}" cy="{sy}" r="11"/></clipPath>'
            b.append(f'<circle cx="{sx}" cy="{sy}" r="14" fill="{CARD}"/>'
                     f'<image href="{imgs["small"]}" x="{sx - 11}" y="{sy - 11}" width="22" height="22" clip-path="url(#sm)"/>')
        right = ""
        if act["music"]:
            right = ""
            b.append(equalizer(px + pw - 40, py + 32, MINT))
        elif act.get("start"):
            right = since(act["start"])
            b.append(T(px + pw - 20, py + 32, right, 12, GREY, 400, "end"))
        b.append(T(tx, py + 32, fit(act["label"], 12, room - width(right, 12) - 40), 12, MINT, 700))
        b.append(T(tx, py + 54, fit(act["title"], 16, room), 16, FG, 700))
        if act["music"] and act.get("start") and act.get("end") and act["end"] > act["start"]:
            total = (act["end"] - act["start"]) / 1000
            done = min(max(time.time() - act["start"] / 1000, 0), total)
            length = clock(total)
            b.append(T(tx, py + 73, fit(act["line2"], 13, room - width(length, 12) - 16), 13, MUTED))
            b.append(T(px + pw - 20, py + 73, length, 12, GREY, 400, "end"))
            bw = pw - 100 - 20
            w0 = bw * done / total
            b.append(f'<rect x="{tx}" y="{py + 83}" width="{bw}" height="4" rx="2" fill="{BORDER}"/>')
            b.append(f'<rect x="{tx}" y="{py + 83}" width="{fx(w0)}" height="4" rx="2" fill="url(#bar)">'
                     f'<animate attributeName="width" from="{fx(w0)}" to="{bw}" dur="{fx(max(total - done, .1))}s" fill="freeze"/></rect>')
        else:
            if act.get("line2"):
                b.append(T(tx, py + 73, fit(act["line2"], 13, room), 13, MUTED))
            if act.get("line3"):
                b.append(T(tx, py + 90, fit(act["line3"], 12, room), 12, GREY))
        if act.get("more"):
            b.append(T(px + pw - 20, py + 90, f"+{act['more']} more", 11, GREY, 400, "end"))
    else:
        b.append(f'<rect x="{px + 16}" y="{py + 16}" width="68" height="68" rx="12" fill="{BG2}"/>'
                 f'<g transform="translate({px + 36} {py + 36})"><g class="sway"><use href="#leaf" fill="{MINT}" transform="scale(2.3)"/></g></g>')
        if status == "offline":
            title, sub = "offline right now", "come back later"
        else:
            title, sub = "nothing running right now", "probably writing Python"
        b.append(T(tx, py + 46, title, 16, FG, 700))
        b.append(T(tx, py + 68, sub, 13, MUTED))
    b.append("</g>")

    css = (
        f".br{{animation:br 7s ease-in-out infinite}}.d2{{animation-delay:-3.5s}}.d3{{animation-delay:-2s}}"
        f"@keyframes br{{0%,100%{{opacity:.55}}50%{{opacity:1}}}}"
        f".rise{{animation:rise .9s {EASE} both}}.rise.d1{{animation-delay:.1s}}.rise.d2{{animation-delay:.2s}}.rise.d3{{animation-delay:.3s}}"
        f"@keyframes rise{{from{{opacity:0;transform:translateY(8px)}}to{{opacity:1;transform:none}}}}"
        f".sway{{transform-box:fill-box;transform-origin:0 100%;animation:sw 4s ease-in-out infinite}}"
        f"@keyframes sw{{0%,100%{{transform:rotate(0)}}50%{{transform:rotate(-8deg)}}}}"
    )
    title = f"{user.get('global_name') or user.get('username')} on Discord: {sword}"
    if act:
        title += f", {act['label']} {act['title']}"
    return page(W, H, title, "".join(b), css, defs)


def error_card(message):
    rnd = random.Random(42)
    H = BH + 90
    body, defs = banner(rnd, None)
    defs += PETAL + LEAF
    b = [f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="18" fill="{BG}" stroke="{BORDER}"/>', body,
         T(W / 2, BH + 30, "Discord card", 16, FG, 700, "middle"),
         T(W / 2, BH + 56, message, 13, MUTED, 400, "middle")]
    return page(W, H, "Discord card: " + message, "".join(b), "", defs)


def render():
    try:
        p = presence()
    except LookupError as e:
        if str(e) == "user_not_monitored":
            return error_card("join discord.gg/lanyard so this card can see you")
        return error_card("Lanyard said: " + str(e))
    except Exception:
        return error_card("can't reach Discord right now")
    return card(p)
