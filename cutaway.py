"""Convert an authorized spoken video + SRT into timed public-domain cutaways, preview MP4, plan.json, and a native Jianying draft via jianying-editing-suite."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

import pysubs2

from search import select

IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png"})
UPSTREAM_SUITE_URL = "https://github.com/Monica-423/jianying-editing-suite"


@dataclass(frozen=True)
class RhythmConfig:
    """Deterministic pacing and coverage guardrails for cutaway B-roll placement."""

    intro_ms: int = 3000
    offset_ms: int = 150
    min_shot_ms: int = 2000
    max_shot_ms: int = 5000
    gap_ms: int = 1500
    max_coverage: float = 0.55
    width: int = 1280
    height: int = 720
    fps: int = 30


DEFAULT_RHYTHM = RhythmConfig()


def ff(*args: Any) -> None:
    """Run an FFmpeg command cleanly with non-interactive flags."""
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *map(str, args)],
        check=True,
    )


def duration(path: Path | str) -> int:
    """Return media duration in milliseconds via ffprobe."""
    raw = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(path),
        ]
    )
    return round(float(raw) * 1000)


def window(
    start: int,
    end: int,
    total: int,
    plan: list[dict[str, Any]],
    cfg: RhythmConfig = DEFAULT_RHYTHM,
) -> tuple[int, int] | None:
    """Compute an eligible [begin, stop] millisecond slot under intro, gap, duration, and coverage limits."""
    begin = max(start + cfg.offset_ms, plan[-1]["end"] + cfg.gap_ms if plan else cfg.intro_ms)
    used_ms = sum(item["end"] - item["start"] for item in plan)
    remaining = int(total * cfg.max_coverage) - used_ms
    stop = min(end, begin + cfg.max_shot_ms, begin + remaining, total)
    return (begin, stop) if stop - begin >= cfg.min_shot_ms else None


def load_cues(srt: Path) -> pysubs2.SSAFile:
    """Load and validate a chronologically ordered, non-overlapping UTF-8 SRT file."""
    cues = pysubs2.load(str(srt), encoding="utf-8-sig")
    cues.sort()
    if not cues:
        raise ValueError("SRT file contains no subtitle cues")
    for idx, cue in enumerate(cues):
        if cue.start < 0 or cue.end <= cue.start:
            raise ValueError(f"Invalid timestamp range at cue {idx + 1}")
        if idx > 0 and cue.start < cues[idx - 1].end:
            raise ValueError(f"Provide non-overlapping SRT cues (overlap at cue {idx + 1})")
    return cues


def plan_slots(
    cues: pysubs2.SSAFile,
    total_ms: int,
    mapping: dict[str, str] | None = None,
    limit: int = 10,
    cfg: RhythmConfig = DEFAULT_RHYTHM,
) -> list[dict[str, Any]]:
    """Simulate slot placement offline without network calls (used by --dry-run and tests)."""
    simulated: list[dict[str, Any]] = []
    queries_used = 0
    for idx, cue in enumerate(cues, 1):
        if queries_used >= limit:
            break
        text = " ".join(cue.plaintext.split())
        query = (mapping.get(str(idx)) or "").strip() if mapping is not None else text[:64].strip()
        if not query:
            continue
        slot = window(cue.start, cue.end, total_ms, simulated, cfg)
        if not slot:
            continue
        queries_used += 1
        simulated.append(
            {
                "cue": idx,
                "start": slot[0],
                "end": slot[1],
                "duration_ms": slot[1] - slot[0],
                "text": text,
                "query": query,
            }
        )
    return simulated


def build_plan(
    base: Path,
    cues: pysubs2.SSAFile,
    plan: list[dict[str, Any]],
    total: int,
    cfg: RhythmConfig = DEFAULT_RHYTHM,
) -> dict[str, Any]:
    """Build a schema_version=2 timeline plan consumed by Monica-423/jianying-editing-suite."""

    def uid() -> str:
        return str(uuid.uuid4()).upper()

    def seg(start_ms: int, end_ms: int, **extra: Any) -> dict[str, Any]:
        return {
            "id": uid(),
            "start_us": int(start_ms) * 1000,
            "duration_us": int(end_ms - start_ms) * 1000,
            **extra,
        }

    base_path = Path(base)
    base_ref = base_path.name if base_path.parent != Path(".") else str(base_path)

    tracks: list[dict[str, Any]] = [
        {
            "id": uid(),
            "type": "video",
            "segments": [seg(0, total, path=base_ref, volume=1)],
        },
        {
            "id": uid(),
            "type": "video",
            "segments": [
                seg(shot["start"], shot["end"], path=shot["clip"], volume=0) for shot in plan
            ],
        },
        {
            "id": uid(),
            "type": "text",
            "segments": [
                seg(
                    cue.start,
                    cue.end,
                    text=cue.plaintext,
                    style={"size": 6, "align": 1},
                    border={"width": 28},
                    clip_settings={"transform_y": -0.77},
                )
                for cue in cues
            ],
        },
    ]

    return {
        "schema_version": 2,
        "upstream_suite": UPSTREAM_SUITE_URL,
        "project": {"width": cfg.width, "height": cfg.height, "fps": cfg.fps},
        "tracks": tracks,
    }


def _find_backend_in_root(root: Path) -> tuple[Path, Path] | None:
    """Locate draft_backend.py and optional bundled Python inside a suite checkout or deployment workspace."""
    candidates: list[tuple[Path, Path]] = []

    deploy_file = root / "deployment.json"
    if deploy_file.is_file():
        try:
            receipt = json.loads(deploy_file.read_text(encoding="utf-8-sig"))
            src = receipt.get("source")
            if src:
                src_root = (root / src).resolve()
                py_cand = root / ".local/runtime/python/python.exe"
                candidates.append(
                    (
                        src_root
                        / "third-party/jianying-draft-collab/skills/jianying-draft-collab/assets/runtime/scripts/draft_backend.py",
                        py_cand if py_cand.is_file() else Path(sys.executable),
                    )
                )
        except Exception:
            pass

    direct_paths = [
        root / "scripts/draft_backend.py",
        root / "assets/runtime/scripts/draft_backend.py",
        root / "domain/release/assets/engine/scripts/draft_backend.py",
        root
        / "third-party/jianying-draft-collab/skills/jianying-draft-collab/assets/runtime/scripts/draft_backend.py",
    ]
    for backend in direct_paths:
        py_cand = root / ".local/runtime/python/python.exe"
        candidates.append((backend, py_cand if py_cand.is_file() else Path(sys.executable)))

    for backend, py_exec in candidates:
        if backend.is_file():
            return backend.resolve(), py_exec
    return None


def resolve_jianying_suite(suite_dir: Path | None = None) -> tuple[Path, Path]:
    """Require and resolve Monica-423/jianying-editing-suite (native Jianying 11.9 / 12.1.0.15067 backend)."""
    search_roots: list[Path] = []
    if suite_dir is not None:
        search_roots.append(Path(suite_dir).expanduser())
    for env_key in ("JY_ASC_RUNTIME", "JIANYING_EDITING_SUITE_HOME"):
        val = os.environ.get(env_key, "").strip()
        if val:
            search_roots.append(Path(val).expanduser())
    search_roots.append(Path.home() / "jianying-editing-suite")

    for root in search_roots:
        if root.exists():
            found = _find_backend_in_root(root)
            if found:
                return found

    raise RuntimeError(
        "Missing required upstream Jianying Editing Suite ("
        f"{UPSTREAM_SUITE_URL}). "
        "Cutaway relies on jianying-editing-suite (>= v0.1.4, verified on Windows Jianying Pro 11.9 & 12.1.0.15067) "
        "to build, validate, and register native editable drafts. "
        "Install the suite per INSTALL_PROMPT.md and pass --jianying-suite <PATH> or set JIANYING_EDITING_SUITE_HOME "
        "(or pass --skip-draft to output preview.mp4 and plan.json only)."
    )


def normalize(
    src: Path,
    dst: Path,
    ms: int,
    cfg: RhythmConfig = DEFAULT_RHYTHM,
) -> None:
    """Normalize a verified photo or video clip into muted 16:9 letterbox-blur H.264."""
    src = Path(src)
    photo = src.suffix.lower() in IMAGE_EXTENSIONS
    input_args = ["-framerate", str(cfg.fps)] if photo else []
    if not photo and duration(src) < ms:
        raise ValueError("video shorter than requested shot")

    w, h = cfg.width, cfg.height
    vf = (
        f"[0:v]split=2[bg][fg];"
        f"[bg]scale={w}:{h}:force_original_aspect_ratio=increase,"
        f"crop={w}:{h},boxblur=28:2,eq=brightness=-0.22[b];"
        f"[fg]scale={w}:{h}:force_original_aspect_ratio=decrease[f];"
        f"[b][f]overlay=(W-w)/2:(H-h)/2,setsar=1,fps={cfg.fps},format=yuv420p"
    )
    if photo:
        pad_sec = max(6, int(ms / 1000) + 2)
        vf += f",tpad=stop_mode=clone:stop_duration={pad_sec}"

    ff(
        *input_args,
        "-i",
        src,
        "-filter_complex",
        vf,
        "-t",
        ms / 1000,
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "19",
        dst,
    )


def draft(
    out: Path,
    plan_file: Path,
    jianying_suite: Path | None = None,
    draft_name: str = "Cutaway",
    register: bool = False,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Build and validate a native Jianying 11.9 / 12.1.0.15067 draft via jianying-editing-suite."""
    backend, py_exec = resolve_jianying_suite(jianying_suite)
    out = Path(out).resolve()
    stage_dir = out / "stage"
    destination = (Path(projects_root).resolve() / draft_name) if projects_root else (out / draft_name)

    subprocess.run(
        [
            str(py_exec),
            str(backend),
            "create",
            "--plan",
            str(plan_file.resolve()),
            "--output",
            str(stage_dir),
            "--destination",
            str(destination),
        ],
        cwd=out,
        check=True,
    )
    subprocess.run(
        [str(py_exec), str(backend), "validate", str(stage_dir)],
        cwd=out,
        check=True,
    )

    receipt: dict[str, Any] = {
        "upstream_suite": UPSTREAM_SUITE_URL,
        "backend": str(backend),
        "plan": str(plan_file.resolve()),
        "stage": str(stage_dir),
        "destination": str(destination),
        "validated": True,
        "registered": False,
    }

    if register:
        install_cmd = [str(py_exec), str(backend), "install-copy", str(stage_dir)]
        if projects_root is not None:
            install_cmd += ["--projects", str(Path(projects_root).resolve())]
        subprocess.run(install_cmd, cwd=out, check=True)
        receipt["registered"] = True

    (out / "draft-receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return receipt


def preview(
    out: Path,
    base: Path,
    plan: list[dict[str, Any]],
    cfg: RhythmConfig = DEFAULT_RHYTHM,
) -> Path:
    """Render an independent H.264 preview MP4 with audio preserved and burned-in subtitles."""
    w, h = cfg.width, cfg.height
    cmd: list[str] = ["ffmpeg", "-loglevel", "error", "-nostdin", "-y", "-i", str(base)]
    filters = [
        f"[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1[v0]"
    ]
    for idx, shot in enumerate(plan, 1):
        cmd += ["-i", shot["clip"]]
        a, b = shot["start"] / 1000, shot["end"] / 1000
        filters.append(f"[{idx}:v]setpts=PTS-STARTPTS+{a}/TB[c{idx}]")
        filters.append(f"[v{idx - 1}][c{idx}]overlay=eof_action=pass:enable='between(t,{a},{b})'[v{idx}]")

    filters.append(
        f"[v{len(plan)}]subtitles=captions.srt:"
        "force_style='FontName=Microsoft YaHei,FontSize=20,MarginV=22,Outline=1'[v]"
    )
    subprocess.run(
        cmd
        + [
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[v]",
            "-map",
            "0:a?",
            "-c:a",
            "aac",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "preview.mp4",
        ],
        cwd=out,
        check=True,
    )
    return Path(out) / "preview.mp4"


def run(
    srt: Path,
    out: Path,
    video: Path | None = None,
    shots: Path | None = None,
    limit: int = 10,
    dry_run: bool = False,
    skip_preview: bool = False,
    skip_draft: bool = False,
    jianying_suite: Path | None = None,
    draft_name: str = "Cutaway",
    register: bool = False,
    projects_root: Path | None = None,
    intro_ms: int = DEFAULT_RHYTHM.intro_ms,
    gap_ms: int = DEFAULT_RHYTHM.gap_ms,
    max_coverage: float = DEFAULT_RHYTHM.max_coverage,
) -> int:
    """Execute the Cutaway pipeline from SRT to verified cutaways, preview MP4, plan.json, and Jianying draft."""
    cfg = RhythmConfig(intro_ms=intro_ms, gap_ms=gap_ms, max_coverage=max_coverage)
    cues = load_cues(srt)
    mapping: dict[str, str] | None = (
        json.loads(shots.read_text(encoding="utf-8-sig")) if shots else None
    )
    total = duration(video) if video else cues[-1].end
    if cues[-1].end > total + 50:
        raise ValueError("Subtitles exceed video length")

    if dry_run:
        simulated = plan_slots(cues, total, mapping=mapping, limit=limit, cfg=cfg)
        covered_ms = sum(item["duration_ms"] for item in simulated)
        ratio = (covered_ms / total * 100) if total else 0.0
        print(
            json.dumps(
                {
                    "mode": "dry-run",
                    "upstream_suite": UPSTREAM_SUITE_URL,
                    "plan_schema_version": 2,
                    "total_ms": total,
                    "cues": len(cues),
                    "planned_shots": len(simulated),
                    "coverage_percent": round(ratio, 1),
                    "rhythm": asdict(cfg),
                    "slots": simulated,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if simulated else 1

    if not skip_draft:
        # Fail fast before spending SearchPro quota if upstream Jianying suite is not configured.
        resolve_jianying_suite(jianying_suite)

    out = out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    cues.save(str(out / "captions.srt"))

    base = out / "main.mp4"
    if video:
        ff(
            "-i",
            video,
            "-vf",
            (
                f"scale={cfg.width}:{cfg.height}:force_original_aspect_ratio=decrease,"
                f"pad={cfg.width}:{cfg.height}:(ow-iw)/2:(oh-ih)/2,setsar=1"
            ),
            "-r",
            str(cfg.fps),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            base,
        )
    else:
        ff(
            "-f",
            "lavfi",
            "-i",
            f"color=c=0x07162d:s={cfg.width}x{cfg.height}:r={cfg.fps}",
            "-t",
            total / 1000,
            base,
        )

    plan: list[dict[str, Any]] = []
    audit_log: list[dict[str, Any]] = []
    used_hashes: set[str] = set()

    for idx, cue in enumerate(cues, 1):
        if len(audit_log) >= limit:
            break
        text = " ".join(cue.plaintext.split())
        query = (mapping.get(str(idx)) or "").strip() if mapping is not None else text[:64].strip()
        slot = window(cue.start, cue.end, total, plan, cfg)
        if not slot or not query:
            continue

        audit: dict[str, Any] = {"cue": idx, "query": query, "skipped": []}
        audit_log.append(audit)
        try:
            item = select(query, out, used_hashes, audit["skipped"])
            if item:
                start_ms, end_ms = slot
                clip_name = f"shot-{idx:03d}.mp4"
                normalize(out / item["file"], out / clip_name, end_ms - start_ms, cfg)
                item.update(start=start_ms, end=end_ms, cue=idx, clip=clip_name)
                used_hashes.add(item["sha256"])
                plan.append(item)
                audit["result"] = item["name"]
        except Exception as exc:
            audit["error"] = f"{type(exc).__name__}: {exc}"

        print(idx, audit.get("result", audit.get("error", "unmatched")), flush=True)
        (out / "search.json").write_text(
            json.dumps(audit_log, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    (out / "sources.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    plan_doc = build_plan(base, cues, plan, total, cfg)
    plan_file = out / "plan.json"
    plan_file.write_text(json.dumps(plan_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    if not skip_preview:
        preview(out, base, plan, cfg)

    draft_receipt = None
    if not skip_draft:
        draft_receipt = draft(
            out,
            plan_file,
            jianying_suite=jianying_suite,
            draft_name=draft_name,
            register=register,
            projects_root=projects_root,
        )

    covered_ms = sum(item["end"] - item["start"] for item in plan)
    manifest = {
        "upstream_suite": UPSTREAM_SUITE_URL,
        "total_ms": total,
        "cues": len(cues),
        "shots": len(plan),
        "coverage_percent": round((covered_ms / total * 100) if total else 0.0, 1),
        "rhythm": asdict(cfg),
        "plan_file": "plan.json",
        "preview": None if skip_preview else "preview.mp4",
        "draft_receipt": draft_receipt,
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Shots: {len(plan)} (coverage {manifest['coverage_percent']}%)")
    return 0 if plan else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("srt", type=Path, help="Chronologically sorted UTF-8 SRT file")
    parser.add_argument("out", type=Path, help="Fresh output directory for media, manifests, plan.json, and draft")
    parser.add_argument("--video", type=Path, help="Optional A-roll talking-head video")
    parser.add_argument("--shots", type=Path, help="JSON mapping one-based cue numbers to English queries")
    parser.add_argument("--limit", type=int, default=10, help="Maximum SearchPro queries per run (default: 10)")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate SRT and compute rhythm slots offline without SearchPro, FFmpeg, or Jianying calls",
    )
    parser.add_argument("--skip-preview", action="store_true", help="Skip rendering preview.mp4")
    parser.add_argument(
        "--skip-draft",
        action="store_true",
        help="Output preview.mp4 and plan.json without invoking jianying-editing-suite",
    )
    parser.add_argument(
        "--jianying-suite",
        type=Path,
        help="Path to Monica-423/jianying-editing-suite deployment workspace or checkout",
    )
    parser.add_argument("--draft-name", default="Cutaway", help="Target Jianying draft folder name")
    parser.add_argument(
        "--register",
        action="store_true",
        help="Register the validated draft onto the local Jianying Pro home screen (requires Jianying exited)",
    )
    parser.add_argument("--projects-root", type=Path, help="Optional explicit Jianying Drafts root directory")
    parser.add_argument("--intro-ms", type=int, default=DEFAULT_RHYTHM.intro_ms, help="Intro hold in ms")
    parser.add_argument("--gap-ms", type=int, default=DEFAULT_RHYTHM.gap_ms, help="Minimum gap between cutaways in ms")
    parser.add_argument(
        "--max-coverage",
        type=float,
        default=DEFAULT_RHYTHM.max_coverage,
        help="Maximum B-roll coverage ratio (0..1, default: 0.55)",
    )
    return parser


if __name__ == "__main__":
    raise SystemExit(run(**vars(build_parser().parse_args())))
