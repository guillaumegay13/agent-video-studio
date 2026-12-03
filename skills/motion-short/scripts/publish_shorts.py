"""Upload the Shorts of a schedule.json as scheduled (private + publishAt) YouTube videos.

    cd "~/Documents/Projects/Génération IA"
    uv run --python 3.11 --with google-api-python-client --with google-auth-oauthlib \
      python ~/Documents/Projects/video_studio/skills/motion-short/scripts/publish_shorts.py \
      ~/Documents/Projects/youtube-to-viral-clips/outputs/shorts_motion/s3_ep8 [--dry-run]

schedule.json: [{slug, publish_at (ISO with offset), title, description, tags "#a,#b"}].
Uses the channel token of studio/scripts/publish_youtube.py. Skips slugs already in published.json.
"""
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path.home() / "Documents/Projects/Génération IA/studio/scripts"))
from googleapiclient.errors import HttpError  # noqa: E402
from googleapiclient.http import MediaFileUpload  # noqa: E402
from publish_youtube import service  # noqa: E402

out = Path(sys.argv[1]).expanduser()
dry = "--dry-run" in sys.argv
schedule = json.loads((out / "schedule.json").read_text())
log_path = out / "published.json"
log = json.loads(log_path.read_text()) if log_path.exists() else []
done = {e["slug"] for e in log}
yt = None if dry else service()
for item in schedule:
    slug = item["slug"]
    video, thumb = out / slug / f"{slug}.mp4", out / slug / f"{slug}.jpg"
    if slug in done:
        print("skip (already uploaded)", slug)
        continue
    when = datetime.fromisoformat(item["publish_at"]).astimezone(timezone.utc)
    if when <= datetime.now(timezone.utc):
        raise SystemExit(f"{slug}: publish_at is in the past")
    assert video.exists() and thumb.exists(), slug
    print(("DRY " if dry else "") + f"{item['publish_at']} {item['title']}")
    if dry:
        continue
    body = {"snippet": {"title": item["title"], "description": item["description"],
                        "tags": [t.strip("# ") for t in item["tags"].split(",")], "categoryId": "28",
                        "defaultLanguage": "fr", "defaultAudioLanguage": "fr"},
            "status": {"privacyStatus": "private", "publishAt": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "embeddable": True, "publicStatsViewable": True, "license": "youtube",
                       "selfDeclaredMadeForKids": False}}
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(str(video), chunksize=32 * 1024 * 1024, resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    vid = resp["id"]
    log.append({"slug": slug, "video_id": vid, "title": item["title"], "publish_at": item["publish_at"],
                "uploaded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
    log_path.write_text(json.dumps(log, indent=1, ensure_ascii=False) + "\n")
    for attempt in range(4):  # right after an upload the thumbnail call can answer 403
        try:
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb), mimetype="image/jpeg")).execute()
            break
        except HttpError:
            if attempt == 3:
                print("thumbnail failed", slug)
            time.sleep(15 * (attempt + 1))
    print("uploaded", slug, vid)
