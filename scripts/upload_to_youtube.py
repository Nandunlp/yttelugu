#!/usr/bin/env python3
"""Upload the finished episode to YouTube (YouTube Data API v3, standard library only).

SAFETY
  * Uploads as PRIVATE by default. Public needs BOTH --privacy public AND --confirm-public.
  * Refuses to upload if output/build_report.json shows placeholder or silent scenes.
  * Marks the video as containing altered/synthetic media (AI visuals + AI voice).
  * --dry-run prints what would be sent and uploads nothing.

Secrets (environment): YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN
See docs/YOUTUBE_UPLOAD_SETUP.md for how to get them (one time, ~10 minutes).
"""
import argparse
import http.client
import json
import mimetypes
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKEN_URL = os.environ.get("YT_TOKEN_URL", "https://oauth2.googleapis.com/token")
API_BASE = os.environ.get("YT_API_BASE", "https://www.googleapis.com")
CHUNK = 8 * 1024 * 1024  # must be a multiple of 256 KiB


def resolve(p):
    p = Path(p)
    return p if p.is_absolute() else ROOT / p


def access_token():
    data = urllib.parse.urlencode({
        "client_id": os.environ["YT_CLIENT_ID"],
        "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"],
        "grant_type": "refresh_token",
    }).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(TOKEN_URL, data=data), timeout=60) as r:
            return json.loads(r.read().decode())["access_token"]
    except urllib.error.HTTPError as e:
        raise SystemExit(f"ERROR: could not refresh the YouTube token: {e.read().decode()[:500]}\n"
                         "The refresh token may be revoked/expired. Re-create it (see docs/YOUTUBE_UPLOAD_SETUP.md).")


def conn_for(url):
    u = urllib.parse.urlparse(url)
    cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
    return cls(u.netloc, timeout=300), (u.path + ("?" + u.query if u.query else ""))


def request(method, url, headers, body=None):
    c, path = conn_for(url)
    try:
        c.request(method, path, body=body, headers=headers)
        r = c.getresponse()
        return r.status, dict((k.lower(), v) for k, v in r.getheaders()), r.read()
    finally:
        c.close()


def start_session(token, meta, size, privacy, publish_at, synthetic):
    status = {
        "privacyStatus": privacy,
        "selfDeclaredMadeForKids": False,
        "containsSyntheticMedia": synthetic,
    }
    if publish_at:
        status["privacyStatus"] = "private"
        status["publishAt"] = publish_at
    body = json.dumps({
        "snippet": {
            "title": meta["title"], "description": meta["description"], "tags": meta.get("tags", []),
            "categoryId": str(meta.get("category_id", "22")),
            "defaultLanguage": meta.get("default_language", "te"),
            "defaultAudioLanguage": "te",
        },
        "status": status,
    }, ensure_ascii=False).encode("utf-8")
    code, hdr, resp = request(
        "POST", f"{API_BASE}/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8",
         "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/mp4"}, body)
    if code != 200 or "location" not in hdr:
        raise SystemExit(f"ERROR: YouTube refused to start the upload ({code}): {resp.decode()[:800]}")
    return hdr["location"]


def upload_file(session_url, path, size):
    sent, retries = 0, 0
    with path.open("rb") as f:
        while True:
            f.seek(sent)
            chunk = f.read(CHUNK)
            end = sent + len(chunk) - 1
            try:
                code, hdr, resp = request("PUT", session_url, {
                    "Content-Length": str(len(chunk)), "Content-Type": "video/mp4",
                    "Content-Range": f"bytes {sent}-{end}/{size}"}, chunk)
            except (OSError, http.client.HTTPException) as exc:
                code, hdr, resp = 599, {}, str(exc).encode()
            if code in (200, 201):
                return json.loads(resp.decode())
            if code == 308:
                rng = hdr.get("range", "")
                sent = int(rng.split("-")[1]) + 1 if "-" in rng else 0
                retries = 0
                print(f"  uploaded {sent / 1e6:.0f} / {size / 1e6:.0f} MB", flush=True)
                continue
            if code in (500, 502, 503, 504, 599) and retries < 6:
                retries += 1
                time.sleep(2 ** retries)
                try:  # ask the server how much it already has
                    c2, h2, _ = request("PUT", session_url, {"Content-Length": "0",
                                                             "Content-Range": f"bytes */{size}"})
                    if c2 == 308:
                        rng = h2.get("range", "")
                        sent = int(rng.split("-")[1]) + 1 if "-" in rng else 0
                except (OSError, http.client.HTTPException):
                    pass
                continue
            raise SystemExit(f"ERROR: upload failed ({code}): {resp.decode(errors='replace')[:800]}")


def upload_captions(token, video_id, srt, language="te", name="తెలుగు"):
    boundary = "tdboundary7f3a"
    meta = json.dumps({"snippet": {"videoId": video_id, "language": language,
                                   "name": name, "isDraft": False}}, ensure_ascii=False)
    body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{meta}\r\n"
            f"--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n").encode("utf-8") \
        + srt.read_bytes() + f"\r\n--{boundary}--".encode()
    code, _, resp = request(
        "POST", f"{API_BASE}/upload/youtube/v3/captions?uploadType=multipart&part=snippet",
        {"Authorization": f"Bearer {token}",
         "Content-Type": f"multipart/related; boundary={boundary}"}, body)
    return code in (200, 201), resp.decode(errors="replace")[:400]


def set_thumbnail(token, video_id, image):
    ctype = mimetypes.guess_type(str(image))[0] or "image/png"
    code, _, resp = request(
        "POST", f"{API_BASE}/upload/youtube/v3/thumbnails/set?videoId={video_id}&uploadType=media",
        {"Authorization": f"Bearer {token}", "Content-Type": ctype}, image.read_bytes())
    return code in (200, 201), resp.decode(errors="replace")[:400]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--video", default="output/episode_final.mp4")
    ap.add_argument("--metadata", default="output/youtube_metadata.json")
    ap.add_argument("--captions", default="output/episode.srt")
    ap.add_argument("--thumbnail", default="")
    ap.add_argument("--report", default="output/build_report.json")
    ap.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private")
    ap.add_argument("--confirm-public", action="store_true", help="required together with --privacy public")
    ap.add_argument("--publish-at", default="", help="RFC3339 time (e.g. 2026-12-05T02:30:00Z); uploads private then goes public")
    ap.add_argument("--no-synthetic-flag", action="store_true", help="do NOT mark as AI-generated (not recommended)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    video, metap, srt = resolve(args.video), resolve(args.metadata), resolve(args.captions)
    if not video.is_file():
        raise SystemExit(f"ERROR: video not found: {video}")
    if not metap.is_file():
        raise SystemExit(f"ERROR: metadata not found: {metap} (run scripts/prepare_youtube_metadata.py)")
    if (args.privacy == "public" or args.publish_at) and not args.confirm_public:
        raise SystemExit("ERROR: going public (now or scheduled) needs --confirm-public. Upload as private first and review.")
    rep = resolve(args.report)
    if rep.is_file():
        r = json.loads(rep.read_text(encoding="utf-8"))
        if r.get("placeholder_scenes") or r.get("silent_scenes"):
            raise SystemExit(f"ERROR: build report shows placeholder scenes {r.get('placeholder_scenes')} or silent scenes "
                             f"{r.get('silent_scenes')}. Fix and rebuild before uploading.")
    meta = json.loads(metap.read_text(encoding="utf-8"))
    for k in ("title", "description"):
        if not meta.get(k):
            raise SystemExit(f"ERROR: metadata is missing '{k}'.")
    size = video.stat().st_size
    synthetic = not args.no_synthetic_flag

    print(f"Video   : {video} ({size / 1e6:.1f} MB)\nTitle   : {meta['title']}\n"
          f"Privacy : {args.privacy}{' (scheduled ' + args.publish_at + ')' if args.publish_at else ''}\n"
          f"Tags    : {', '.join(meta.get('tags', []))}\nAI flag : {synthetic}\n"
          f"Captions: {srt if srt.is_file() else 'none'}")
    if args.dry_run:
        print("\nDRY RUN: nothing uploaded.")
        return
    missing = [k for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN") if not os.environ.get(k)]
    if missing:
        raise SystemExit(f"ERROR: missing secrets: {', '.join(missing)}")

    token = access_token()
    session = start_session(token, meta, size, args.privacy, args.publish_at, synthetic)
    print("Uploading...", flush=True)
    result = upload_file(session, video, size)
    vid = result["id"]
    url = f"https://www.youtube.com/watch?v={vid}"
    print(f"Uploaded: {url}")
    notes = []
    if srt.is_file():
        ok, msg = upload_captions(token, vid, srt)
        notes.append(f"captions: {'ok' if ok else 'FAILED ' + msg}")
    if args.thumbnail and resolve(args.thumbnail).is_file():
        ok, msg = set_thumbnail(token, vid, resolve(args.thumbnail))
        notes.append(f"thumbnail: {'ok' if ok else 'FAILED ' + msg}")
    print("; ".join(notes) or "no captions/thumbnail uploaded")
    out = resolve("output/upload_result.json")
    out.write_text(json.dumps({"video_id": vid, "url": url, "privacy": args.privacy,
                               "publish_at": args.publish_at, "notes": notes}, indent=2) + "\n")
    if args.privacy == "private" and not args.publish_at:
        print("The video is PRIVATE. Watch it in YouTube Studio, then set it to Public yourself.")


if __name__ == "__main__":
    main()
