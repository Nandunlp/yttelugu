#!/usr/bin/env python3
"""Pick the next episode from episodes/queue.json and track progress.

  python scripts/next_episode.py                 -> writes GitHub step outputs (or prints) for the next episode
  python scripts/next_episode.py --mark-done 3   -> archives output/ files to episodes/ep03/ and records it

An episode is only marked done if its package has all scenes AND the SEO section.
"""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from episode_parse import parse_scenes, parse_title, seo_section  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
QUEUE = ROOT / "episodes" / "queue.json"
STATE = ROOT / "episodes" / "state.json"


def load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def pick():
    queue = load(QUEUE, {"episodes": []})["episodes"]
    done = set(load(STATE, {"done": []})["done"])
    for ep in queue:
        if ep["number"] not in done:
            return ep
    return None


def emit(name, value):
    out = os.environ.get("GITHUB_OUTPUT")
    value = str(value)
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"{name}<<__EOF__\n{value}\n__EOF__\n")
    else:
        print(f"{name}={value}")


def mark_done(number, total=60):
    pkg = ROOT / "output" / "episode_package.md"
    if not pkg.is_file():
        raise SystemExit("ERROR: output/episode_package.md missing.")
    text = pkg.read_text(encoding="utf-8")
    ep_no, _ = parse_title(text)
    if ep_no != str(number):
        raise SystemExit(f"ERROR: package is for episode {ep_no!r}, not {number}.")
    if len(parse_scenes(text)) < total or not seo_section(text):
        raise SystemExit("ERROR: package is incomplete (missing scenes or SEO); not marking done.")
    dest = ROOT / "episodes" / f"ep{number:02d}"
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("episode_package.md", "youtube_metadata.json", "production_manifest.csv"):
        src = ROOT / "output" / name
        if src.is_file():
            shutil.copy2(src, dest / name)
    state = load(STATE, {"done": []})
    state["done"] = sorted(set(state["done"]) | {number})
    STATE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    print(f"Episode {number} archived to {dest.relative_to(ROOT)} and marked done.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mark-done", type=int)
    args = ap.parse_args()
    if args.mark_done is not None:
        return mark_done(args.mark_done)
    ep = pick()
    if not ep:
        emit("has_episode", "false")
        print("Queue is empty: add more episodes to episodes/queue.json.")
        return
    emit("has_episode", "true")
    emit("number", ep["number"])
    emit("title", ep["title"])
    emit("outline", ep["outline"])
    emit("scene_offset", ep.get("scene_offset", 0))


if __name__ == "__main__":
    main()
