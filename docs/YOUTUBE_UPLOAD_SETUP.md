# YouTube upload: one-time setup (~15 minutes)

The upload step is safe by design:
- Videos upload as **Private** unless you deliberately choose otherwise.
- The upload job **pauses for your approval** (GitHub Environment) after the video is built.
- Going **Public** needs two things: choose `public` AND type `PUBLISH`.
- Uploads are flagged as AI-generated/synthetic content, as YouTube requires for realistic AI media.
- A video with placeholder or silent scenes is refused.

## 1. Create Google API credentials
1. Go to https://console.cloud.google.com and create a project (e.g. "telugu-devotee").
2. **APIs & Services > Library** > search **YouTube Data API v3** > **Enable**.
3. **APIs & Services > OAuth consent screen**: choose *External*, fill the app name and your email.
   Add your own Google account under **Test users**.
4. **Important:** on the consent screen, press **Publish app** (status "In production"). If it stays
   in "Testing", Google expires the refresh token after **7 days** and uploads will stop working.
   For your own channel you do not need Google's verification; you will just see an "unverified app" warning
   once when you sign in (Advanced > Continue).
5. **Credentials > Create credentials > OAuth client ID > Desktop app**. Copy the **Client ID** and **Client secret**.

## 2. Get the refresh token (on your own computer)
```bash
python3 scripts/get_youtube_refresh_token.py YOUR_CLIENT_ID YOUR_CLIENT_SECRET
```
Open the link it prints, sign in with the Google account that owns the channel, allow access, and copy the
printed `YT_REFRESH_TOKEN`.

## 3. Add GitHub secrets
Repo **Settings > Secrets and variables > Actions > New repository secret**:
`YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN` (plus `GEMINI_API_KEY` and `HF_TOKEN` you already use).

## 4. Create the approval gate
Repo **Settings > Environments > New environment** named exactly `youtube-publish`.
Tick **Required reviewers** and add yourself. Save.
(Private repos need a paid GitHub plan for required reviewers; on a free private repo, make the repo public
or accept that the Private-upload default is your safety net. Never put secrets in a public repo's files.)

## 5. Know the limits
- **API audit:** videos uploaded through an API project that has not passed Google's compliance audit may be
  **locked to Private** by YouTube. If your uploads show "locked as private", apply for the audit at
  https://support.google.com/youtube/contact/yt_api_form . Until then, upload privately and flip to Public
  yourself in YouTube Studio (which is the plan anyway).
- **Quota:** default 10,000 units/day; one upload costs ~1,600 and captions ~400, so about 5 episodes/day max.
- The YouTube Data API is free; Gemini and GitHub Actions have their own free-tier limits.
