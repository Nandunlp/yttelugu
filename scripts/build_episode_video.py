#!/usr/bin/env python3
"""Build the full episode MP4 (+ Telugu SRT captions) from scene visuals and scene audio.

Inputs
  output/episode_package.md      scene list, speakers, Telugu dialogue
  output/audio/scene_001.wav ... per-scene voice (from generate_telugu_audio.py)
  assets/**/S01.mp4 or S01.png   per-scene visual: a video clip (Google Flow, Wan2.1, ...)
                                 or a still image (animated with a slow zoom).
                                 Names: S01, S1, scene_01, scene_001 ... any .mp4/.mov/.png/.jpg/.webp

Outputs
  output/episode_final.mp4       1920x1080, 24 fps, H.264 + AAC
  output/episode.srt             Telugu captions timed to each scene
  output/build_report.json       what was used, what was missing, total length

This script never uploads anything. Requires ffmpeg and ffprobe.
"""
import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from episode_parse import parse_scenes, parse_title  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
W, H, FPS = 1920, 1080, 24


def run(cmd):
    r = subprocess.run([str(c) for c in cmd], text=True, capture_output=True)
    if r.returncode:
        raise RuntimeError(f"{' '.join(map(str, cmd[:3]))} failed:\n{r.stderr[-2500:]}")
    return r.stdout


def media_seconds(path):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "default=noprint_wrappers=1:nokey=1", path])
    return float(out.strip())


def scene_number(path):
    m = re.search(r"(?:scene|s)[ _-]*0*(\d+)", path.stem, re.I)
    return int(m.group(1)) if m else None


def index_visuals(dirs):
    """Map scene number -> file. Videos win over images; later dirs do not override earlier ones."""
    found = {}
    for d in dirs:
        d = Path(d)
        if not d.exists():
            continue
        for p in sorted(d.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in VIDEO_EXT | IMAGE_EXT:
                continue
            n = scene_number(p)
            if n is None:
                continue
            cur = found.get(n)
            if cur is None or (p.suffix.lower() in VIDEO_EXT and cur.suffix.lower() in IMAGE_EXT):
                found[n] = p
    return found


def srt_time(seconds):
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def wrap_caption(text, width=38):
    """Wrap on spaces so a caption has at most 2-3 short lines on a phone."""
    words, lines, cur = text.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return "\n".join(lines)


def build_segment(visual, audio, seconds, out, loud=True):
    af = "aresample=48000,"
    if audio and loud:
        af += "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,"
    af += f"apad,atrim=duration={seconds:.3f},asetpts=PTS-STARTPTS"
    frames = int(round(seconds * FPS))
    fit = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black"
    cmd = ["ffmpeg", "-y", "-v", "error"]
    if visual is None:  # placeholder card
        cmd += ["-f", "lavfi", "-i", f"color=c=0x1b0f06:s={W}x{H}:r={FPS}"]
        vf = "format=yuv420p"
    elif visual.suffix.lower() in IMAGE_EXT:
        cmd += ["-loop", "1", "-framerate", str(FPS), "-i", visual]
        # Slow Ken Burns zoom so a still picture does not feel frozen.
        vf = (f"scale=2880:-2,zoompan=z='min(zoom+0.0006,1.12)':d={frames}"
              f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={W}x{H}:fps={FPS},format=yuv420p")
    else:
        cmd += ["-i", visual]
        vf = f"{fit},fps={FPS},tpad=stop_mode=clone:stop_duration={seconds:.3f},format=yuv420p"
    if audio:
        cmd += ["-i", audio]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
    cmd += ["-filter_complex", f"[0:v]{vf}[v];[1:a]{af}[a]", "-map", "[v]", "-map", "[a]",
            "-t", f"{seconds:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-ac", "2", "-movflags", "+faststart", out]
    run(cmd)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--package", default="output/episode_package.md")
    ap.add_argument("--audio", default="output/audio")
    ap.add_argument("--visuals", nargs="+", default=["assets/flow-clips", "assets/scene-stills", "assets/scenes"])
    ap.add_argument("--output", default="output/episode_final.mp4")
    ap.add_argument("--srt", default="output/episode.srt")
    ap.add_argument("--seconds", type=float, default=10.0, help="minimum scene length")
    ap.add_argument("--music", default="", help="optional background music file")
    ap.add_argument("--music-volume", type=float, default=0.08)
    ap.add_argument("--allow-placeholder", action="store_true",
                    help="use a dark card where a scene has no visual (for testing only)")
    ap.add_argument("--allow-silent", action="store_true",
                    help="allow scenes with no voice audio (silence)")
    ap.add_argument("--no-loudnorm", action="store_true")
    args = ap.parse_args()

    for b in ("ffmpeg", "ffprobe"):
        if not shutil.which(b):
            raise SystemExit(f"ERROR: {b} not found in PATH.")
    package = (ROOT / args.package) if not Path(args.package).is_absolute() else Path(args.package)
    audio_dir = (ROOT / args.audio) if not Path(args.audio).is_absolute() else Path(args.audio)
    out = (ROOT / args.output) if not Path(args.output).is_absolute() else Path(args.output)
    srt_path = (ROOT / args.srt) if not Path(args.srt).is_absolute() else Path(args.srt)
    if not package.is_file():
        raise SystemExit(f"ERROR: {package} not found.")

    text = package.read_text(encoding="utf-8")
    episode, title = parse_title(text)
    scenes = parse_scenes(text)
    if not scenes:
        raise SystemExit("ERROR: no scenes found in the episode package.")

    # Guard against mixing audio from another episode.
    am = audio_dir / "audio_manifest.csv"
    if am.is_file():
        with am.open(encoding="utf-8", newline="") as f:
            row = next(csv.DictReader(f), None)
        if row and episode and row.get("episode") not in ("", episode):
            raise SystemExit(f"ERROR: audio in {audio_dir} is for episode {row.get('episode')}, "
                             f"but the package is episode {episode}.")

    vis_dirs = [(ROOT / d) if not Path(d).is_absolute() else Path(d) for d in args.visuals]
    visuals = index_visuals(vis_dirs)

    missing_visual, missing_audio = [], []
    for s in scenes:
        n = s["number"]
        s["visual"] = visuals.get(n)
        a = audio_dir / f"scene_{n:03d}.wav"
        s["audio"] = a if a.is_file() else None
        if s["visual"] is None:
            missing_visual.append(n)
        if s["audio"] is None and s["dialogue"]:
            missing_audio.append(n)
    problems = []
    if missing_visual and not args.allow_placeholder:
        problems.append(f"no picture/clip for scenes: {missing_visual}")
    if missing_audio and not args.allow_silent:
        problems.append(f"no voice audio for scenes: {missing_audio}")
    if problems:
        raise SystemExit("ERROR: " + "; ".join(problems) +
                         f"\nLooked for visuals in: {[str(d) for d in vis_dirs]} and audio in {audio_dir}.")

    out.parent.mkdir(parents=True, exist_ok=True)
    srt_lines, t, segments = [], 0.0, []
    with tempfile.TemporaryDirectory(prefix="td-episode-") as tmp:
        tmp = Path(tmp)
        for idx, s in enumerate(scenes, 1):
            adur = media_seconds(s["audio"]) if s["audio"] else 0.0
            seconds = max(args.seconds, adur + 0.5)
            seg = tmp / f"seg_{s['number']:04d}.mp4"
            print(f"Scene {s['number']:02d}: {seconds:.1f}s "
                  f"[{s['visual'].name if s['visual'] else 'PLACEHOLDER'} + "
                  f"{'voice' if s['audio'] else 'silence'}]", flush=True)
            build_segment(s["visual"], s["audio"], seconds, seg, loud=not args.no_loudnorm)
            segments.append(seg)
            if s["dialogue"]:
                start, end = t + 0.3, t + min(seconds - 0.2, adur + 0.4 if adur else seconds - 0.2)
                srt_lines.append(f"{len(srt_lines) + 1}\n{srt_time(start)} --> {srt_time(end)}\n"
                                 f"{wrap_caption(s['dialogue'])}\n")
            t += seconds

        concat = tmp / "concat.txt"
        concat.write_text("".join("file '" + str(p).replace("'", "'\\''") + "'\n" for p in segments),
                          encoding="utf-8")
        music = Path(args.music) if args.music else None
        if music and not music.is_file():
            raise SystemExit(f"ERROR: music file not found: {music}")
        if music:
            run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", concat,
                 "-stream_loop", "-1", "-i", music, "-filter_complex",
                 f"[1:a]volume={args.music_volume},atrim=duration={t:.3f},asetpts=PTS-STARTPTS[m];"
                 "[0:a][m]amix=inputs=2:duration=first:normalize=0:dropout_transition=2[a]",
                 "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                 "-movflags", "+faststart", out])
        else:
            run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", concat,
                 "-c", "copy", "-movflags", "+faststart", out])

    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")
    report = {
        "episode": episode, "title": title, "scenes": len(scenes),
        "seconds": round(t, 1), "video": str(out.relative_to(ROOT)) if out.is_relative_to(ROOT) else str(out),
        "captions": str(srt_path), "placeholder_scenes": missing_visual, "silent_scenes": missing_audio,
    }
    (out.parent / "build_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                                  encoding="utf-8")
    print(f"\nCreated {out} - {len(scenes)} scenes, {t / 60:.1f} minutes")
    print(f"Captions: {srt_path}")
    if missing_visual or missing_audio:
        print(f"WARNING: placeholders for {missing_visual}; silence for {missing_audio}. Do NOT publish this.")
    else:
        print("Watch the whole video once, then approve it before publishing.")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
