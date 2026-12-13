# ascii-lyrics

Play a song on Spotify and your terminal sings along. ascii-lyrics finds the track you're playing, pulls its synced lyrics and shows each line in big block letters, right on time. The album cover sits on the left and a spectrum bar reacts to whatever comes out of your speakers.

Windows only. It reads the "now playing" info Windows already shows in the volume popup, so it works with Spotify, YouTube in a browser, and most other players.

![ascii-lyrics with the amber theme and rain on](docs/screenshot.png)

![a galloping ASCII horse next to the lyrics, phosphor theme](docs/screenshot-horse.png)

<sub>Screenshots are real output from the app, captured with a made-up demo track.</sub>

## What it does

- **Synced lyrics.** Lyrics come from [LRCLIB](https://lrclib.net), a free and open lyrics database. They're cached on disk, so a song you've played before loads instantly.
- **Big block letters.** Each line gets the largest size that fits the window. Japanese, Chinese and Korean lines are drawn with Windows fonts in the same block style.
- **8 transitions** between lines: scramble, old-TV switch-off, typewriter, slide, neon flicker, particles, beat sync, and auto, which picks a style based on how loud the song is.
- **Album cover and colors.** The cover is drawn in the terminal next to the lyrics. Pick from 7 color themes, one of which takes its color from the cover.
- **Things to press:** make the lyrics jump out of the screen, start the rain, send a glowing bird across the screen, or a racehorse galloping by.
- **YouTube cleanup.** Titles like "Artist - Song (Official Video)" get cleaned up before the lyrics search.

## Install

You need Windows 10 or 11 and Python 3.12.

```bat
git clone https://github.com/Sparkyy6/ascii-lyrics.git
cd ascii-lyrics
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

Then double-click `run.bat`, or run `.venv\Scripts\python ascii_lyrics.py`.

Use Windows Terminal and make the window big. Everything scales with the window size.

## Keys

| Key | What it does |
|---|---|
| `1` to `8` | pick a transition style |
| `t` | next transition style |
| `c` | next color theme |
| `Space` | make the lyrics jump |
| `r` | rain on or off |
| `o` | send a bird across the screen |
| `h` | send a horse galloping by |
| `+` / `-` | show lyrics 0.1 s later or earlier, if they're out of sync |
| `0` | reset the timing |
| `l` | search the lyrics again (skips the cache) |
| `q` | quit |

Your theme and transition choice are remembered between runs.

## Transition styles

| # | Name | What you see |
|---|---|---|
| 1 | scramble | the old line turns to dust, the new one decodes from random symbols |
| 2 | crt | the old line flattens into a glowing scan line and the new one opens out of it |
| 3 | typewriter | backspace, then the new line types itself out with a cursor |
| 4 | slide | the old line is pushed up and out, the new one slides in from below |
| 5 | neon | the new line flickers on like a neon tube, one letter at a time |
| 6 | particles | the old letters burst into dots that fly into the new letters |
| 7 | beat sync | the change waits for the next bass hit, then cuts in white-hot |
| 8 | auto | quiet parts get neon or typewriter, loud parts get particles or scramble |

## Known limits

- Lyrics only show if LRCLIB has them. Very new or niche songs are often missing. If a song shows no lyrics, press `l` to search again.
- Music videos on YouTube often have an intro the album version doesn't have, so lyrics can be a few seconds off. Fix it with `+` and `-`.
- Ads are treated like songs, so you'll see the ad's title for a moment.
- The spectrum needs sound coming out of your default audio output. If you switch to headphones, it follows within a few seconds.

## How it works

Everything is in one file, `ascii_lyrics.py`.

- **Song:** read from the Windows media session through `winrt`.
- **Lyrics:** fetched from LRCLIB and cached in `%LOCALAPPDATA%\ascii-lyrics\cache`.
- **Sound:** your speakers are recorded through WASAPI loopback (`PyAudioWPatch`) and turned into a spectrum with `numpy`.
- **Letters:** `pyfiglet`, with `Pillow` for the cover and for fonts the block alphabet doesn't cover.

Run the tests with:

```bat
.venv\Scripts\python test_text.py
```
