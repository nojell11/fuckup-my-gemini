#!/usr/bin/env python3
"""
Automatic 100% login-free Royalty-Free Music & SFX fetcher (Mixkit.co) for `editorial-motion`.
Usage:
  python fetch_audio.py music --query dramatic --limit 2 --out D:\Channel\_assets\music
  python fetch_audio.py sfx   --query whoosh   --limit 3 --out D:\Channel\_assets\sfx
"""
import argparse
import os
import re
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"

MUSIC_MOODS = {
    "dramatic", "cinematic", "uplifting", "happy", "sad", "romantic",
    "calm", "dark", "epic", "energetic", "funky", "mysterious", "suspense",
}


def fetch_html(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8", "ignore")


def download_file(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r, open(dest, "wb") as f:
        f.write(r.read())
    return os.path.exists(dest) and os.path.getsize(dest) > 2000


def main():
    ap = argparse.ArgumentParser(description="Fetch login-free royalty-free Music & SFX from Mixkit")
    ap.add_argument("kind", choices=["music", "sfx"], help="Type of audio to fetch")
    ap.add_argument("--query", required=True, help="Mood/genre for music (e.g. dramatic, calm, funky) or SFX keyword (e.g. whoosh, paper, pop, click, boom)")
    ap.add_argument("--limit", type=int, default=2, help="Max files to download")
    ap.add_argument("--out", default=None, help="Output directory")
    args = ap.parse_args()

    out_dir = args.out or (r"D:\Channel\_assets\music" if args.kind == "music" else r"D:\Channel\_assets\sfx")
    os.makedirs(out_dir, exist_ok=True)
    slug = re.sub(r"[^a-z0-9-]+", "-", args.query.strip().lower()).strip("-")

    if args.kind == "music":
        urls_to_try = [
            f"https://mixkit.co/free-stock-music/mood/{slug}/" if slug in MUSIC_MOODS else f"https://mixkit.co/free-stock-music/tag/{slug}/",
            f"https://mixkit.co/free-stock-music/{slug}/",
            "https://mixkit.co/free-stock-music/",
        ]
        pattern = r'https://assets\.mixkit\.co/music/\d+/\d+\.mp3'
    else:
        urls_to_try = [
            f"https://mixkit.co/free-sound-effects/{slug}/",
            f"https://mixkit.co/free-sound-effects/discover/{slug}/",
        ]
        pattern = r'https://assets\.mixkit\.co/active_storage/sfx/\d+/\d+-preview\.mp3'

    found = []
    used_url = ""
    for u in urls_to_try:
        try:
            html = fetch_html(u)
            matches = []
            for m in re.findall(pattern, html):
                if m not in matches:
                    matches.append(m)
            if matches:
                found = matches
                used_url = u
                break
        except Exception:
            continue

    if not found:
        print(f"No Mixkit {args.kind} found for query '{args.query}'. Try a simpler single keyword (e.g. dramatic, calm, whoosh, pop, click, paper).")
        return

    downloaded = []
    for audio_url in found[: args.limit]:
        track_id = re.search(r"/(\d+)(?:-preview)?\.mp3$", audio_url).group(1)
        dest = os.path.join(out_dir, f"mixkit_{args.kind}_{slug}_{track_id}.mp3")
        if download_file(audio_url, dest):
            sz_kb = round(os.path.getsize(dest) / 1024, 1)
            downloaded.append(dest)
            print(f"OK {dest} ({sz_kb} KB) <- {audio_url}")

    print(f"DONE: {len(downloaded)} {args.kind} file(s) from {used_url}")


if __name__ == "__main__":
    main()
