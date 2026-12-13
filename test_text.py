r"""Tests for the text rules that pick which song is searched and when lines show.
Run:  .venv\Scripts\python.exe -m pytest   (or just: .venv\Scripts\python.exe test_text.py)"""
from ascii_lyrics import clean_meta, parse_lrc, strip_accents

CHROME = "Chrome"


def test_youtube_titles_are_cleaned():
    cases = [
        (("Damso - Coeur en miettes (Clip officiel)", "Damso Officiel"), ("Coeur en miettes", "Damso")),
        (("Queen – Bohemian Rhapsody (Official Video Remastered)", "Queen Official"), ("Bohemian Rhapsody", "Queen")),
        (("Love Me Not", "Ravyn Lenae - Topic"), ("Love Me Not", "Ravyn Lenae")),
        (("Blinding Lights", "TheWeekndVEVO"), ("Blinding Lights", "TheWeeknd")),
        (("Stromae - Alors on danse [Lyrics]", "Lyrics Hub"), ("Alors on danse", "Stromae")),
        (("Mark Ronson - Uptown Funk (Official Video) ft. Bruno Mars", "MarkRonsonVEVO"), ("Uptown Funk", "Mark Ronson")),
    ]
    for (title, artist), want in cases:
        assert clean_meta(title, artist, CHROME) == want, (title, artist)
    # Firefox registers with Windows as a 16-hex-char id
    assert clean_meta("Damso - Coeur en miettes (Clip officiel)", "Damso Officiel", "308046B0AF4A39CB") == \
        ("Coeur en miettes", "Damso")


def test_music_apps_are_left_alone():
    # a ' - ' in a real song title must not be read as 'Artist - Title'
    assert clean_meta("Bohemian Rhapsody - Remastered 2011", "Queen", "Deezer.Deezer") == \
        ("Bohemian Rhapsody - Remastered 2011", "Queen")
    assert clean_meta("Die With A Smile", "Lady Gaga", "SpotifyAB.SpotifyMusic!Spotify") == \
        ("Die With A Smile", "Lady Gaga")


def test_lrc_parsing():
    lrc = "[ar:Someone]\n[00:01.00]first\n[01:02.50][01:10]chorus\n\n[00:30.5]"
    assert parse_lrc(lrc) == [(1.0, "first"), (30.5, ""), (62.5, "chorus"), (70.0, "chorus")]


def test_accents():
    assert strip_accents("Café déjà vu, ça va’") == "Cafe deja vu, ca va'"
    assert strip_accents("夜に駆ける") == "夜に駆ける"     # Japanese untouched


def test_lyrics_cache():
    import os
    import tempfile
    from pathlib import Path
    import ascii_lyrics as a
    hit = {"syncedLyrics": "[00:01.00]hello", "plainLyrics": "hello"}
    real_dir, real_get, real_replace = a.CACHE_DIR, a._get, os.replace
    try:
        a.CACHE_DIR = Path(tempfile.mkdtemp())
        a._get = lambda url: [hit]
        cf = a.CACHE_DIR / "Artist-Song.json"
        cf.write_text('{"syncedLyrics": "[00:0', "utf-8")              # half-written file
        assert a.fetch_lyrics("Song", "Artist", "", 0)[0] == [(1.0, "hello")]
        cf.write_text('{"syncedLyrics": "[00:05.00]old"}', "utf-8")    # cached, possibly wrong
        assert a.fetch_lyrics("Song", "Artist", "", 0, force=True)[0] == [(1.0, "hello")]

        def locked(*_):
            raise PermissionError
        os.replace = locked                                            # saving fails
        cf.unlink()
        assert a.fetch_lyrics("Song", "Artist", "", 0)[0] == [(1.0, "hello")]
    finally:
        a.CACHE_DIR, a._get, os.replace = real_dir, real_get, real_replace


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("all tests passed")
