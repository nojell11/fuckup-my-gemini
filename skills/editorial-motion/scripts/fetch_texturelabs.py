#!/usr/bin/env python3
"""
Automatic login-free TextureLabs.org fetcher for the `editorial-motion` skill.
Usage:
  python fetch_texturelabs.py --query paper --limit 3 --out ./assets/textures/paper
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import urllib.parse


def curl_cmd():
    return "curl.exe" if os.name == "nt" and shutil.which("curl.exe") else "curl"


def fetch_text(url):
    return subprocess.check_output(
        [curl_cmd(), "-sL", "--max-time", "20", url]
    ).decode("utf-8", "ignore")


def download_file(url, dest):
    subprocess.run(
        [curl_cmd(), "-sL", "--max-time", "30", "-o", dest, url],
        check=True,
    )
    return os.path.exists(dest) and os.path.getsize(dest) > 5000


def main():
    ap = argparse.ArgumentParser(description="Fetch free textures from TextureLabs.org")
    ap.add_argument("--query", required=True, help="Search keyword (e.g., paper, wood, halftone, film, grunge)")
    ap.add_argument("--limit", type=int, default=3, help="Max textures to download")
    ap.add_argument("--out", default=None, help="Output directory (default: ./assets/textures)")
    args = ap.parse_args()

    out_dir = args.out or os.path.join(os.getcwd(), "assets", "textures")
    os.makedirs(out_dir, exist_ok=True)
    q = urllib.parse.quote_plus(args.query)
    search_url = f"https://texturelabs.org/?s={q}"
    html = fetch_text(search_url)

    # Extract texture detail page links
    pages = []
    for u in re.findall(r'https://texturelabs\.org/textures/[a-zA-Z0-9_-]+/', html):
        if u not in pages:
            pages.append(u)

    if not pages:
        print(f"No TextureLabs results found for query: {args.query}")
        sys.exit(0)

    downloaded = []
    for page_url in pages:
        if len(downloaded) >= args.limit:
            break
        p_html = fetch_text(page_url)
        slug = page_url.rstrip("/").split("/")[-1]

        # Find Texturelabs upload images (prefer full/large/medium/small Texturelabs_ assets, skip icons/thumbnails)
        imgs = re.findall(
            r'https://texturelabs\.org/wp-content/uploads/[^"\'\s<>]+\.(?:jpg|jpeg|png)',
            p_html,
            flags=re.IGNORECASE,
        )
        candidates = []
        for img in imgs:
            low = img.lower()
            if any(skip in low for skip in ["cropped-tlcircle", "thumbnail", "180x180", "192x192", "32x32", "270x270", "logo"]):
                continue
            if img not in candidates:
                candidates.append(img)

        # Prefer images matching slug or starting with Texturelabs_
        candidates.sort(key=lambda u: (0 if "texturelabs_" in u.lower() else 1, 0 if slug[:6].lower() in u.lower() else 1))
        if not candidates:
            continue

        img_url = candidates[0]
        ext = os.path.splitext(urllib.parse.urlparse(img_url).path)[1] or ".jpg"
        dest = os.path.join(out_dir, f"tl_{args.query}_{slug}{ext}")
        if download_file(img_url, dest):
            sz_kb = round(os.path.getsize(dest) / 1024, 1)
            downloaded.append(dest)
            print(f"OK {dest} ({sz_kb} KB) <- {img_url}")

    print(f"DONE: {len(downloaded)} texture(s) saved to {out_dir}")


if __name__ == "__main__":
    main()
