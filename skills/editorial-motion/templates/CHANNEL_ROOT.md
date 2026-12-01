# Channel Root Configuration (`CHANNEL_ROOT`)

Private per-channel data (`channel_bible.json`, `video_ledger.json`, `voice/`, `videos/`) MUST live strictly **outside the git repository** under `CHANNEL_ROOT` (`Channel/` remains listed in `.gitignore` as a defense-in-depth safeguard only).

- **Default in Google Colab:** `/content/drive/MyDrive/Channel` (persists across Colab runtime recycles). If Colab is detected (`/content` exists) and Google Drive is **not mounted yet**, `channel_manager.py` raises an error instructing you to run `drive.mount('/content/drive')` rather than silently falling back to ephemeral home storage.
- **Override (explicit):** set environment variable `CHANNEL_ROOT=/path/to/Channel` or pass `--channel-root /path/to/Channel` to `channel_manager.py` and `check_script.py`.
- **Fallback outside Colab (local dev / non-Drive):** require `CHANNEL_ROOT` (or `--channel-root`), or default to a user-level directory **outside the git repo** (e.g. `~/editorial-motion-channels`). **NEVER** default to `<repo_root>/Channel` or store private channel workspaces inside the git working tree.
