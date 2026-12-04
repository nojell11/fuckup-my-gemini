#!/usr/bin/env python3
"""
Channel Gate & Private Channel Manager (`editorial-motion`).

Deterministic CLI + library managing private channel workspaces outside git
(configured via `--channel-root` or `CHANNEL_ROOT`, defaulting to Google Drive
`/content/drive/MyDrive/Channel` when mounted or `~/editorial-motion-channels` locally).

Subcommands:
  init              Create Channel/ and all 5 platform folders (idempotent).
  scan              Read canonical channel identities from all channel_bible.json files.
  registry-rebuild  Rebuild _registry.json cache strictly from scan().
  suggest-voices    Suggest tone-matched voices from voices/voices.json without touching human.*.
  create            Create a new channel from structured answers (derives visual preset/palette/K-T).
  link              Attach a companion format folder (channel_link.json + short_overrides.json).
  validate          Audit root for corrupt bibles, orphan links, slug/account/voice collisions.
  next-video        Scaffold videos/NNN-<slug>/ with brief.md, script.json, ledger.md, publish.md.
  record-video      Append a rendered video entry to the account's unified video_ledger.json.
  resolve-account   Resolve canonical bible + unified ledger paths for an account_id.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent
REPO_ROOT = SKILL_DIR.parent.parent
DATA_DIR = SKILL_DIR / "data"
TEMPLATES_DIR = SKILL_DIR / "templates"
VIDEO_TEMPLATES_DIR = TEMPLATES_DIR / "video"
DEFAULT_VOICES_JSON = REPO_ROOT / "voices" / "voices.json"
COLAB_CONTENT_ROOT = Path("/content")
COLAB_DRIVE_ROOT = Path("/content/drive/MyDrive")
DEFAULT_LOCAL_CHANNEL_DIRNAME = "editorial-motion-channels"

PLATFORM_DIRS: dict[str, str] = {
    "youtube-long": "Youtube-Long",
    "youtube-short": "Youtube-Short",
    "tiktok": "Tiktok",
    "instagram": "Instagram",
    "facebook": "Facebook",
}
DIR_TO_PLATFORM: dict[str, str] = {v: k for k, v in PLATFORM_DIRS.items()}
VALID_PLATFORMS = tuple(PLATFORM_DIRS.keys())

BANNED_TTS_ENGINES = {"omnivoice", "omni-voice", "omni_voice"}
REQUIRED_BIBLE_FIELDS = (
    "account_id",
    "channel_id",
    "platform",
    "home",
    "niche",
    "voice_persona",
    "voice_profile",
    "allowed_structures",
    "palette",
    "font_sets",
    "allowed_k_codes",
    "allowed_t_codes",
    "banned_patterns",
)

# Visual derivation defaults keyed by style preset (from references/style_presets.md)
PRESET_DERIVATIONS: dict[str, dict[str, Any]] = {
    "vox-editorial-grid": {
        "palette": {
            "archival-cream-crimson": {"bg": "#F2EBDC", "ink": "#1C1917", "accents": ["#DC2626", "#FDE047", "#2563EB"]},
            "blueprint-navy-cyan": {"bg": "#070D19", "ink": "#F8FAFC", "accents": ["#38BDF8", "#FDE047"]},
        },
        "font_sets": ["set-a-grotesque-serif", "set-b-slab-mono"],
        "allowed_k_codes": ["K01", "K02", "K03", "K05", "K07", "K08", "K10", "K14", "K15", "K16", "K21", "K25", "K28"],
        "allowed_t_codes": ["T01", "T03", "T05", "T11", "T13", "T16", "T20", "T25", "T29", "T37"],
    },
    "retro-cutout-desk": {
        "palette": {
            "desk-walnut-yellow": {"bg": "#231912", "ink": "#F8FAFC", "accents": ["#FACC15", "#D97706"]},
            "archival-cream-crimson": {"bg": "#F2EBDC", "ink": "#1C1917", "accents": ["#DC2626", "#FACC15", "#D97706"]},
        },
        "font_sets": ["set-a-grotesque-serif", "set-c-condensed-script"],
        "allowed_k_codes": ["K01", "K02", "K04", "K05", "K06", "K09", "K10", "K11", "K15", "K17", "K21", "K24", "K28"],
        "allowed_t_codes": ["T01", "T03", "T05", "T11", "T12", "T14", "T15", "T20", "T23", "T27"],
    },
    "monochrome-archival": {
        "palette": {
            "monochrome-sepia-gold": {"bg": "#090908", "ink": "#F8F4E8", "accents": ["#FACC15", "#C6AE80"]},
            "cosmos-obsidian-gold": {"bg": "#02040A", "ink": "#FCF9F2", "accents": ["#FDE047", "#38BDF8"]},
        },
        "font_sets": ["set-a-grotesque-serif", "set-b-slab-mono"],
        "allowed_k_codes": ["K01", "K02", "K06", "K08", "K10", "K11", "K12", "K14", "K17", "K18", "K19", "K24", "K25", "K27"],
        "allowed_t_codes": ["T03", "T05", "T11", "T12", "T15", "T16", "T20", "T23", "T25", "T26", "T27", "T29", "T30", "T31", "T34", "T36", "T37"],
    },
    "halftone-versus": {
        "palette": {
            "cobalt-halftone-red": {"bg": "#0B3BE6", "ink": "#FFFFFF", "accents": ["#EF4444", "#FACC15"]},
            "cream-halftone-red": {"bg": "#F5EFE6", "ink": "#111827", "accents": ["#EF4444", "#0B3BE6"]},
        },
        "font_sets": ["set-c-condensed-script", "set-a-grotesque-serif"],
        "allowed_k_codes": ["K03", "K05", "K07", "K08", "K10", "K14", "K15", "K21", "K25", "K28"],
        "allowed_t_codes": ["T01", "T05", "T13", "T16", "T25", "T29", "T36", "T37"],
    },
}

CANONICAL_FONT_SETS: tuple[str, ...] = (
    "set-a-grotesque-serif",
    "set-b-slab-mono",
    "set-c-condensed-script",
)

ALL_K_CODES: tuple[str, ...] = tuple(
    sorted({code for p in PRESET_DERIVATIONS.values() for code in p["allowed_k_codes"]})
)
ALL_T_CODES: tuple[str, ...] = tuple(
    sorted({code for p in PRESET_DERIVATIONS.values() for code in p["allowed_t_codes"]})
)

# Predominantly English anti-slop patterns derived from skills/humanizer/SKILL.md
DEFAULT_BANNED_PATTERNS = [
    r"\bnot\s+just\b[^.!?]{0,60}\bbut\b",
    r"\bit(?:'s|\s+is)\s+not\b[^.!?]{0,60}\bit(?:'s|\s+is)\b",
    r"\bwasn(?:'t|\s+not)\s+just\b[^.!?]{0,60}\bwas\b",
    r"\bmore\s+than\s+just\b",
    r"\bchanged\s+history\s+forever\b",
    r"\bforever\s+altered\b",
    r"\bstands\s+as\s+a\s+testament\b",
    r"\bserves\s+as\s+a\s+testament\b",
    r"\bpivotal\s+moment\b",
    r"\bdelve\s+into\b",
    r"\brich\s+tapestry\b",
    r"\bgame[-\s]?changer\b",
    r"\bunderscor(?:e|es|ing)\s+the\b",
    r"\bhighlight(?:s|ing)\s+the\s+importance\b",
    r"\bin\s+a\s+world\s+where\b",
    r"\bthe\s+rest\s+is\s+history\b",
    r"\blittle\s+did\s+(?:they|he|she|we)\s+know\b",
    r"\bwhat\s+happened\s+next\b",
    r"\bhere(?:'s|\s+is)\s+the\s+twist\b",
    r"\byou\s+won(?:'t|\s+will\s+not)\s+believe\b",
    r"\bbukan\s+sekadar\b",
    r"\bmengubah\s+segalanya\b",
]


class ChannelManagerError(Exception):
    """Deterministic validation or filesystem error in channel_manager."""


# ============================================================================
# Core path, slug, and catalog helpers
# ============================================================================

def _is_within_dir(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def is_colab_environment() -> bool:
    """Detect Google Colab runtime (via /content directory or Colab env variables)."""
    if COLAB_CONTENT_ROOT.is_dir():
        return True
    return any(
        bool(os.environ.get(var, "").strip())
        for var in ("COLAB_RELEASE_TAG", "COLAB_GPU", "COLAB_BACKEND_VERSION")
    )


def resolve_channel_root(explicit: str | Path | None = None) -> Path:
    """Resolve CHANNEL_ROOT: CLI flag > env CHANNEL_ROOT > Colab Drive > ~/editorial-motion-channels (outside repo).

    In Google Colab, if Drive is not mounted yet, raise ChannelManagerError asking the user
    to run drive.mount('/content/drive') instead of falling back to ephemeral home storage.
    """
    if explicit:
        return Path(explicit).expanduser().resolve()
    env_val = os.environ.get("CHANNEL_ROOT", "").strip()
    if env_val:
        return Path(env_val).expanduser().resolve()
    if COLAB_DRIVE_ROOT.is_dir():
        return (COLAB_DRIVE_ROOT / "Channel").resolve()
    if is_colab_environment():
        raise ChannelManagerError(
            "Google Colab environment detected (/content exists), but Google Drive is not mounted at "
            f"{COLAB_DRIVE_ROOT}. Run `from google.colab import drive; drive.mount('/content/drive')` "
            "first (or pass --channel-root / CHANNEL_ROOT explicitly) — refusing to fall back to ephemeral home storage."
        )
    local_default = (Path.home() / DEFAULT_LOCAL_CHANNEL_DIRNAME).resolve()
    if _is_within_dir(local_default, REPO_ROOT):
        raise ChannelManagerError(
            f"Default CHANNEL_ROOT {local_default} resolves inside git repo {REPO_ROOT}; "
            "set CHANNEL_ROOT or --channel-root explicitly to a directory outside the repository."
        )
    return local_default


def sanitize_slug(raw: str) -> str:
    """Sanitize a channel name or video topic into a safe kebab-case ASCII slug."""
    if not isinstance(raw, str):
        raise ChannelManagerError("Slug input must be a string.")
    s = raw.strip().lower()
    # Reject obvious path traversal attempts before stripping
    if ".." in s or "/" in s or "\\" in s:
        s = re.sub(r"[/\\]+", "-", s.replace("..", ""))
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = re.sub(r"-{2,}", "-", s).strip("-")
    if not s:
        raise ChannelManagerError(f"Cannot derive a valid non-empty slug from {raw!r}.")
    if len(s) > 64:
        s = s[:64].rstrip("-")
    return s


def platform_to_format(platform: str) -> str:
    return "long" if platform == "youtube-long" else "short"


def load_catalog(name: str, data_dir: Path = DATA_DIR) -> dict[str, Any]:
    path = data_dir / f"{name}.json"
    if not path.is_file():
        raise ChannelManagerError(f"Catalog file not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def voice_profile_signature(vp: dict[str, Any] | None) -> tuple[str, str, str] | None:
    """Canonical anti-factory uniqueness key: (engine, voice_id, normalized_blend)."""
    if not isinstance(vp, dict):
        return None
    engine = str(vp.get("engine") or "").strip().lower()
    voice_id = str(vp.get("voice_id") or "").strip()
    if not engine or not voice_id:
        return None
    blend = vp.get("blend")
    blend_norm = json.dumps(blend, sort_keys=True) if blend else ""
    return (engine, voice_id, blend_norm)


def _read_json_safe(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None, f"{path}: expected JSON object at root"
        return data, None
    except Exception as exc:
        return None, f"{path}: invalid JSON ({exc})"


def _rel_posix(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# ============================================================================
# Subcommand 1: init
# ============================================================================

def init_channel_root(channel_root: Path) -> dict[str, Any]:
    """Create Channel/ and the 5 platform subdirectories if missing (idempotent)."""
    created: list[str] = []
    existing: list[str] = []

    if not channel_root.exists():
        channel_root.mkdir(parents=True, exist_ok=True)
        created.append(".")
    else:
        existing.append(".")

    for subdir in PLATFORM_DIRS.values():
        p = channel_root / subdir
        if not p.exists():
            p.mkdir(parents=True, exist_ok=True)
            created.append(subdir)
        else:
            existing.append(subdir)

    return {
        "channel_root": str(channel_root),
        "created": created,
        "existing": existing,
        "platforms": list(PLATFORM_DIRS.values()),
    }


# ============================================================================
# Subcommand 2 & 3: scan & registry-rebuild
# ============================================================================

def scan_channels(channel_root: Path) -> dict[str, Any]:
    """
    Scan all platform subdirectories for canonical channel_bible.json identities
    and companion channel_link.json pointers. Source of truth = bible files on disk.
    """
    channels: list[dict[str, Any]] = []
    links: list[dict[str, Any]] = []
    errors: list[str] = []

    if not channel_root.exists():
        return {
            "channel_root": str(channel_root),
            "channels": [],
            "links": [],
            "errors": [],
        }

    for platform, dir_name in PLATFORM_DIRS.items():
        plat_dir = channel_root / dir_name
        if not plat_dir.is_dir():
            continue
        for entry in sorted(plat_dir.iterdir(), key=lambda p: p.name):
            if not entry.is_dir() or entry.name.startswith(".") or entry.name.startswith("_"):
                continue
            bible_path = entry / "channel_bible.json"
            link_path = entry / "channel_link.json"

            if bible_path.is_file():
                data, err = _read_json_safe(bible_path)
                if err:
                    errors.append(err)
                    continue
                assert data is not None
                rel_home = _rel_posix(entry, channel_root)
                vp = data.get("voice_profile") if isinstance(data.get("voice_profile"), dict) else {}
                ledger_path = entry / "video_ledger.json"
                video_count = 0
                if ledger_path.is_file():
                    ldata, lerr = _read_json_safe(ledger_path)
                    if lerr:
                        errors.append(lerr)
                    elif ldata is not None and isinstance(ldata.get("videos"), list):
                        video_count = len(ldata["videos"])

                vis_identity = _extract_primary_visual_identity(data)
                channels.append({
                    "account_id": data.get("account_id") or data.get("channel_id") or entry.name,
                    "channel_id": data.get("channel_id") or entry.name,
                    "name": data.get("name") or data.get("channel_id") or entry.name,
                    "slug": entry.name,
                    "platform": data.get("platform") or platform,
                    "dir_platform": platform,
                    "home": data.get("home") or rel_home,
                    "actual_rel_path": rel_home,
                    "bible_path": str(bible_path),
                    "ledger_path": str(ledger_path),
                    "niche": data.get("niche") or "",
                    "sub_niche": data.get("sub_niche") or "",
                    "tone": data.get("tone") or "",
                    "primary_palette": vis_identity[0] if vis_identity else None,
                    "primary_font_set": vis_identity[1] if vis_identity else None,
                    "voice_profile": vp,
                    "linked_accounts": list(data.get("linked_accounts") or []),
                    "video_count": video_count,
                })

            if link_path.is_file():
                ldata, err = _read_json_safe(link_path)
                if err:
                    errors.append(err)
                    continue
                assert ldata is not None
                rel_link = _rel_posix(entry, channel_root)
                overrides_path = entry / "short_overrides.json"
                if not overrides_path.is_file():
                    alt = entry / "format_overrides.json"
                    if alt.is_file():
                        overrides_path = alt
                links.append({
                    "slug": entry.name,
                    "platform": ldata.get("platform") or platform,
                    "dir_platform": platform,
                    "rel_path": rel_link,
                    "link_path": str(link_path),
                    "overrides_path": str(overrides_path) if overrides_path.is_file() else None,
                    "parent_account_id": ldata.get("parent_account_id"),
                    "parent_home": ldata.get("parent_home"),
                    "has_bible_collision": bible_path.is_file(),
                })

    # Attach discovered links onto their parent accounts for convenience
    by_acc = {c["account_id"]: c for c in channels}
    for lnk in links:
        pid = lnk.get("parent_account_id")
        if pid in by_acc:
            by_acc[pid].setdefault("discovered_links", []).append({
                "platform": lnk["platform"],
                "slug": lnk["slug"],
                "rel_path": lnk["rel_path"],
            })

    return {
        "channel_root": str(channel_root),
        "channels": channels,
        "links": links,
        "errors": errors,
    }


def rebuild_registry(channel_root: Path) -> dict[str, Any]:
    """Rebuild _registry.json purely as a cache derived from scan_channels()."""
    if not channel_root.exists():
        init_channel_root(channel_root)
    scanned = scan_channels(channel_root)
    registry = {
        "schema_version": 1,
        "cache_only": True,
        "source_of_truth": "channel_bible.json files under platform directories",
        "rebuilt_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "channel_root": str(channel_root),
        "accounts": [
            {
                "account_id": c["account_id"],
                "name": c["name"],
                "platform": c["platform"],
                "home": c["actual_rel_path"],
                "niche": c["niche"],
                "tone": c["tone"],
                "voice_profile": {
                    "engine": c["voice_profile"].get("engine"),
                    "voice_id": c["voice_profile"].get("voice_id"),
                    "expected_wps": c["voice_profile"].get("expected_wps"),
                    "blend": c["voice_profile"].get("blend"),
                },
                "linked_accounts": c.get("discovered_links", c.get("linked_accounts", [])),
                "video_count": c["video_count"],
            }
            for c in scanned["channels"]
        ],
        "links": [
            {
                "platform": l["platform"],
                "slug": l["slug"],
                "rel_path": l["rel_path"],
                "parent_account_id": l["parent_account_id"],
                "parent_home": l["parent_home"],
            }
            for l in scanned["links"]
        ],
        "scan_errors": scanned["errors"],
    }
    reg_path = channel_root / "_registry.json"
    _write_json(reg_path, registry)
    return {"registry_path": str(reg_path), "registry": registry}


# ============================================================================
# Voice suggestion (reads voices/voices.json strictly read-only)
# ============================================================================

def resolve_default_voices_json(explicit: str | Path | None = None) -> Path:
    """Resolve voices/voices.json: explicit flag > env VOICES_JSON > repo-relative > CWD ancestors."""
    if explicit:
        return Path(explicit).expanduser().resolve()
    env_val = os.environ.get("VOICES_JSON", "").strip()
    if env_val:
        return Path(env_val).expanduser().resolve()
    if DEFAULT_VOICES_JSON.is_file():
        return DEFAULT_VOICES_JSON
    cwd = Path.cwd().resolve()
    for base in (cwd, *cwd.parents):
        cand = base / "voices" / "voices.json"
        if cand.is_file():
            return cand
    return DEFAULT_VOICES_JSON


def suggest_voices_for_tone(
    tone_id: str,
    channel_root: Path,
    voices_json_path: Path | None = None,
    data_dir: Path = DATA_DIR,
    limit: int = 3,
) -> dict[str, Any]:
    """
    Map tone -> candidate voices strictly from voices/voices.json:
    - Default: ONLY status == 'approved'.
    - Fallback when zero approved voices exist: status == 'audited' AND eligibility == 'primary_candidate',
      marked with label 'belum direview' and showing preview path.
    - Voices used by any existing channel in channel_root are MARKED ('dipakai di X'), NEVER hidden.
    - NEVER mutates voices.json or human.*.
    """
    resolved_voices = resolve_default_voices_json(voices_json_path)
    if not resolved_voices.is_file():
        raise ChannelManagerError(f"Voice library not found: {resolved_voices}")
    vdata = json.loads(resolved_voices.read_text(encoding="utf-8"))
    tones_cat = load_catalog("tones", data_dir=data_dir)
    tone_obj = next((t for t in tones_cat.get("tones", []) if t["id"] == tone_id), None)
    criteria = (tone_obj or {}).get("kriteria_voice") or {}
    pref_pitch = criteria.get("preferred_pitch_band_hz") or [90, 220]
    pref_tags = {t.lower() for t in (criteria.get("preferred_human_tags") or [])}
    avoid_tags = {t.lower() for t in (criteria.get("avoid_human_tags") or [])}

    # Discover voices already used by scanned channels (mark, never hide!)
    used_map: dict[tuple[str, str], list[str]] = {}
    scanned = scan_channels(channel_root)
    for ch in scanned["channels"]:
        vp = ch.get("voice_profile") or {}
        eng = str(vp.get("engine") or "").strip().lower()
        vid = str(vp.get("voice_id") or "").strip()
        if eng and vid:
            used_map.setdefault((eng, vid), []).append(ch["name"])

    all_voices = vdata.get("voices", [])
    approved = [v for v in all_voices if v.get("status") == "approved"]
    using_unreviewed_fallback = len(approved) == 0
    if not using_unreviewed_fallback:
        pool = approved
    else:
        pool = [
            v
            for v in all_voices
            if v.get("status") == "audited" and v.get("eligibility") == "primary_candidate"
        ]

    # Deterministic scoring (prefers unused voices & closest pitch/human_tags; never scores on WPS, never hides used)
    mid_pitch = (float(pref_pitch[0]) + float(pref_pitch[1])) / 2.0

    scored: list[tuple[float, dict[str, Any]]] = []
    for v in pool:
        eng = str(v.get("engine") or "").strip().lower()
        vid = str(v.get("voice_id") or "").strip()
        measured = v.get("measured") or {}
        human = v.get("human") or {}
        htags = {t.lower() for t in (human.get("character_tags") or [])}

        p_range = measured.get("pitch_hz_p10_p90")
        if isinstance(p_range, list) and len(p_range) == 2:
            v_pitch_mid = (float(p_range[0]) + float(p_range[1])) / 2.0
            pitch_pen = abs(v_pitch_mid - mid_pitch) / 80.0
        else:
            pitch_pen = 1.0

        tag_bonus = -1.5 * len(htags & pref_tags) + 2.0 * len(htags & avoid_tags)
        used_channels = list(used_map.get((eng, vid), []))
        for ch_ref in (v.get("used_by_channels") or []):
            if ch_ref not in used_channels:
                used_channels.append(str(ch_ref))
        # Slightly prefer unused voices in ordering, but NEVER hide used ones
        used_pen = 0.75 if used_channels else 0.0

        score = pitch_pen + tag_bonus + used_pen
        scored.append((score, {
            "id": v.get("id") or f"{eng}:{vid}",
            "engine": eng,
            "voice_id": vid,
            "accent": v.get("accent"),
            "gender": v.get("gender"),
            "official_grade": (v.get("official") or {}).get("grade"),
            "status": v.get("status"),
            "eligibility": v.get("eligibility"),
            "review_label": "belum direview" if using_unreviewed_fallback else "approved",
            "preview": v.get("preview"),
            "expected_wps": measured.get("spoken_wps"),
            "pitch_hz_p10_p90": measured.get("pitch_hz_p10_p90"),
            "used_by": used_channels,
            "usage_label": (f"dipakai di {', '.join(used_channels)}" if used_channels else None),
        }))

    scored.sort(key=lambda item: (item[0], item[1]["voice_id"]))
    candidates = [item[1] for item in scored[: max(1, limit)]]

    return {
        "tone": tone_id,
        "using_unreviewed_fallback": using_unreviewed_fallback,
        "pool_size": len(pool),
        "candidates": candidates,
    }


# ============================================================================
# Subcommand 4: create
# ============================================================================

def _seeded_rank_key(account_id: str, item: str) -> str:
    return hashlib.sha256(f"{account_id}:{item}".encode("utf-8")).hexdigest()


def _select_seeded_code_subset(
    account_id: str,
    preset_codes: list[str],
    all_codes: tuple[str, ...],
    pinned_codes: tuple[str, ...],
    min_size: int,
    max_size: int,
    size_byte: int,
) -> list[str]:
    """Deterministically derive a per-channel K/T subset while preserving preset baseline codes."""
    target_size = min_size + (size_byte % (max_size - min_size + 1))
    # Keep pinned baseline codes that belong to this preset so core editorial grammar stays intact
    pinned = [c for c in pinned_codes if c in preset_codes]
    if not pinned:
        pinned = list(preset_codes[:2])
    chosen: list[str] = list(dict.fromkeys(pinned))

    # Rank remaining preset codes and complementary global codes deterministically by account_id
    preset_rest = sorted(
        [c for c in preset_codes if c not in chosen],
        key=lambda c: _seeded_rank_key(account_id, c),
    )
    comp_pool = sorted(
        [c for c in all_codes if c not in chosen and c not in preset_codes],
        key=lambda c: _seeded_rank_key(account_id, c),
    )

    # Blend preset codes with 2-3 complementary codes for genuine per-channel variation
    comp_take = min(len(comp_pool), 2 + (size_byte % 2))
    preset_take = max(0, target_size - len(chosen) - comp_take)
    chosen.extend(preset_rest[:preset_take])
    chosen.extend(comp_pool[:comp_take])

    # Top up if still below target_size
    if len(chosen) < target_size:
        for c in preset_rest[preset_take:] + comp_pool[comp_take:]:
            if c not in chosen:
                chosen.append(c)
            if len(chosen) >= target_size:
                break

    return sorted(set(chosen))


def _load_visual_catalog(data_dir: Path = DATA_DIR) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Load palettes and font_sets from data/visual_catalog.json."""
    cat = load_catalog("visual_catalog", data_dir=data_dir)
    palettes: dict[str, dict[str, Any]] = {}
    for entry in cat.get("palettes", []):
        pid = str(entry.get("id") or "").strip()
        if not pid:
            continue
        palettes[pid] = {
            "bg": entry["bg"],
            "ink": entry["ink"],
            "accents": list(entry.get("accents") or []),
            "presets": [str(p).strip() for p in (entry.get("presets") or []) if str(p).strip()],
            "status": str(entry.get("status") or "draft"),
        }
    font_sets: dict[str, dict[str, Any]] = {}
    for entry in cat.get("font_sets", []):
        fid = str(entry.get("id") or "").strip()
        if not fid:
            continue
        font_sets[fid] = {
            "presets": [str(p).strip() for p in (entry.get("presets") or []) if str(p).strip()],
            "status": str(entry.get("status") or "draft"),
        }
    if not palettes or not font_sets:
        raise ChannelManagerError("data/visual_catalog.json must define non-empty 'palettes' and 'font_sets'.")
    return palettes, font_sets


def _derive_visual_and_persona(
    niche_id: str,
    tone_id: str,
    structures: list[str],
    account_id: str,
    data_dir: Path = DATA_DIR,
    used_visual_identities: set[tuple[str, str]] | None = None,
    preferred_primary_palette: str | None = None,
    preferred_primary_font_set: str | None = None,
) -> dict[str, Any]:
    niches_cat = load_catalog("niches", data_dir=data_dir)
    tones_cat = load_catalog("tones", data_dir=data_dir)
    structs_cat = load_catalog("structures", data_dir=data_dir)
    catalog_palettes, catalog_font_sets = _load_visual_catalog(data_dir=data_dir)

    niches_list = niches_cat.get("niches", [])
    tones_list = tones_cat.get("tones", [])
    structs_list = structs_cat.get("structures", [])

    niche_obj = next((n for n in niches_list if n.get("id") == niche_id), None)
    if niche_obj is None:
        valid_niches = sorted(str(n.get("id")) for n in niches_list if n.get("id"))
        raise ChannelManagerError(
            f"Unknown niche {niche_id!r} (not in data/niches.json). Valid niches: {valid_niches}"
        )

    tone_obj = next((t for t in tones_list if t.get("id") == tone_id), None)
    if tone_obj is None:
        valid_tones = sorted(str(t.get("id")) for t in tones_list if t.get("id"))
        raise ChannelManagerError(
            f"Unknown tone {tone_id!r} (not in data/tones.json). Valid tones: {valid_tones}"
        )

    valid_struct_ids = {str(s["id"]) for s in structs_list if s.get("id")}
    chosen_structs = [s.strip() for s in structures if s and s.strip()]
    if not chosen_structs:
        rec_structs = [str(s).strip() for s in (niche_obj.get("struktur_naratif_rekomendasi") or []) if str(s).strip()]
        if not rec_structs:
            raise ChannelManagerError(
                f"Niche {niche_id!r} has no recommended structures in data/niches.json; pass --structures explicitly."
            )
        chosen_structs = rec_structs

    unknown_structs = [s for s in chosen_structs if s not in valid_struct_ids]
    if unknown_structs:
        raise ChannelManagerError(
            f"Unknown structure(s) {unknown_structs} (not in data/structures.json). "
            f"Valid structures: {sorted(valid_struct_ids)}"
        )

    preset_ids = [str(p).strip() for p in (niche_obj.get("preset_visual_rekomendasi") or []) if str(p).strip()]
    if not preset_ids or preset_ids[0] not in PRESET_DERIVATIONS:
        raise ChannelManagerError(
            f"Niche {niche_id!r} references unsupported visual preset(s): {preset_ids}"
        )

    voice_persona = str(tone_obj.get("voice_persona_template") or "").strip()
    if not voice_persona:
        raise ChannelManagerError(f"Tone {tone_id!r} is missing voice_persona_template in data/tones.json.")

    primary_preset = preset_ids[0]
    preset_id_set = set(preset_ids)
    derived = PRESET_DERIVATIONS[primary_preset]
    digest = hashlib.sha256(account_id.encode("utf-8")).digest()

    # Build normalized palette definitions strictly from data/visual_catalog.json (single source of truth)
    all_palette_defs: dict[str, dict[str, Any]] = {
        pid: {
            "bg": pinfo["bg"],
            "ink": pinfo["ink"],
            "accents": list(pinfo["accents"]),
        }
        for pid, pinfo in catalog_palettes.items()
    }

    # Niche-recommended preset palettes (prioritized first in candidate selection)
    niche_palette_ids: list[str] = []
    for preset_id in preset_ids:
        for pal_id, pinfo in catalog_palettes.items():
            if preset_id in pinfo["presets"] and pal_id not in niche_palette_ids:
                niche_palette_ids.append(pal_id)
    other_palette_ids = [pal_id for pal_id in all_palette_defs if pal_id not in niche_palette_ids]

    all_font_ids = list(catalog_font_sets.keys())
    niche_font_ids = [
        fid for fid, finfo in catalog_font_sets.items()
        if any(pr in preset_id_set for pr in finfo["presets"])
    ]
    other_font_ids = [fid for fid in all_font_ids if fid not in niche_font_ids]

    used_norm = {(p.strip().lower(), f.strip().lower()) for (p, f) in (used_visual_identities or set())}
    used_palettes = {p for (p, _f) in used_norm}
    used_font_sets = {f for (_p, f) in used_norm}

    # Validate any explicit override requested by caller
    req_pal = str(preferred_primary_palette).strip() if preferred_primary_palette else None
    req_font = str(preferred_primary_font_set).strip() if preferred_primary_font_set else None
    if req_pal and req_pal not in all_palette_defs:
        raise ChannelManagerError(
            f"Unknown primary_palette {req_pal!r} (not in data/visual_catalog.json). "
            f"Valid palettes: {sorted(all_palette_defs.keys())}"
        )
    if req_font and req_font not in catalog_font_sets:
        raise ChannelManagerError(
            f"Unknown primary_font_set {req_font!r} (not in data/visual_catalog.json). "
            f"Valid font sets: {sorted(catalog_font_sets.keys())}"
        )

    # Candidate pairs in strict PALETTE-FIRST priority tiers, then font-set tiers,
    # each bucket sorted deterministically by account_id seed:
    #   Palette Tier 1: unused palettes matching niche recommended presets
    #   Palette Tier 2: unused palettes from the rest of visual_catalog.json
    #   Palette Tier 3: already-used palettes matching niche recommended presets (paired with unused font_set combo)
    #   Palette Tier 4: already-used palettes from the rest of visual_catalog.json
    # Within each palette tier, prefer unused font sets + niche-preset font sets first.
    unused_niche_pals = [p for p in niche_palette_ids if p.lower() not in used_palettes]
    unused_other_pals = [p for p in other_palette_ids if p.lower() not in used_palettes]
    used_niche_pals = [p for p in niche_palette_ids if p.lower() in used_palettes]
    used_other_pals = [p for p in other_palette_ids if p.lower() in used_palettes]

    font_tiers = [
        [f for f in niche_font_ids if f.lower() not in used_font_sets],
        [f for f in niche_font_ids if f.lower() in used_font_sets],
        [f for f in other_font_ids if f.lower() not in used_font_sets],
        [f for f in other_font_ids if f.lower() in used_font_sets],
    ]
    ordered_candidates: list[tuple[str, str]] = []
    for pal_tier in (unused_niche_pals, unused_other_pals, used_niche_pals, used_other_pals):
        if not pal_tier:
            continue
        for f_tier in font_tiers:
            if not f_tier:
                continue
            bucket = sorted(
                [(p, f) for p in pal_tier for f in f_tier],
                key=lambda pair: _seeded_rank_key(account_id, f"{pair[0]}|{pair[1]}"),
            )
            ordered_candidates.extend(bucket)

    if req_pal or req_font:
        filtered = [
            (p, f) for (p, f) in ordered_candidates
            if (req_pal is None or p == req_pal) and (req_font is None or f == req_font)
        ]
        chosen_pair = next(((p, f) for (p, f) in filtered if (p.lower(), f.lower()) not in used_norm), None)
        if chosen_pair is None:
            raise ChannelManagerError(
                f"Duplicate visual identity: requested (palette={req_pal!r}, font_set={req_font!r}) "
                "is already used by an existing channel."
            )
    else:
        chosen_pair = next(((p, f) for (p, f) in ordered_candidates if (p.lower(), f.lower()) not in used_norm), None)
        if chosen_pair is None:
            raise ChannelManagerError(
                f"Duplicate visual identity: all {len(ordered_candidates)} (primary_palette, primary_font_set) "
                "combinations in data/visual_catalog.json are already used by existing channels."
            )

    primary_palette, primary_font_set = chosen_pair

    # Place primary_palette first, followed by niche preset palettes from visual_catalog.json
    ordered_palette: dict[str, dict[str, Any]] = {primary_palette: all_palette_defs[primary_palette]}
    for pk in niche_palette_ids:
        ordered_palette.setdefault(pk, all_palette_defs[pk])

    # Place primary_font_set first, followed by preset canonical font sets
    ordered_font_sets: list[str] = [primary_font_set]
    for fset in derived["font_sets"]:
        if fset not in ordered_font_sets:
            ordered_font_sets.append(fset)

    # Seeded per-channel K/T subsets (retaining core baseline moves where present in preset)
    k_subset = _select_seeded_code_subset(
        account_id=account_id,
        preset_codes=list(derived["allowed_k_codes"]),
        all_codes=ALL_K_CODES,
        pinned_codes=("K01", "K02", "K05", "K10"),
        min_size=10,
        max_size=13,
        size_byte=digest[2],
    )
    t_subset = _select_seeded_code_subset(
        account_id=account_id,
        preset_codes=list(derived["allowed_t_codes"]),
        all_codes=ALL_T_CODES,
        pinned_codes=("T01", "T05", "T11"),
        min_size=8,
        max_size=11,
        size_byte=digest[3],
    )

    return {
        "style_preset": primary_preset,
        "voice_persona": voice_persona,
        "allowed_structures": chosen_structs,
        "primary_palette": primary_palette,
        "palette": ordered_palette,
        "primary_font_set": primary_font_set,
        "font_sets": ordered_font_sets,
        "allowed_k_codes": k_subset,
        "allowed_t_codes": t_subset,
        "banned_patterns": list(DEFAULT_BANNED_PATTERNS),
    }


def _check_voice_in_library(
    engine_norm: str,
    voice_id_clean: str,
    voices_json_path: Path,
) -> tuple[float | None, list[str]]:
    """Read-only lookup in voices/voices.json: return (measured_wps, warnings). NEVER mutates voices.json."""
    warnings: list[str] = []
    if not voices_json_path.is_file():
        warnings.append(
            f"Voice library not found at {voices_json_path}; could not verify voice {engine_norm}:{voice_id_clean}."
        )
        return None, warnings

    vdata = json.loads(voices_json_path.read_text(encoding="utf-8"))
    matched = next(
        (
            v for v in vdata.get("voices", [])
            if str(v.get("engine", "")).strip().lower() == engine_norm
            and str(v.get("voice_id", "")).strip() == voice_id_clean
        ),
        None,
    )
    if matched is None:
        warnings.append(
            f"Voice {engine_norm}:{voice_id_clean} not found in {voices_json_path.name}; "
            "verify engine and voice_id before Stage 3 TTS."
        )
        return None, warnings

    status = str(matched.get("status") or "").strip().lower()
    if status not in ("approved", "audited"):
        warnings.append(
            f"Voice {engine_norm}:{voice_id_clean} has status={status!r} in {voices_json_path.name} "
            "(expected 'approved' or 'audited')."
        )

    mwps = (matched.get("measured") or {}).get("spoken_wps")
    measured_wps = round(float(mwps), 2) if isinstance(mwps, (int, float)) and not isinstance(mwps, bool) else None
    return measured_wps, warnings


def create_channel(
    channel_root: Path,
    *,
    platform: str,
    name: str,
    niche: str,
    sub_niche: str,
    tone: str,
    voice_id: str,
    voice_engine: str = "kokoro",
    structures: list[str] | None = None,
    slug: str | None = None,
    account_id: str | None = None,
    expected_wps: float | None = None,
    blend: Any = None,
    pronunciation_overrides: dict[str, str] | None = None,
    lookback_n: int = 3,
    primary_palette: str | None = None,
    primary_font_set: str | None = None,
    voices_json_path: Path | None = None,
    data_dir: Path = DATA_DIR,
) -> dict[str, Any]:
    """Create a new channel identity folder with bible + unified ledger; refuses overwrite or collision."""
    if platform not in PLATFORM_DIRS:
        raise ChannelManagerError(f"Unsupported platform {platform!r}. Must be one of {VALID_PLATFORMS}.")

    engine_norm = str(voice_engine or "").strip().lower()
    if engine_norm in BANNED_TTS_ENGINES:
        raise ChannelManagerError(f"TTS engine {engine_norm!r} is strictly forbidden (CC-BY-NC non-commercial weights).")
    voice_id_clean = str(voice_id or "").strip()
    if not engine_norm or not voice_id_clean:
        raise ChannelManagerError("voice_profile requires non-empty engine and voice_id.")

    clean_slug = sanitize_slug(slug or name)
    clean_account = sanitize_slug(account_id or clean_slug)

    # Scan existing channels first so visual identity collision avoidance & duplicate checks happen before disk writes
    scanned = scan_channels(channel_root)
    new_vp_sig = voice_profile_signature({"engine": engine_norm, "voice_id": voice_id_clean, "blend": blend})
    used_visual_map: dict[tuple[str, str], str] = {}
    for ch in scanned["channels"]:
        if ch["account_id"] == clean_account:
            raise ChannelManagerError(
                f"Duplicate account_id {clean_account!r}: already owned by {ch['actual_rel_path']}"
            )
        if ch["dir_platform"] == platform and ch["slug"] == clean_slug:
            raise ChannelManagerError(
                f"Duplicate slug {clean_slug!r} under platform {platform!r}"
            )
        existing_sig = voice_profile_signature(ch.get("voice_profile"))
        if new_vp_sig and existing_sig and new_vp_sig == existing_sig:
            raise ChannelManagerError(
                f"Duplicate voice_profile {new_vp_sig}: already used by account {ch['account_id']!r} ({ch['name']})"
            )
        ch_pal = ch.get("primary_palette")
        ch_font = ch.get("primary_font_set")
        if ch_pal and ch_font:
            used_visual_map[(str(ch_pal).strip().lower(), str(ch_font).strip().lower())] = (
                f"{ch['account_id']} ({ch['name']})"
            )

    # Validate catalogs strictly & pick unused seeded (primary_palette, primary_font_set) BEFORE creating any folder
    derived = _derive_visual_and_persona(
        niche,
        tone,
        structures or [],
        account_id=clean_account,
        data_dir=data_dir,
        used_visual_identities=set(used_visual_map.keys()),
        preferred_primary_palette=primary_palette,
        preferred_primary_font_set=primary_font_set,
    )

    chosen_vis_key = (derived["primary_palette"].strip().lower(), derived["primary_font_set"].strip().lower())
    if chosen_vis_key in used_visual_map:
        raise ChannelManagerError(
            f"Duplicate visual identity (palette={derived['primary_palette']!r}, "
            f"font_set={derived['primary_font_set']!r}): already used by {used_visual_map[chosen_vis_key]}"
        )

    init_channel_root(channel_root)
    plat_dir = PLATFORM_DIRS[platform]
    home_rel = f"{plat_dir}/{clean_slug}"
    home_dir = channel_root / plat_dir / clean_slug

    # Refuse overwrite of existing channel or link folder
    if home_dir.exists() and any(home_dir.iterdir()):
        raise ChannelManagerError(f"Refusing to overwrite existing channel directory: {home_dir}")
    if (home_dir / "channel_bible.json").exists() or (home_dir / "channel_link.json").exists():
        raise ChannelManagerError(f"Channel or link already exists at: {home_dir}")

    # Read-only voice check against voices/voices.json (auto-lookup expected_wps + emit warnings)
    resolved_voices_path = resolve_default_voices_json(voices_json_path)
    lib_wps, warnings = _check_voice_in_library(engine_norm, voice_id_clean, resolved_voices_path)
    if expected_wps is None and lib_wps is not None:
        expected_wps = lib_wps

    bible = {
        "account_id": clean_account,
        "channel_id": clean_slug,
        "name": name.strip(),
        "platform": platform,
        "home": home_rel,
        "linked_accounts": [],
        "niche": niche,
        "sub_niche": sub_niche,
        "tone": tone,
        "style_preset": derived["style_preset"],
        "voice_persona": derived["voice_persona"],
        "voice_profile": {
            "engine": engine_norm,
            "voice_id": voice_id_clean,
            "expected_wps": expected_wps,
            "blend": blend,
            "pronunciation_overrides": dict(pronunciation_overrides or {}),
        },
        "allowed_structures": derived["allowed_structures"],
        "primary_palette": derived["primary_palette"],
        "palette": derived["palette"],
        "primary_font_set": derived["primary_font_set"],
        "font_sets": derived["font_sets"],
        "allowed_k_codes": derived["allowed_k_codes"],
        "allowed_t_codes": derived["allowed_t_codes"],
        "banned_patterns": derived["banned_patterns"],
        "lookback_n": int(lookback_n),
        "created_on": dt.date.today().isoformat(),
    }

    ledger = {
        "account_id": clean_account,
        "channel_id": clean_slug,
        "videos": [],
    }

    home_dir.mkdir(parents=True, exist_ok=True)
    (home_dir / "voice").mkdir(parents=True, exist_ok=True)
    (home_dir / "videos").mkdir(parents=True, exist_ok=True)
    _write_json(home_dir / "channel_bible.json", bible)
    _write_json(home_dir / "video_ledger.json", ledger)

    reg_info = rebuild_registry(channel_root)
    return {
        "account_id": clean_account,
        "slug": clean_slug,
        "platform": platform,
        "home": home_rel,
        "home_dir": str(home_dir),
        "bible_path": str(home_dir / "channel_bible.json"),
        "ledger_path": str(home_dir / "video_ledger.json"),
        "registry_path": reg_info["registry_path"],
        "warnings": warnings,
        "bible": bible,
    }


# ============================================================================
# Subcommand 5: link
# ============================================================================

def link_channel(
    channel_root: Path,
    *,
    parent_account_id: str,
    target_platform: str,
    slug: str | None = None,
    structures: list[str] | None = None,
    duration_range_s: str = "20-45",
    source_mode: str = "new_topic_same_theme",
    derived_from_video: str | None = None,
) -> dict[str, Any]:
    """
    Create a companion format folder (e.g. Youtube-Short/<slug>) linked to an existing
    parent account (e.g. Youtube-Long/<slug>). Inherits the parent's entire identity
    including voice_profile; bible + unified ledger remain ONLY in the parent's home folder.
    """
    if target_platform not in PLATFORM_DIRS:
        raise ChannelManagerError(f"Unsupported target platform {target_platform!r}.")

    init_channel_root(channel_root)
    scanned = scan_channels(channel_root)
    parent = next((c for c in scanned["channels"] if c["account_id"] == parent_account_id), None)
    if parent is None:
        raise ChannelManagerError(f"Parent account {parent_account_id!r} not found in {channel_root}.")
    if parent["platform"] == target_platform:
        raise ChannelManagerError(
            f"Parent account {parent_account_id!r} already lives on platform {target_platform!r}."
        )

    link_slug = sanitize_slug(slug or parent["slug"])
    target_dir_name = PLATFORM_DIRS[target_platform]
    link_rel = f"{target_dir_name}/{link_slug}"
    link_dir = channel_root / target_dir_name / link_slug

    if (link_dir / "channel_bible.json").exists():
        raise ChannelManagerError(
            f"Slug collision: {link_dir} already holds a standalone channel_bible.json."
        )
    if (link_dir / "channel_link.json").exists():
        raise ChannelManagerError(
            f"Link already exists at {link_dir}; refusing to overwrite."
        )

    parent_bible_path = Path(parent["bible_path"])
    parent_bible, err = _read_json_safe(parent_bible_path)
    if err or parent_bible is None:
        raise ChannelManagerError(f"Parent channel_bible.json is corrupt: {err}")

    link_payload = {
        "schema_version": 1,
        "parent_account_id": parent["account_id"],
        "parent_home": parent["actual_rel_path"],
        "platform": target_platform,
        "slug": link_slug,
        "inherits": ["identity", "niche", "tone", "voice_profile", "palette", "font_sets", "banned_patterns", "video_ledger"],
        "linked_on": dt.date.today().isoformat(),
    }

    override_filename = "short_overrides.json" if target_platform == "youtube-short" else "format_overrides.json"
    overrides_payload = {
        "schema_version": 1,
        "parent_account_id": parent["account_id"],
        "format": platform_to_format(target_platform),
        "source_mode": source_mode,
        "derived_from_video": derived_from_video,
        "allowed_structures": [s.strip() for s in (structures or []) if s.strip()] or parent_bible.get("allowed_structures", []),
        "target_duration_s": duration_range_s,
    }

    link_dir.mkdir(parents=True, exist_ok=True)
    (link_dir / "videos").mkdir(parents=True, exist_ok=True)
    _write_json(link_dir / "channel_link.json", link_payload)
    _write_json(link_dir / override_filename, overrides_payload)

    # Record link in parent's channel_bible.json linked_accounts (deduplicated)
    linked = list(parent_bible.get("linked_accounts") or [])
    entry = {"platform": target_platform, "slug": link_slug, "path": link_rel}
    if not any(isinstance(x, dict) and x.get("path") == link_rel for x in linked):
        linked.append(entry)
    parent_bible["linked_accounts"] = linked
    _write_json(parent_bible_path, parent_bible)

    reg_info = rebuild_registry(channel_root)
    return {
        "parent_account_id": parent["account_id"],
        "parent_home": parent["actual_rel_path"],
        "target_platform": target_platform,
        "link_rel": link_rel,
        "link_dir": str(link_dir),
        "link_path": str(link_dir / "channel_link.json"),
        "overrides_path": str(link_dir / override_filename),
        "registry_path": reg_info["registry_path"],
    }


# ============================================================================
# Subcommand 6: validate
# ============================================================================

def _extract_primary_visual_identity(bible: dict[str, Any]) -> tuple[str, str] | None:
    """Extract normalized (primary_palette, primary_font_set) from a channel_bible dict."""
    pal = str(bible.get("primary_palette") or "").strip().lower()
    if not pal:
        raw_pal = bible.get("palette")
        if isinstance(raw_pal, dict) and raw_pal:
            pal = str(next(iter(raw_pal.keys()))).strip().lower()
        elif isinstance(raw_pal, list) and raw_pal:
            pal = str(raw_pal[0]).strip().lower()

    fset = str(bible.get("primary_font_set") or "").strip().lower()
    if not fset:
        raw_fs = bible.get("font_sets")
        if isinstance(raw_fs, list) and raw_fs:
            fset = str(raw_fs[0]).strip().lower()

    if pal and fset:
        return (pal, fset)
    return None


def validate_channel_root(channel_root: Path) -> dict[str, Any]:
    """
    Validate all channels & links under channel_root:
      - corrupt/invalid channel_bible.json or missing required fields
      - orphan channel_link.json (missing parent home / parent bible / account mismatch)
      - slug collisions (same folder has both bible & link, or home path mismatch)
      - duplicate voice_profile across distinct accounts (and banned engines)
      - duplicate account_id across multiple channel_bible.json files
      - warning when distinct accounts share identical primary (palette, font_set)
    """
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []

    if not channel_root.exists():
        return {"ok": True, "channel_root": str(channel_root), "checked_accounts": 0, "checked_links": 0, "errors": [], "warnings": []}

    account_seen: dict[str, str] = {}
    voice_seen: dict[tuple[str, str, str], str] = {}
    visual_seen: dict[tuple[str, str], str] = {}
    slug_seen: dict[tuple[str, str], str] = {}
    checked_accounts = 0
    checked_links = 0

    # Pass 1: validate every channel_bible.json
    for platform, dir_name in PLATFORM_DIRS.items():
        plat_dir = channel_root / dir_name
        if not plat_dir.is_dir():
            continue
        for entry in sorted(plat_dir.iterdir(), key=lambda p: p.name):
            if not entry.is_dir() or entry.name.startswith(".") or entry.name.startswith("_"):
                continue
            rel = _rel_posix(entry, channel_root)
            bible_path = entry / "channel_bible.json"
            link_path = entry / "channel_link.json"

            if bible_path.is_file() and link_path.is_file():
                errors.append({
                    "code": "SLUG_COLLISION_BIBLE_AND_LINK",
                    "path": rel,
                    "message": f"Directory {rel} contains BOTH channel_bible.json and channel_link.json.",
                })

            if bible_path.is_file():
                checked_accounts += 1
                data, err = _read_json_safe(bible_path)
                if err or data is None:
                    errors.append({"code": "BROKEN_BIBLE", "path": rel, "message": err or "invalid JSON"})
                    continue

                missing = [k for k in REQUIRED_BIBLE_FIELDS if k not in data or data[k] in (None, "")]
                if missing:
                    errors.append({
                        "code": "BROKEN_BIBLE_SCHEMA",
                        "path": rel,
                        "message": f"Missing required field(s) in channel_bible.json: {', '.join(missing)}",
                    })

                b_plat = data.get("platform")
                if b_plat and b_plat not in PLATFORM_DIRS:
                    errors.append({
                        "code": "INVALID_PLATFORM",
                        "path": rel,
                        "message": f"Invalid platform {b_plat!r} in channel_bible.json",
                    })
                elif b_plat and b_plat != platform:
                    errors.append({
                        "code": "PLATFORM_DIR_MISMATCH",
                        "path": rel,
                        "message": f"channel_bible.json platform={b_plat!r} does not match folder platform={platform!r}",
                    })

                b_home = str(data.get("home") or "").replace("\\", "/")
                if b_home and b_home != rel:
                    errors.append({
                        "code": "HOME_PATH_MISMATCH",
                        "path": rel,
                        "message": f"channel_bible.json home={b_home!r} does not match actual path {rel!r}",
                    })

                acc_id = str(data.get("account_id") or "").strip()
                if acc_id:
                    if acc_id in account_seen:
                        errors.append({
                            "code": "DUPLICATE_ACCOUNT_ID",
                            "path": rel,
                            "message": f"Duplicate account_id {acc_id!r}: also defined in {account_seen[acc_id]}",
                        })
                    else:
                        account_seen[acc_id] = rel

                slug_key = (platform, entry.name.lower())
                if slug_key in slug_seen:
                    errors.append({
                        "code": "DUPLICATE_SLUG",
                        "path": rel,
                        "message": f"Duplicate slug {entry.name!r} under platform {platform!r}",
                    })
                else:
                    slug_seen[slug_key] = rel

                vp = data.get("voice_profile")
                if not isinstance(vp, dict):
                    errors.append({
                        "code": "BROKEN_VOICE_PROFILE",
                        "path": rel,
                        "message": "voice_profile must be a JSON object.",
                    })
                else:
                    eng = str(vp.get("engine") or "").strip().lower()
                    if eng in BANNED_TTS_ENGINES:
                        errors.append({
                            "code": "BANNED_TTS_ENGINE",
                            "path": rel,
                            "message": f"Forbidden TTS engine {eng!r} in voice_profile (CC-BY-NC).",
                        })
                    sig = voice_profile_signature(vp)
                    if sig is None:
                        errors.append({
                            "code": "BROKEN_VOICE_PROFILE",
                            "path": rel,
                            "message": "voice_profile requires non-empty engine and voice_id.",
                        })
                    elif sig in voice_seen:
                        errors.append({
                            "code": "DUPLICATE_VOICE_PROFILE",
                            "path": rel,
                            "message": f"Duplicate voice_profile {sig} shared with {voice_seen[sig]}",
                        })
                    else:
                        voice_seen[sig] = f"{acc_id or rel} ({rel})"

                vis_key = _extract_primary_visual_identity(data)
                if vis_key is not None:
                    if vis_key in visual_seen:
                        warnings.append({
                            "code": "DUPLICATE_VISUAL_IDENTITY",
                            "path": rel,
                            "message": (
                                f"Duplicate primary visual identity (palette={vis_key[0]!r}, font_set={vis_key[1]!r}) "
                                f"shared with {visual_seen[vis_key]}"
                            ),
                        })
                    else:
                        visual_seen[vis_key] = f"{acc_id or rel} ({rel})"

                ledger_path = entry / "video_ledger.json"
                if not ledger_path.is_file():
                    warnings.append({
                        "code": "MISSING_LEDGER",
                        "path": rel,
                        "message": f"Missing video_ledger.json in home directory {rel}",
                    })
                else:
                    _, lerr = _read_json_safe(ledger_path)
                    if lerr:
                        errors.append({"code": "BROKEN_LEDGER", "path": rel, "message": lerr})

    # Pass 2: validate every channel_link.json against discovered parent accounts
    for platform, dir_name in PLATFORM_DIRS.items():
        plat_dir = channel_root / dir_name
        if not plat_dir.is_dir():
            continue
        for entry in sorted(plat_dir.iterdir(), key=lambda p: p.name):
            if not entry.is_dir() or entry.name.startswith(".") or entry.name.startswith("_"):
                continue
            link_path = entry / "channel_link.json"
            if not link_path.is_file():
                continue
            checked_links += 1
            rel = _rel_posix(entry, channel_root)
            ldata, err = _read_json_safe(link_path)
            if err or ldata is None:
                errors.append({"code": "BROKEN_LINK", "path": rel, "message": err or "invalid JSON"})
                continue

            parent_acc = str(ldata.get("parent_account_id") or "").strip()
            parent_home = str(ldata.get("parent_home") or "").strip().replace("\\", "/")
            if not parent_acc or not parent_home:
                errors.append({
                    "code": "ORPHAN_LINK",
                    "path": rel,
                    "message": f"channel_link.json in {rel} missing parent_account_id or parent_home.",
                })
                continue

            parent_bible_file = channel_root / Path(parent_home) / "channel_bible.json"
            if not parent_bible_file.is_file():
                errors.append({
                    "code": "ORPHAN_LINK",
                    "path": rel,
                    "message": f"Orphan link {rel}: parent bible not found at {parent_home}/channel_bible.json",
                })
                continue

            pb, perr = _read_json_safe(parent_bible_file)
            if perr or pb is None:
                errors.append({
                    "code": "ORPHAN_LINK_BROKEN_PARENT",
                    "path": rel,
                    "message": f"Link {rel} points to corrupt parent bible: {perr}",
                })
            elif pb.get("account_id") != parent_acc:
                errors.append({
                    "code": "ORPHAN_LINK_ACCOUNT_MISMATCH",
                    "path": rel,
                    "message": f"Link {rel} parent_account_id={parent_acc!r} != parent bible account_id={pb.get('account_id')!r}",
                })

    return {
        "ok": len(errors) == 0,
        "channel_root": str(channel_root),
        "checked_accounts": checked_accounts,
        "checked_links": checked_links,
        "errors": errors,
        "warnings": warnings,
    }


# ============================================================================
# Subcommand 7: resolve-account
# ============================================================================

def resolve_account(channel_root: Path, account_id: str) -> dict[str, Any]:
    """Resolve canonical bible, unified video_ledger.json, and all sibling bibles for uniqueness checks."""
    scanned = scan_channels(channel_root)
    match = next((c for c in scanned["channels"] if c["account_id"] == account_id or c["channel_id"] == account_id), None)
    if match is None:
        raise ChannelManagerError(f"Account {account_id!r} not found under {channel_root}.")
    return {
        "account_id": match["account_id"],
        "channel_id": match["channel_id"],
        "name": match["name"],
        "platform": match["platform"],
        "home": match["actual_rel_path"],
        "bible_path": match["bible_path"],
        "ledger_path": match["ledger_path"],
        "all_bible_paths": [c["bible_path"] for c in scanned["channels"]],
        "linked_paths": [
            str(channel_root / l["rel_path"])
            for l in scanned["links"]
            if l.get("parent_account_id") == match["account_id"]
        ],
    }


# ============================================================================
# Subcommand 8: next-video
# ============================================================================

def _max_video_number(account_info: dict[str, Any], channel_root: Path) -> int:
    max_num = 0
    num_re = re.compile(r"^(\d{3,})[-_]")

    # Scan videos/ in home dir and all linked companion dirs
    dirs_to_scan = [channel_root / account_info["home"] / "videos"]
    for lp in account_info.get("linked_paths", []):
        dirs_to_scan.append(Path(lp) / "videos")

    for vdir in dirs_to_scan:
        if not vdir.is_dir():
            continue
        for child in vdir.iterdir():
            m = num_re.match(child.name)
            if m:
                max_num = max(max_num, int(m.group(1)))

    # Also check unified video_ledger.json so deleted folders don't reuse numbers
    ledger_path = Path(account_info["ledger_path"])
    if ledger_path.is_file():
        ldata, err = _read_json_safe(ledger_path)
        if not err and ldata and isinstance(ldata.get("videos"), list):
            for entry in ldata["videos"]:
                vid = str(entry.get("video_id") or "")
                m = num_re.match(vid)
                if m:
                    max_num = max(max_num, int(m.group(1)))
    return max_num


def create_next_video(
    channel_root: Path,
    *,
    account_id: str,
    topic: str,
    slug: str | None = None,
    platform: str | None = None,
    derived_from: str | None = None,
    templates_dir: Path = VIDEO_TEMPLATES_DIR,
) -> dict[str, Any]:
    """Create videos/NNN-<slug>/ populated from blank templates (brief.md, script.json, ledger.md, publish.md)."""
    acc = resolve_account(channel_root, account_id)
    target_platform = platform or acc["platform"]
    if target_platform not in PLATFORM_DIRS:
        raise ChannelManagerError(f"Unsupported platform {target_platform!r}.")

    # Determine target videos/ dir: home dir if same platform, else matching linked dir
    if target_platform == acc["platform"]:
        target_base = channel_root / acc["home"]
    else:
        scanned = scan_channels(channel_root)
        matched_link = next(
            (
                l for l in scanned["links"]
                if l.get("parent_account_id") == acc["account_id"] and l.get("platform") == target_platform
            ),
            None,
        )
        if matched_link is None:
            raise ChannelManagerError(
                f"Account {account_id!r} has no linked folder on platform {target_platform!r}. Run `link` first."
            )
        target_base = channel_root / matched_link["rel_path"]

    next_num = _max_video_number(acc, channel_root) + 1
    video_slug = sanitize_slug(slug or topic)
    folder_name = f"{next_num:03d}-{video_slug}"
    video_dir = target_base / "videos" / folder_name
    if video_dir.exists():
        raise ChannelManagerError(f"Video directory already exists: {video_dir}")

    fmt = platform_to_format(target_platform)
    video_dir.mkdir(parents=True, exist_ok=True)

    subs = {
        "{video_id}": folder_name,
        "{account_id}": acc["account_id"],
        "{platform}": target_platform,
        "{format}": fmt,
        "{derived_from}": derived_from or "none",
        "{topic}": topic.strip(),
    }

    created_files: list[str] = []
    for fname in ("brief.md", "script.json", "ledger.md", "publish.md"):
        tpl_path = templates_dir / fname
        if tpl_path.is_file():
            content = tpl_path.read_text(encoding="utf-8")
            for k, v in subs.items():
                content = content.replace(k, v)
            if fname == "script.json":
                obj = json.loads(content)
                obj["derived_from"] = derived_from
                content = json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
        else:
            if fname == "script.json":
                content = json.dumps({
                    "video_id": folder_name,
                    "account_id": acc["account_id"],
                    "format": fmt,
                    "derived_from": derived_from,
                    "title": topic.strip(),
                    "lang": "en",
                    "scenes": [],
                }, indent=2) + "\n"
            else:
                content = f"# {fname} — {folder_name}\n"
        out_file = video_dir / fname
        out_file.write_text(content, encoding="utf-8")
        created_files.append(str(out_file))

    return {
        "account_id": acc["account_id"],
        "video_id": folder_name,
        "platform": target_platform,
        "format": fmt,
        "derived_from": derived_from,
        "video_dir": str(video_dir),
        "files": created_files,
        "bible_path": acc["bible_path"],
        "ledger_path": acc["ledger_path"],
    }


# ============================================================================
# Subcommand 9: record-video (append rendered video to unified video_ledger.json)
# ============================================================================

def record_rendered_video(
    channel_root: Path,
    *,
    account_id: str,
    video_id: str,
    topic: str,
    unique_angle: str,
    hook_type: str,
    structure: str,
    palette: str,
    font_set: str,
    k_codes: list[str],
    t_codes: list[str],
    duration_s: float,
    fmt: str,
    derived_from: str | None = None,
    date_str: str | None = None,
) -> dict[str, Any]:
    """Append a rendered video entry to the account's unified video_ledger.json."""
    if fmt not in ("long", "short"):
        raise ChannelManagerError(f"format must be 'long' or 'short', got {fmt!r}")

    acc = resolve_account(channel_root, account_id)
    ledger_path = Path(acc["ledger_path"])
    if ledger_path.is_file():
        ledger, err = _read_json_safe(ledger_path)
        if err or ledger is None:
            raise ChannelManagerError(f"Corrupt video_ledger.json: {err}")
    else:
        ledger = {"account_id": acc["account_id"], "channel_id": acc["channel_id"], "videos": []}

    videos = ledger.setdefault("videos", [])
    if any(str(v.get("video_id")) == video_id for v in videos):
        raise ChannelManagerError(f"video_id {video_id!r} already exists in {ledger_path}")

    entry = {
        "video_id": video_id,
        "date": date_str or dt.date.today().isoformat(),
        "format": fmt,
        "derived_from": derived_from,
        "duration_s": round(float(duration_s), 2),
        "topic": topic.strip(),
        "unique_angle": unique_angle.strip(),
        "hook_type": hook_type.strip(),
        "structure": structure.strip(),
        "font_set": font_set.strip(),
        "palette": palette.strip(),
        "k_codes": [c.strip() for c in k_codes if c.strip()],
        "t_codes": [c.strip() for c in t_codes if c.strip()],
    }
    videos.append(entry)
    _write_json(ledger_path, ledger)
    rebuild_registry(channel_root)
    return {"ledger_path": str(ledger_path), "entry": entry, "total_videos": len(videos)}


# ============================================================================
# CLI entrypoint
# ============================================================================

def _parse_csv(val: str | None) -> list[str]:
    if not val:
        return []
    return [x.strip() for x in val.split(",") if x.strip()]


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Deterministic Channel Gate & private Channel/ workspace manager for editorial-motion."
    )
    ap.add_argument("--channel-root", default=None, help="Path to Channel/ root (default: $CHANNEL_ROOT or Drive/local Channel/)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="Create Channel/ and all 5 platform subdirectories (idempotent)")
    sub.add_parser("scan", help="Scan all channel_bible.json files and return canonical channel list")
    sub.add_parser("registry-rebuild", help="Rebuild _registry.json cache from scan()")

    p_sv = sub.add_parser("suggest-voices", help="Suggest candidate voices for a tone from voices/voices.json")
    p_sv.add_argument("--tone", required=True, help="Tone ID from data/tones.json")
    p_sv.add_argument("--voices-json", default=None, help="Path to voices/voices.json (default: auto-detect repo or $VOICES_JSON)")
    p_sv.add_argument("--limit", type=int, default=3, help="Max candidates to return (default: 3)")

    p_cr = sub.add_parser("create", help="Create a new channel from structured answers")
    p_cr.add_argument("--answers-json", default=None, help="Optional JSON file with structured answers")
    p_cr.add_argument("--platform", choices=VALID_PLATFORMS, default=None)
    p_cr.add_argument("--name", default=None)
    p_cr.add_argument("--slug", default=None)
    p_cr.add_argument("--account-id", default=None)
    p_cr.add_argument("--niche", default=None)
    p_cr.add_argument("--sub-niche", default="")
    p_cr.add_argument("--tone", default=None)
    p_cr.add_argument("--voice-engine", default="kokoro")
    p_cr.add_argument("--voice-id", default=None)
    p_cr.add_argument("--expected-wps", type=float, default=None)
    p_cr.add_argument("--structures", default="", help="Comma-separated narrative structure IDs")
    p_cr.add_argument("--lookback-n", type=int, default=3)
    p_cr.add_argument("--primary-palette", default=None, help="Optional explicit primary palette ID from data/visual_catalog.json")
    p_cr.add_argument("--primary-font-set", default=None, help="Optional explicit primary font set ID from data/visual_catalog.json")
    p_cr.add_argument("--voices-json", default=None, help="Path to voices/voices.json (default: auto-detect repo or $VOICES_JSON)")

    p_lk = sub.add_parser("link", help="Attach a companion format folder (channel_link.json + short_overrides.json)")
    p_lk.add_argument("--parent-account", required=True, help="Existing parent account_id")
    p_lk.add_argument("--target-platform", choices=VALID_PLATFORMS, required=True)
    p_lk.add_argument("--slug", default=None, help="Optional target folder slug (defaults to parent slug)")
    p_lk.add_argument("--structures", default="", help="Comma-separated override structure IDs")
    p_lk.add_argument("--duration-range", default="20-45", help="Target duration range in seconds")
    p_lk.add_argument("--source-mode", choices=["new_topic_same_theme", "clip_from_long"], default="new_topic_same_theme")
    p_lk.add_argument("--derived-from-video", default=None)

    sub.add_parser("validate", help="Validate bibles, links, slugs, voice_profile uniqueness, and account_ids")

    p_ra = sub.add_parser("resolve-account", help="Resolve bible & unified ledger paths for an account_id")
    p_ra.add_argument("--account", required=True)

    p_nv = sub.add_parser("next-video", help="Create videos/NNN-<slug>/ with empty template files")
    p_nv.add_argument("--account", required=True)
    p_nv.add_argument("--topic", required=True)
    p_nv.add_argument("--slug", default=None)
    p_nv.add_argument("--platform", choices=VALID_PLATFORMS, default=None)
    p_nv.add_argument("--derived-from", default=None)

    p_rv = sub.add_parser("record-video", help="Append a rendered video entry to unified video_ledger.json")
    p_rv.add_argument("--account", required=True)
    p_rv.add_argument("--video-id", required=True)
    p_rv.add_argument("--topic", required=True)
    p_rv.add_argument("--unique-angle", required=True)
    p_rv.add_argument("--hook-type", required=True)
    p_rv.add_argument("--structure", required=True)
    p_rv.add_argument("--palette", required=True)
    p_rv.add_argument("--font-set", required=True)
    p_rv.add_argument("--k-codes", required=True, help="Comma-separated K codes")
    p_rv.add_argument("--t-codes", required=True, help="Comma-separated T codes")
    p_rv.add_argument("--duration-s", type=float, default=None, help="Rendered video duration in seconds (or omit and pass --timing)")
    p_rv.add_argument("--timing", default=None, help="Optional timing.json path to auto-read total_dur when --duration-s is omitted")
    p_rv.add_argument("--format", choices=["long", "short"], required=True)
    p_rv.add_argument("--derived-from", default=None)
    p_rv.add_argument("--date", default=None)

    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    root = resolve_channel_root(args.channel_root)

    try:
        if args.cmd == "init":
            out = init_channel_root(root)
        elif args.cmd == "scan":
            out = scan_channels(root)
        elif args.cmd == "registry-rebuild":
            out = rebuild_registry(root)
        elif args.cmd == "suggest-voices":
            out = suggest_voices_for_tone(
                args.tone,
                root,
                voices_json_path=Path(args.voices_json) if args.voices_json else None,
                limit=args.limit,
            )
        elif args.cmd == "create":
            ans: dict[str, Any] = {}
            if args.answers_json:
                ans = json.loads(Path(args.answers_json).read_text(encoding="utf-8"))
            platform = args.platform or ans.get("platform")
            name = args.name or ans.get("name")
            niche = args.niche or ans.get("niche")
            sub_niche = args.sub_niche or ans.get("sub_niche", "")
            tone = args.tone or ans.get("tone")
            voice_id = args.voice_id or ans.get("voice_id")
            voice_engine = args.voice_engine if args.voice_id else (ans.get("voice_engine") or args.voice_engine)
            structures = _parse_csv(args.structures) if args.structures else list(ans.get("structures") or [])
            if not all([platform, name, niche, tone, voice_id]):
                raise ChannelManagerError("create requires platform, name, niche, tone, and voice_id (via flags or --answers-json).")
            out = create_channel(
                root,
                platform=platform,
                name=name,
                niche=niche,
                sub_niche=sub_niche,
                tone=tone,
                voice_id=voice_id,
                voice_engine=voice_engine,
                structures=structures,
                slug=args.slug or ans.get("slug"),
                account_id=args.account_id or ans.get("account_id"),
                expected_wps=args.expected_wps if args.expected_wps is not None else ans.get("expected_wps"),
                blend=ans.get("blend"),
                pronunciation_overrides=ans.get("pronunciation_overrides"),
                lookback_n=args.lookback_n,
                primary_palette=args.primary_palette or ans.get("primary_palette"),
                primary_font_set=args.primary_font_set or ans.get("primary_font_set"),
                voices_json_path=Path(args.voices_json) if args.voices_json else None,
            )
            for warn_msg in out.get("warnings") or []:
                print(f"WARNING: {warn_msg}", file=sys.stderr)
        elif args.cmd == "link":
            out = link_channel(
                root,
                parent_account_id=args.parent_account,
                target_platform=args.target_platform,
                slug=args.slug,
                structures=_parse_csv(args.structures),
                duration_range_s=args.duration_range,
                source_mode=args.source_mode,
                derived_from_video=args.derived_from_video,
            )
        elif args.cmd == "validate":
            out = validate_channel_root(root)
            print(json.dumps(out, indent=2, ensure_ascii=False))
            return 0 if out["ok"] else 1
        elif args.cmd == "resolve-account":
            out = resolve_account(root, args.account)
        elif args.cmd == "next-video":
            out = create_next_video(
                root,
                account_id=args.account,
                topic=args.topic,
                slug=args.slug,
                platform=args.platform,
                derived_from=args.derived_from,
            )
        elif args.cmd == "record-video":
            dur_s = args.duration_s
            if dur_s is None and args.timing:
                tdata = json.loads(Path(args.timing).read_text(encoding="utf-8"))
                dur_s = float(tdata.get("total_dur") or sum(float(s.get("dur") or 0) for s in tdata.get("scenes", [])))
            if dur_s is None or dur_s <= 0:
                raise ChannelManagerError("record-video requires positive --duration-s or a valid --timing timing.json.")
            out = record_rendered_video(
                root,
                account_id=args.account,
                video_id=args.video_id,
                topic=args.topic,
                unique_angle=args.unique_angle,
                hook_type=args.hook_type,
                structure=args.structure,
                palette=args.palette,
                font_set=args.font_set,
                k_codes=_parse_csv(args.k_codes),
                t_codes=_parse_csv(args.t_codes),
                duration_s=dur_s,
                fmt=args.format,
                derived_from=args.derived_from,
                date_str=args.date,
            )
        else:
            raise ChannelManagerError(f"Unknown command: {args.cmd}")

        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0
    except ChannelManagerError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
