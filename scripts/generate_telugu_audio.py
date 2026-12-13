#!/usr/bin/env python3
"""Generate per-scene Telugu audio from output/episode_package.md using Indic Parler-TTS.

* Each speaker gets their own voice description from skills/yt-script/voices.json
  (male/female, age, tone), so Rama, Sita, Vishwamitra... do not all sound alike.
* Designed for a GitHub Actions CPU runner. Every WAV is saved immediately so a
  rerun resumes without regenerating finished scenes.
* Writes output/audio/audio_manifest.csv (scene, speaker, file, seconds, episode)
  and duration_report.csv. Does not publish anything.
"""
import csv
import gc
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from episode_parse import parse_scenes, parse_title  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MD_PATH = Path(os.environ.get("EPISODE_MARKDOWN", ROOT / "output/episode_package.md"))
OUT_DIR = Path(os.environ.get("AUDIO_OUTPUT_DIR", ROOT / "output/audio"))
VOICES_PATH = Path(os.environ.get("VOICES_JSON", ROOT / "skills/yt-script/voices.json"))
MODEL_ID = "ai4bharat/indic-parler-tts"
HF_TOKEN = os.environ.get("HF_TOKEN", "").strip()
SCENE_LIMIT = int(os.environ.get("AUDIO_SCENE_LIMIT", "0") or 0)  # 0 = all (use e.g. 3 for a quick test)

FALLBACK_VOICE = (
    "Prakash speaks in Telugu in a clear, calm and devotional voice at a moderate pace."
)
FALLBACK_QUALITY = "The recording is very clear, studio quality, with no background noise."


def load_voices(path=VOICES_PATH):
    """Return (default_description, quality_suffix, {SPEAKER: description})."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"WARNING: could not read {path} ({exc}); using one default voice.", flush=True)
        return FALLBACK_VOICE, FALLBACK_QUALITY, {}
    voices = {k.upper(): v for k, v in data.get("voices", {}).items()}
    return data.get("default", FALLBACK_VOICE), data.get("quality", FALLBACK_QUALITY), voices


def voice_for(speaker, default, quality, voices):
    return f"{voices.get(speaker.upper(), default)} {quality}".strip()


def main():
    if not HF_TOKEN:
        raise SystemExit(
            "HF_TOKEN secret is missing. Add your Hugging Face read token as a "
            "GitHub Actions secret named HF_TOKEN."
        )
    if not MD_PATH.exists():
        raise SystemExit(f"Episode Markdown not found: {MD_PATH}")

    # Heavy imports only when actually generating (keeps parsing/tests light).
    import numpy as np  # noqa: F401
    import soundfile as sf
    import torch
    from huggingface_hub import HfApi
    from parler_tts import ParlerTTSForConditionalGeneration
    from transformers import AutoTokenizer

    HfApi(token=HF_TOKEN).model_info(MODEL_ID)
    text = MD_PATH.read_text(encoding="utf-8")
    episode, title = parse_title(text)
    scenes = [s for s in parse_scenes(text) if s["dialogue"]]
    if SCENE_LIMIT:
        scenes = scenes[:SCENE_LIMIT]
    if not scenes:
        raise SystemExit("No DIALOGUE lines found in the episode Markdown.")
    default, quality, voices = load_voices()
    unknown = sorted({s["speaker"] for s in scenes} - set(voices))
    if unknown:
        print(f"NOTE: no specific voice for {unknown}; using the default voice. "
              "Add them to skills/yt-script/voices.json.", flush=True)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Episode {episode}: {len(scenes)} dialogue lines -> {OUT_DIR}", flush=True)
    print("GitHub runner has no guaranteed GPU; using CPU. This may take a long time.", flush=True)

    model = ParlerTTSForConditionalGeneration.from_pretrained(MODEL_ID, token=HF_TOKEN).to("cpu")
    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, token=HF_TOKEN)
    desc_tokenizer = AutoTokenizer.from_pretrained(
        model.config.text_encoder._name_or_path, token=HF_TOKEN
    )
    desc_cache = {}

    completed, failures = [], []
    for scene in scenes:
        number, speaker, line = scene["number"], scene["speaker"], scene["dialogue"]
        path = OUT_DIR / f"scene_{number:03d}.wav"
        if path.exists() and path.stat().st_size > 1000:
            print(f"Scene {number:02d}: already complete; skipping", flush=True)
            completed.append((scene, path))
            continue
        try:
            description = voice_for(speaker, default, quality, voices)
            if description not in desc_cache:
                desc_cache[description] = desc_tokenizer(description, return_tensors="pt")
            d = desc_cache[description]
            p = tokenizer(line, return_tensors="pt")
            with torch.inference_mode():
                generated = model.generate(
                    input_ids=d.input_ids,
                    attention_mask=d.attention_mask,
                    prompt_input_ids=p.input_ids,
                    prompt_attention_mask=p.attention_mask,
                )
            audio = generated.detach().float().cpu().numpy().squeeze()
            if audio.size == 0:
                raise RuntimeError("Model returned empty audio.")
            sf.write(str(path), audio, model.config.sampling_rate)
            completed.append((scene, path))
            print(f"Scene {number:02d} [{speaker}]: PASS "
                  f"({len(audio) / model.config.sampling_rate:.1f}s)", flush=True)
            del generated, audio, p
            gc.collect()
        except Exception as exc:  # keep going; report at the end
            failures.append((number, str(exc)))
            print(f"Scene {number:02d}: FAILED: {exc}", flush=True)

    with (OUT_DIR / "audio_manifest.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["episode", "title", "scene", "speaker", "seconds", "file"])
        for scene, path in completed:
            w.writerow([episode, title, scene["number"], scene["speaker"],
                        round(sf.info(str(path)).duration, 2), path.name])
    with (OUT_DIR / "duration_report.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["scene", "duration_seconds", "file"])
        for scene, path in completed:
            w.writerow([scene["number"], round(sf.info(str(path)).duration, 2), path.name])

    print(f"Audio generation finished: {len(completed)}/{len(scenes)} scenes.", flush=True)
    if failures:
        print("Failures:", failures, flush=True)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
