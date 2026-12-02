#!/usr/bin/env python3
"""
approval_gate.py - Human Visual Approval Gate State Machine for editorial-motion v13.

State machine progression:
  INIT -> MANIFEST_READY -> ASSETS_QA_READY -> CONTACT_SHEET_READY
       -> PREVIEW_CLIPS_READY -> AWAITING_HUMAN_APPROVAL -> APPROVED
  If scene_manifest.json or assets_registry.json changes after approval:
       -> STALE_REAPPROVAL_REQUIRED (render.mjs refuses full render until re-approved)

ZERO SILENT SHORTCUTS:
  - Full render is blocked until APPROVAL.json exists with status="APPROVED" and exact
    SHA-256 match for scene_manifest.json (and assets_registry.json).
  - `approve` refuses to write APPROVAL.json unless --visual-gate passes and all
    approval package artifacts (Dark/Light cutout QA sheet, contact sheet stills,
    short 3-5s preview clips) exist on disk.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import visual_gate as vg_mod


def normalized_file_sha256(file_path: str | Path) -> str:
    """UTF-8 LF-normalized SHA-256 matching render/render.mjs normalizedFileSha256()."""
    text = Path(file_path).read_text(encoding="utf-8").replace("\r\n", "\n")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_contact_sheet(
    stills_dir: str | Path,
    out_path: str | Path,
    *,
    manifest_path: str | Path | None = None,
    thumb_w: int = 270,
    thumb_h: int = 480,
) -> Path:
    """Stitch still_*.png midpoint renders into a labeled visual approval contact sheet PNG."""
    sdir = Path(stills_dir).resolve()
    out_p = Path(out_path).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)

    stills = sorted(sdir.glob("still_*.png"))
    if not stills:
        stills = sorted(sdir.glob("*.png"))
    if not stills:
        raise FileNotFoundError(f"No still PNG files found in {sdir}")

    beats_meta: list[dict[str, Any]] = []
    if manifest_path and Path(manifest_path).exists():
        try:
            mdata = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
            beats_meta = mdata.get("beats") or []
        except Exception:
            beats_meta = []

    # Adapt thumbnail aspect ratio to first still
    with Image.open(stills[0]) as first:
        fw, fh = first.size
        if fw > fh:
            thumb_w, thumb_h = 420, 236
        else:
            thumb_w, thumb_h = 270, 480

    cols = min(5, max(1, len(stills)))
    rows = math.ceil(len(stills) / cols)
    pad = 20
    header_h = 60
    caption_h = 48

    sheet_w = pad + cols * (thumb_w + pad)
    sheet_h = header_h + pad + rows * (thumb_h + caption_h + pad)
    sheet = Image.new("RGB", (sheet_w, sheet_h), (15, 23, 42))
    draw = ImageDraw.Draw(sheet)

    try:
        font_title = ImageFont.truetype("arial.ttf", 22)
        font_cap = ImageFont.truetype("arial.ttf", 14)
    except OSError:
        font_title = ImageFont.load_default()
        font_cap = ImageFont.load_default()

    draw.text(
        (pad, 18),
        f"HUMAN VISUAL APPROVAL CONTACT SHEET  |  {len(stills)} STILLS",
        fill=(248, 250, 252),
        font=font_title,
    )

    for idx, sp in enumerate(stills):
        r = idx // cols
        c = idx % cols
        ox = pad + c * (thumb_w + pad)
        oy = header_h + pad + r * (thumb_h + caption_h + pad)
        with Image.open(sp) as im:
            thumb = im.convert("RGB").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
        sheet.paste(thumb, (ox, oy))

        draw.rectangle([ox, oy + thumb_h, ox + thumb_w, oy + thumb_h + caption_h], fill=(30, 41, 59))
        if idx < len(beats_meta):
            b = beats_meta[idx]
            line1 = f"Beat {b.get('id', idx)} | {b.get('start', 0):.1f}-{b.get('end', 0):.1f}s"
            line2 = f"{b.get('template', '-')} | {b.get('transition') or 'OPEN'}"
        else:
            line1 = sp.name
            line2 = f"still #{idx}"
        draw.text((ox + 8, oy + thumb_h + 6), line1[:34], fill=(250, 204, 21), font=font_cap)
        draw.text((ox + 8, oy + thumb_h + 25), line2[:34], fill=(203, 213, 225), font=font_cap)

    sheet.save(out_p, format="PNG")
    return out_p


def _resolve_paths(
    project_dir: str | Path,
    *,
    manifest_path: str | Path | None = None,
    registry_path: str | Path | None = None,
    qa_sheet_path: str | Path | None = None,
    contact_sheet_path: str | Path | None = None,
    preview_dir: str | Path | None = None,
    approval_path: str | Path | None = None,
) -> dict[str, Path]:
    pdir = Path(project_dir).resolve()
    return {
        "project_dir": pdir,
        "manifest": Path(manifest_path).resolve() if manifest_path else (pdir / "scene_manifest.json"),
        "registry": Path(registry_path).resolve() if registry_path else (pdir / "assets_registry.json"),
        "qa_sheet": Path(qa_sheet_path).resolve() if qa_sheet_path else (pdir / "cutout_qa_sheet.png"),
        "contact_sheet": Path(contact_sheet_path).resolve() if contact_sheet_path else (pdir / "contact_sheet.png"),
        "preview_dir": Path(preview_dir).resolve() if preview_dir else (pdir / "preview_clips"),
        "approval": Path(approval_path).resolve() if approval_path else (pdir / "APPROVAL.json"),
        "state_file": pdir / "approval_state.json",
    }


def _is_valid_png_image(path: Path) -> bool:
    """Verify file exists and genuinely decodes as a non-trivial PNG image (rejects fake >100B text/garbage)."""
    if not path.exists() or not path.is_file() or path.stat().st_size <= 100:
        return False
    try:
        with Image.open(path) as im:
            if (im.format or "").upper() != "PNG":
                return False
            im.load()
            return im.size[0] >= 16 and im.size[1] >= 16
    except Exception:
        return False


def evaluate_state(
    project_dir: str | Path,
    *,
    manifest_path: str | Path | None = None,
    registry_path: str | Path | None = None,
    qa_sheet_path: str | Path | None = None,
    contact_sheet_path: str | Path | None = None,
    preview_dir: str | Path | None = None,
    approval_path: str | Path | None = None,
    html_path: str | Path | None = None,
    run_gate: bool = False,
) -> dict[str, Any]:
    """Compute current Human Visual Approval Gate state machine status."""
    paths = _resolve_paths(
        project_dir,
        manifest_path=manifest_path,
        registry_path=registry_path,
        qa_sheet_path=qa_sheet_path,
        contact_sheet_path=contact_sheet_path,
        preview_dir=preview_dir,
        approval_path=approval_path,
    )

    missing: list[str] = []
    manifest_sha = normalized_file_sha256(paths["manifest"]) if paths["manifest"].exists() else None
    registry_sha = normalized_file_sha256(paths["registry"]) if paths["registry"].exists() else None

    has_manifest = manifest_sha is not None
    has_registry = registry_sha is not None
    has_qa_sheet = _is_valid_png_image(paths["qa_sheet"])
    has_contact_sheet = _is_valid_png_image(paths["contact_sheet"])
    preview_files = (
        sorted(list(paths["preview_dir"].glob("*.mp4")) + list(paths["preview_dir"].glob("*.png")))
        if paths["preview_dir"].exists()
        else []
    )
    has_previews = len(preview_files) > 0

    if not has_manifest:
        missing.append(f"scene_manifest.json ({paths['manifest']})")
    if not has_registry:
        missing.append(f"assets_registry.json ({paths['registry']})")
    if not has_qa_sheet:
        missing.append(f"Dark+Light cutout QA sheet ({paths['qa_sheet']})")
    if not has_contact_sheet:
        missing.append(f"Contact sheet stills ({paths['contact_sheet']})")
    if not has_previews:
        missing.append(f"Short preview clips ({paths['preview_dir']})")

    vg_res = None
    if run_gate and has_manifest and has_registry:
        vg_res = vg_mod.run_visual_gate(
            manifest_path=paths["manifest"],
            registry_path=paths["registry"],
            html_path=html_path,
            preview_dir=paths["preview_dir"] if has_previews else None,
        )

    approval_data = None
    approval_errors: list[str] = []
    state = "INIT"

    if paths["approval"].exists():
        try:
            loaded_approval = json.loads(paths["approval"].read_text(encoding="utf-8"))
            if not isinstance(loaded_approval, dict):
                approval_errors.append(
                    f"APPROVAL.json root must be a JSON object (got {type(loaded_approval).__name__})"
                )
            else:
                approval_data = loaded_approval
        except Exception as exc:
            approval_errors.append(f"Invalid JSON in APPROVAL.json: {exc}")

    if not has_manifest:
        state = "INIT"
    elif not (has_registry and has_qa_sheet):
        state = "MANIFEST_READY"
    elif not has_contact_sheet:
        state = "ASSETS_QA_READY"
    elif not has_previews:
        state = "CONTACT_SHEET_READY"
    else:
        state = "PREVIEW_CLIPS_READY"
        if vg_res is None or vg_res.get("passed"):
            state = "AWAITING_HUMAN_APPROVAL"

    can_full_render = False
    if approval_data is not None:
        if str(approval_data.get("status") or "").upper() != "APPROVED":
            approval_errors.append(f"APPROVAL.json status is {approval_data.get('status')!r} (expected 'APPROVED')")
        elif not manifest_sha or approval_data.get("manifest_sha256") != manifest_sha:
            state = "STALE_REAPPROVAL_REQUIRED"
            approval_errors.append(
                f"Manifest hash mismatch: APPROVAL.json={str(approval_data.get('manifest_sha256'))[:12]} "
                f"!= current={str(manifest_sha)[:12]} (re-approval required)"
            )
        elif registry_sha and approval_data.get("registry_sha256") != registry_sha:
            state = "STALE_REAPPROVAL_REQUIRED"
            approval_errors.append(
                f"Registry hash mismatch: APPROVAL.json={str(approval_data.get('registry_sha256') or 'missing')[:12]} "
                f"!= current={str(registry_sha)[:12]} (re-approval required)"
            )
        elif not missing and (vg_res is None or vg_res.get("passed")):
            state = "APPROVED"
            can_full_render = True
        else:
            approval_errors.append("APPROVAL.json present but prerequisites or visual gate incomplete")

    return {
        "state": state,
        "can_full_render": can_full_render,
        "manifest_sha256": manifest_sha,
        "registry_sha256": registry_sha,
        "missing": missing,
        "approval_errors": approval_errors,
        "preview_files": [str(p) for p in preview_files],
        "visual_gate": vg_res,
        "paths": {k: str(v) for k, v in paths.items()},
    }


def prepare_package(
    project_dir: str | Path,
    *,
    manifest_path: str | Path | None = None,
    registry_path: str | Path | None = None,
    qa_sheet_path: str | Path | None = None,
    contact_sheet_path: str | Path | None = None,
    preview_dir: str | Path | None = None,
    html_path: str | Path | None = None,
) -> dict[str, Any]:
    """Verify full visual gate + all approval package artifacts and enter AWAITING_HUMAN_APPROVAL."""
    st = evaluate_state(
        project_dir,
        manifest_path=manifest_path,
        registry_path=registry_path,
        qa_sheet_path=qa_sheet_path,
        contact_sheet_path=contact_sheet_path,
        preview_dir=preview_dir,
        html_path=html_path,
        run_gate=True,
    )
    vg_ok = bool(st["visual_gate"] and st["visual_gate"].get("passed"))
    ready = (len(st["missing"]) == 0) and vg_ok
    payload = {
        "state": "AWAITING_HUMAN_APPROVAL" if ready else st["state"],
        "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "manifest_sha256": st["manifest_sha256"],
        "registry_sha256": st["registry_sha256"],
        "package_ready": ready,
        "missing": st["missing"],
        "visual_gate_passed": vg_ok,
        "visual_gate_metrics": (st["visual_gate"] or {}).get("metrics"),
        "visual_gate_errors": (st["visual_gate"] or {}).get("errors"),
        "artifacts": {
            "cutout_qa_sheet": st["paths"]["qa_sheet"],
            "contact_sheet": st["paths"]["contact_sheet"],
            "preview_clips": st["preview_files"],
        },
        "instruction": "STOP here and present QA sheet, contact sheet, and preview clips to the human owner. Do NOT run full render until APPROVAL.json is issued.",
    }
    state_file = Path(st["paths"]["state_file"])
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def approve_project(
    project_dir: str | Path,
    *,
    approver: str,
    note: str = "",
    manifest_path: str | Path | None = None,
    registry_path: str | Path | None = None,
    qa_sheet_path: str | Path | None = None,
    contact_sheet_path: str | Path | None = None,
    preview_dir: str | Path | None = None,
    approval_path: str | Path | None = None,
    html_path: str | Path | None = None,
) -> dict[str, Any]:
    """Issue APPROVAL.json binding manifest_sha256 + registry_sha256 after human approval."""
    if not approver or not approver.strip():
        raise ValueError("Non-empty --approver is required")
    st = evaluate_state(
        project_dir,
        manifest_path=manifest_path,
        registry_path=registry_path,
        qa_sheet_path=qa_sheet_path,
        contact_sheet_path=contact_sheet_path,
        preview_dir=preview_dir,
        approval_path=approval_path,
        html_path=html_path,
        run_gate=True,
    )
    if st["missing"]:
        raise RuntimeError(f"Cannot approve: missing approval package artifacts: {st['missing']}")
    if not (st["visual_gate"] and st["visual_gate"].get("passed")):
        errs = (st["visual_gate"] or {}).get("errors") or ["visual gate did not run"]
        raise RuntimeError(f"Cannot approve: --visual-gate failed: {errs}")

    approval_payload = {
        "status": "APPROVED",
        "approver": approver.strip(),
        "approved_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "note": note.strip(),
        "manifest_sha256": st["manifest_sha256"],
        "registry_sha256": st["registry_sha256"],
        "artifacts": {
            "cutout_qa_sheet": st["paths"]["qa_sheet"],
            "contact_sheet": st["paths"]["contact_sheet"],
            "preview_clips": st["preview_files"],
        },
        "visual_gate_metrics": st["visual_gate"]["metrics"],
    }
    ap_file = Path(st["paths"]["approval"])
    ap_file.parent.mkdir(parents=True, exist_ok=True)
    ap_file.write_text(json.dumps(approval_payload, indent=2) + "\n", encoding="utf-8")

    state_file = Path(st["paths"]["state_file"])
    state_file.write_text(
        json.dumps(
            {
                "state": "APPROVED",
                "updated_at": approval_payload["approved_at"],
                "manifest_sha256": st["manifest_sha256"],
                "registry_sha256": st["registry_sha256"],
                "approval_file": str(ap_file),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return approval_payload


def main() -> None:
    ap = argparse.ArgumentParser(description="Editorial Motion v13 Human Visual Approval Gate State Machine")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def _add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--project-dir", required=True, help="Video project directory")
        p.add_argument("--manifest", default=None)
        p.add_argument("--assets-registry", default=None)
        p.add_argument("--qa-sheet", default=None)
        p.add_argument("--contact-sheet", default=None)
        p.add_argument("--preview-dir", default=None)
        p.add_argument("--approval", default=None)
        p.add_argument("--html", default=None)

    p_stat = sub.add_parser("status", help="Inspect current approval gate state")
    _add_common(p_stat)
    p_stat.add_argument("--run-gate", action="store_true")

    p_cs = sub.add_parser("build-contact-sheet", help="Stitch still_*.png into labeled contact_sheet.png")
    p_cs.add_argument("--stills-dir", required=True)
    p_cs.add_argument("--out", required=True)
    p_cs.add_argument("--manifest", default=None)

    p_prep = sub.add_parser("prepare-package", help="Validate visual gate + artifacts and enter AWAITING_HUMAN_APPROVAL")
    _add_common(p_prep)

    p_app = sub.add_parser("approve", help="Record explicit human approval in APPROVAL.json bound to manifest SHA-256")
    _add_common(p_app)
    p_app.add_argument("--approver", required=True, help="Human owner name/identifier")
    p_app.add_argument("--note", default="", help="Optional approval note")

    p_ver = sub.add_parser("verify", help="Verify APPROVAL.json exists and matches current manifest + registry SHA-256")
    _add_common(p_ver)

    args = ap.parse_args()

    if args.cmd == "build-contact-sheet":
        out = build_contact_sheet(args.stills_dir, args.out, manifest_path=args.manifest)
        print(json.dumps({"ok": True, "contact_sheet": str(out)}, indent=2))
        sys.exit(0)

    if args.cmd == "status":
        st = evaluate_state(
            args.project_dir,
            manifest_path=args.manifest,
            registry_path=args.assets_registry,
            qa_sheet_path=args.qa_sheet,
            contact_sheet_path=args.contact_sheet,
            preview_dir=args.preview_dir,
            approval_path=args.approval,
            html_path=args.html,
            run_gate=args.run_gate,
        )
        print(json.dumps(st, indent=2))
        sys.exit(0)

    if args.cmd == "prepare-package":
        res = prepare_package(
            args.project_dir,
            manifest_path=args.manifest,
            registry_path=args.assets_registry,
            qa_sheet_path=args.qa_sheet,
            contact_sheet_path=args.contact_sheet,
            preview_dir=args.preview_dir,
            html_path=args.html,
        )
        print(json.dumps(res, indent=2))
        sys.exit(0 if res["package_ready"] else 1)

    if args.cmd == "approve":
        try:
            res = approve_project(
                args.project_dir,
                approver=args.approver,
                note=args.note,
                manifest_path=args.manifest,
                registry_path=args.assets_registry,
                qa_sheet_path=args.qa_sheet,
                contact_sheet_path=args.contact_sheet,
                preview_dir=args.preview_dir,
                approval_path=args.approval,
                html_path=args.html,
            )
            print(json.dumps(res, indent=2))
            sys.exit(0)
        except Exception as exc:
            print(json.dumps({"approved": False, "error": str(exc)}, indent=2), file=sys.stderr)
            sys.exit(1)

    if args.cmd == "verify":
        st = evaluate_state(
            args.project_dir,
            manifest_path=args.manifest,
            registry_path=args.assets_registry,
            qa_sheet_path=args.qa_sheet,
            contact_sheet_path=args.contact_sheet,
            preview_dir=args.preview_dir,
            approval_path=args.approval,
            html_path=args.html,
            run_gate=False,
        )
        print(json.dumps(st, indent=2))
        sys.exit(0 if st["can_full_render"] else 1)


if __name__ == "__main__":
    main()
