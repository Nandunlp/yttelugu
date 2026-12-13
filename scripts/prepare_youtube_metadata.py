#!/usr/bin/env python3
"""Turn the SEO section of output/episode_package.md into output/youtube_metadata.json.

One Gemini call asks for strict JSON (title, description, tags). If the call fails or the
JSON is unusable, a safe fallback is built from the episode title. Everything is cleaned to
meet YouTube's limits (title <= 100 chars, tags <= 450 chars total, no < or >).

Env: GEMINI_API_KEY, GEMINI_MODEL (optional), YT_CATEGORY_ID (default 22).
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from episode_parse import parse_title, seo_section  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = Path(os.environ.get("EPISODE_MARKDOWN", ROOT / "output/episode_package.md"))
OUT = Path(os.environ.get("YT_METADATA_OUT", ROOT / "output/youtube_metadata.json"))
API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash").strip()
CATEGORY = os.environ.get("YT_CATEGORY_ID", "22").strip()

DISCLOSURE = (
    "\n\nThis video uses AI-generated visuals and AI-generated Telugu voices to retell the "
    "Valmiki Ramayanam. | ఈ వీడియోలో AI సృష్టించిన దృశ్యాలు, స్వరాలు ఉపయోగించబడ్డాయి."
)


def clean(text):
    return re.sub(r"[<>]", "", text or "").strip()


def clean_tags(tags, limit=450):
    out, total = [], 0
    for t in tags or []:
        t = clean(str(t)).lstrip("#").strip()
        if not t or t.lower() in {x.lower() for x in out}:
            continue
        cost = len(t) + (3 if " " in t else 1)  # YouTube counts quotes/commas
        if total + cost > limit:
            break
        out.append(t)
        total += cost
    return out


def ask_gemini(seo, title):
    prompt = f"""From the SEO notes below, produce the final YouTube upload metadata for the
Telugu Ramayanam channel TELUGU DEVOTEE, episode title: {title}

Return ONLY a JSON object, no markdown fences, with exactly these keys:
{{"title": "<=95 characters, the recommended title>",
  "description": "full description, Telugu then English, <=4000 characters, include hashtags at the end",
  "tags": ["at most 15 short tags"]}}
Use only facts present in the notes. Do not invent numbers or promise views.

SEO NOTES:
{seo[:12000]}"""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    body = json.dumps({
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 4000,
                             "responseMimeType": "application/json"},
    }).encode()
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": API_KEY})
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.loads(resp.read().decode())
    text = "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0))


def main():
    if not PACKAGE.is_file():
        raise SystemExit(f"ERROR: {PACKAGE} not found.")
    md = PACKAGE.read_text(encoding="utf-8")
    episode, title = parse_title(md)
    seo = seo_section(md)
    meta, source = {}, "fallback"
    if API_KEY and seo:
        try:
            meta, source = ask_gemini(seo, title), "gemini"
        except (urllib.error.URLError, KeyError, ValueError, IndexError, TimeoutError) as exc:
            print(f"WARNING: Gemini metadata step failed ({exc}); using fallback.", file=sys.stderr)
    elif not API_KEY:
        print("NOTE: GEMINI_API_KEY not set; using fallback metadata.", file=sys.stderr)

    final_title = clean(meta.get("title")) or clean(f"రామాయణం ఎపిసోడ్ {episode}: {title}")
    if len(final_title) > 100:
        final_title = final_title[:97].rstrip() + "..."
    description = clean(meta.get("description")) or clean(
        f"{title}\n\nవాల్మీకి రామాయణం ఆధారంగా తెలుగులో. Valmiki Ramayanam retold in Telugu.\n\n"
        "#Ramayanam #Telugu #TeluguDevotee"
    )
    description = description[:4400].rstrip() + DISCLOSURE
    tags = clean_tags(meta.get("tags")) or clean_tags(
        ["Ramayanam", "Telugu Ramayanam", "Valmiki Ramayanam", "Rama", "Telugu devotional", "TELUGU DEVOTEE"]
    )

    result = {
        "episode": episode, "episode_title": title, "title": final_title,
        "description": description, "tags": tags, "category_id": CATEGORY,
        "default_language": "te", "source": source,
        "note": "Review this file before uploading. It is generated text.",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT} (source: {source})\nTitle: {final_title}\nTags: {len(tags)}")


if __name__ == "__main__":
    main()
