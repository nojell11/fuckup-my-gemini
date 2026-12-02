#!/usr/bin/env python3
"""
Automatic login-free TextureLabs.org fetcher for the `editorial-motion` skill (v13).
ZERO SILENT FALLBACK:
  - Never generates synthetic PIL noise or placeholder textures.
  - On HTTP error, SiteGround/Cloudflare captcha, empty search, or corrupt download,
    writes BLOCKED.json with exact technical reason + explicit user options and exits
    with EXIT_BLOCKED (42).
Usage:
  python fetch_texturelabs.py --query paper --limit 3 --out ./assets/textures/paper
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse

EXIT_BLOCKED = 42

CAPTCHA_MARKERS = (
    "sg-captcha",
    "sgcaptcha",
    "/.well-known/sgcaptcha",
    "cf-challenge",
    "just a moment...",
    "checking your browser",
    "access denied",
)


def curl_cmd():
    return "curl.exe" if os.name == "nt" and shutil.which("curl.exe") else "curl"


def fetch_response(url):
    """Return (http_status, headers_text, body_text, error_msg)."""
    cmd = [
        curl_cmd(),
        "-sL",
        "--max-time", "20",
        "-D", "-",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, check=False)
    except OSError as exc:
        return 0, "", "", f"curl execution failed: {exc}"
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "ignore").strip()
        return 0, "", "", f"curl exited {proc.returncode}: {err or 'network error'}"

    raw = proc.stdout.decode("utf-8", "ignore")
    parts = re.split(r"\r?\n\r?\n", raw)
    # Handle redirect chains where multiple HTTP header blocks precede the final body
    header_blocks = []
    body_start_idx = 0
    for idx, part in enumerate(parts):
        if part.lstrip().startswith("HTTP/"):
            header_blocks.append(part)
            body_start_idx = idx + 1
        else:
            break
    headers_text = "\n\n".join(header_blocks)
    body_text = "\n\n".join(parts[body_start_idx:])
    status = 0
    for hb in header_blocks:
        m = re.search(r"HTTP/\S+\s+(\d{3})", hb)
        if m:
            status = int(m.group(1))
    return status, headers_text, body_text, None


def detect_block_reason(status, headers_text, body_text, error_msg):
    if error_msg:
        return error_msg
    combined = (headers_text + "\n" + body_text[:4000]).lower()
    for marker in CAPTCHA_MARKERS:
        if marker in combined:
            return f"HTTP {status} bot/captcha challenge detected ({marker})"
    if status == 202:
        return "HTTP 202 Accepted challenge response (non-HTML catalog page)"
    if status >= 400 or status == 0:
        return f"HTTP {status} error from TextureLabs.org"
    return None


def is_valid_image_file(dest):
    if not os.path.exists(dest) or os.path.getsize(dest) <= 5000:
        return False
    with open(dest, "rb") as fh:
        head = fh.read(16)
    # JPEG (FF D8 FF), PNG (89 50 4E 47), WEBP (RIFF....WEBP)
    return (
        head.startswith(b"\xff\xd8\xff")
        or head.startswith(b"\x89PNG\r\n\x1a\n")
        or (head.startswith(b"RIFF") and head[8:12] == b"WEBP")
    )


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def download_file(url, dest):
    proc = subprocess.run(
        [curl_cmd(), "-sL", "--max-time", "30", "-o", dest, url],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0 or not is_valid_image_file(dest):
        if os.path.exists(dest):
            try:
                os.remove(dest)
            except OSError:
                pass
        return False
    return True


def write_blocked_report(blocked_path, *, query, url, http_status, reason, out_dir):
    payload = {
        "status": "BLOCKED",
        "exit_code": EXIT_BLOCKED,
        "stage": "fetch_texturelabs",
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "query": query,
        "url": url,
        "http_status": http_status,
        "reason": reason,
        "out_dir": os.path.abspath(out_dir),
        "silent_fallback_prohibited": True,
        "options": [
            {
                "id": "A",
                "label": "Use verified pre-downloaded TextureLabs local archive (e.g. D:\\Channel\\_assets\\textures\\)",
                "registry_status": "real",
            },
            {
                "id": "B",
                "label": "Manually download genuine textures from https://texturelabs.org/ in a browser and place into the local textures folder",
                "registry_status": "real",
            },
            {
                "id": "C",
                "label": "Approve a specific alternate real photographic CC0 texture source (must be recorded as USER_APPROVED_FALLBACK)",
                "registry_status": "USER_APPROVED_FALLBACK",
            },
        ],
    }
    os.makedirs(os.path.dirname(os.path.abspath(blocked_path)), exist_ok=True)
    with open(blocked_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
        fh.write("\n")
    return payload


def main():
    ap = argparse.ArgumentParser(description="Fetch free textures from TextureLabs.org (fail-closed, zero silent fallback)")
    ap.add_argument("--query", required=True, help="Search keyword (e.g., paper, wood, halftone, film, grunge)")
    ap.add_argument("--limit", type=int, default=3, help="Max textures to download")
    ap.add_argument("--out", default=None, help="Output directory (default: ./assets/textures)")
    ap.add_argument("--blocked-out", default=None, help="Path to write BLOCKED.json on failure (default: <out>/BLOCKED.json)")
    args = ap.parse_args()

    out_dir = args.out or os.path.join(os.getcwd(), "assets", "textures")
    os.makedirs(out_dir, exist_ok=True)
    blocked_path = args.blocked_out or os.path.join(out_dir, "BLOCKED.json")

    q = urllib.parse.quote_plus(args.query)
    search_url = f"https://texturelabs.org/?s={q}"
    status, headers_text, html, err = fetch_response(search_url)
    block_reason = detect_block_reason(status, headers_text, html, err)
    if block_reason:
        write_blocked_report(
            blocked_path,
            query=args.query,
            url=search_url,
            http_status=status,
            reason=block_reason,
            out_dir=out_dir,
        )
        print(f"[BLOCKED] TextureLabs fetch failed: {block_reason}", file=sys.stderr)
        print(f"[BLOCKED] Wrote {blocked_path}. STOP and ask user to select an explicit option (zero silent fallback).", file=sys.stderr)
        sys.exit(EXIT_BLOCKED)

    # Extract texture detail page links
    pages = []
    for u in re.findall(r'https://texturelabs\.org/textures/[a-zA-Z0-9_-]+/', html):
        if u not in pages:
            pages.append(u)

    if not pages:
        reason = f"No TextureLabs detail pages found for query {args.query!r} (HTTP {status})"
        write_blocked_report(
            blocked_path,
            query=args.query,
            url=search_url,
            http_status=status,
            reason=reason,
            out_dir=out_dir,
        )
        print(f"[BLOCKED] {reason}", file=sys.stderr)
        print(f"[BLOCKED] Wrote {blocked_path}. STOP and ask user (zero silent fallback).", file=sys.stderr)
        sys.exit(EXIT_BLOCKED)

    downloaded = []
    last_detail_block = None
    last_detail_status = status
    for page_url in pages:
        if len(downloaded) >= args.limit:
            break
        p_status, p_headers, p_html, p_err = fetch_response(page_url)
        p_block = detect_block_reason(p_status, p_headers, p_html, p_err)
        if p_block:
            last_detail_block = p_block
            last_detail_status = p_status
            continue
        slug = page_url.rstrip("/").split("/")[-1]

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

        candidates.sort(key=lambda u: (0 if "texturelabs_" in u.lower() else 1, 0 if slug[:6].lower() in u.lower() else 1))
        if not candidates:
            continue

        img_url = candidates[0]
        ext = os.path.splitext(urllib.parse.urlparse(img_url).path)[1] or ".jpg"
        dest = os.path.join(out_dir, f"tl_{args.query}_{slug}{ext}")
        if download_file(img_url, dest):
            sz_kb = round(os.path.getsize(dest) / 1024, 1)
            digest = sha256_file(dest)
            downloaded.append({"path": dest, "source": img_url, "page": page_url, "sha256": digest})
            print(f"OK {dest} ({sz_kb} KB, sha256={digest[:12]}) <- {img_url}")

    if not downloaded:
        detail_suffix = f" (last detail error: {last_detail_block})" if last_detail_block else ""
        reason = f"0 valid texture images downloaded for query {args.query!r} from {len(pages)} TextureLabs page(s){detail_suffix}"
        write_blocked_report(
            blocked_path,
            query=args.query,
            url=search_url,
            http_status=last_detail_status if last_detail_block else status,
            reason=reason,
            out_dir=out_dir,
        )
        print(f"[BLOCKED] {reason}", file=sys.stderr)
        print(f"[BLOCKED] Wrote {blocked_path}. STOP and ask user (zero silent fallback).", file=sys.stderr)
        sys.exit(EXIT_BLOCKED)

    if os.path.exists(blocked_path):
        try:
            os.remove(blocked_path)
        except OSError:
            pass
    print(f"DONE: {len(downloaded)} real TextureLabs texture(s) saved to {out_dir}")


if __name__ == "__main__":
    main()
