# Channel Root Configuration (`CHANNEL_ROOT`)

Private per-channel data (`channel_bible.json`, `video_ledger.json`, `voice/`, `videos/`) MUST live outside git under `CHANNEL_ROOT` (`Channel/` is listed in `.gitignore`).

- **Default in Google Colab:** `/content/drive/MyDrive/Channel` (persists across Colab runtime recycles).
- **Override:** set environment variable `CHANNEL_ROOT=/path/to/Channel` or pass `--channel-root /path/to/Channel` to `channel_manager.py` and `check_script.py`.
- **Fallback when Drive is not mounted (local dev):** `<repo_root>/Channel` (gitignored).
