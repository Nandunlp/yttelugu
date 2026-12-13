"""Shared, dependency-free parsing of output/episode_package.md.

Used by the audio, video, metadata and upload scripts so they all read the
episode the same way.
"""
import re

HEADER_RE = re.compile(
    r"^###\s*\**SCENE\s+(\d+)\s*(?:\||[—–-])\s*(.*?)\s*$", re.MULTILINE | re.IGNORECASE
)
FIELD_RE = re.compile(
    r"^\s*(IMAGE PROMPT|MOTION PROMPT|DIALOGUE|TELUGU CHARACTER DIALOGUE|LIP-SYNC)\s*:\s*(.*)$",
    re.MULTILINE | re.IGNORECASE,
)
TITLE_RE = re.compile(r"^#\s*TELUGU DEVOTEE\s*-\s*Episode\s+(\S+?):\s*(.+?)\s*$", re.MULTILINE)


def clean_dialogue(value):
    """Remove editorial markers and surrounding quotes; keep only spoken text."""
    line = " ".join((value or "").split())
    line = re.sub(r"^\[(?:PARAPHRASE|VERIFY[^\]]*)\]\s*", "", line, flags=re.IGNORECASE)
    line = re.sub(r"\s*\[(?:PARAPHRASE|VERIFY[^\]]*)\]", "", line, flags=re.IGNORECASE)
    # Legacy lines may start with a short speaker label ("RAMA: ...").
    if ":" in line:
        prefix, rest = line.split(":", 1)
        if prefix.isascii() and len(prefix) <= 30 and not any(c in prefix for c in "।!?."):
            line = rest.strip()
    if len(line) >= 2 and line[0] in "\"“" and line[-1] in "\"”":
        line = line[1:-1].strip()
    return line.strip()


def parse_scenes(markdown):
    """Return a list of dicts: number, speaker, place, dialogue, image_prompt, motion_prompt."""
    scenes, seen = [], set()
    matches = list(HEADER_RE.finditer(markdown))
    for i, m in enumerate(matches):
        number = int(m.group(1))
        if number in seen:
            continue
        seen.add(number)
        end = matches[i + 1].start() if i + 1 < len(matches) else len(markdown)
        seo = markdown.find("\n## ", m.end(), end)
        if seo >= 0:
            end = seo
        block = markdown[m.end():end]
        fields = {}
        fmatches = list(FIELD_RE.finditer(block))
        for j, f in enumerate(fmatches):
            key = f.group(1).upper()
            stop = fmatches[j + 1].start() if j + 1 < len(fmatches) else len(block)
            fields[key] = (f.group(2) + block[f.end():stop]).strip()
        parts = [p.strip() for p in m.group(2).split("|")]
        speaker = parts[0] if parts and parts[0] else "UNKNOWN"
        place = parts[1] if len(parts) > 1 else ""
        raw = fields.get("DIALOGUE") or fields.get("TELUGU CHARACTER DIALOGUE") or ""
        scenes.append({
            "number": number,
            "speaker": speaker.upper(),
            "place": place,
            "dialogue": clean_dialogue(raw),
            "image_prompt": fields.get("IMAGE PROMPT", ""),
            "motion_prompt": fields.get("MOTION PROMPT", ""),
        })
    scenes.sort(key=lambda s: s["number"])
    return scenes


def parse_title(markdown):
    """Return (episode_number, title) from the package header, or ("", "")."""
    m = TITLE_RE.search(markdown)
    return (m.group(1), m.group(2)) if m else ("", "")


def seo_section(markdown):
    m = re.search(r"^## SEO and packaging\s*\n(.*)\Z", markdown, re.MULTILINE | re.DOTALL)
    return m.group(1).strip() if m else ""
