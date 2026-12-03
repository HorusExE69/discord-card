# discord-card

My Discord presence as a live SVG card for my [GitHub profile](https://github.com/HorusExE69), in the green and pink Verdant palette.

Every request reads my presence from [Lanyard](https://github.com/Phineas/lanyard) and draws the card again: status, what I'm playing or listening to, my server tag, and a progress bar for music.

## Run it

```bash
pip install fonttools
python3 dev.py
```

Then open http://127.0.0.1:8766.

## Deploy

Import the repo in [Vercel](https://vercel.com/new) and deploy, nothing to configure. `app.py` is a plain WSGI app, so every path returns the card.

## Make it yours

- Change `DISCORD_ID` and `LOCATION` at the top of `card.py`, and join [the Lanyard server](https://discord.gg/lanyard) with that account.
- Drop a banner in `assets/banner.jpg` (or .png, .webp, .gif), about 840x180. Without one, the card draws petals on a dark gradient.

The font is JetBrains Mono (SIL Open Font License, see `assets/fonts/OFL.txt`).
