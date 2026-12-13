#!/usr/bin/env python3
"""ONE-TIME helper: get a YouTube refresh token on YOUR computer (not in GitHub).

  python3 scripts/get_youtube_refresh_token.py CLIENT_ID CLIENT_SECRET

It prints a Google sign-in link. Open it in a browser, sign in with the Google account that
owns the YouTube channel, click Allow. The script catches the answer on localhost and prints
the refresh token. Save the three values as GitHub secrets:
  YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN
Never share or commit them. See docs/YOUTUBE_UPLOAD_SETUP.md.
"""
import http.server
import json
import sys
import urllib.parse
import urllib.request

SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.force-ssl"
PORT = 8765


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    client_id, client_secret = sys.argv[1], sys.argv[2]
    redirect = f"http://127.0.0.1:{PORT}"
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code",
        "scope": SCOPES, "access_type": "offline", "prompt": "consent"})
    print("\nOpen this link in your browser and allow access:\n\n" + url + "\n")
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            result["code"] = (q.get("code") or [""])[0]
            result["error"] = (q.get("error") or [""])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("You can close this tab and go back to the terminal.".encode())

        def log_message(self, *a):
            pass

    http.server.HTTPServer(("127.0.0.1", PORT), Handler).handle_request()
    if not result.get("code"):
        raise SystemExit(f"No code received: {result.get('error') or 'unknown error'}")
    data = urllib.parse.urlencode({
        "code": result["code"], "client_id": client_id, "client_secret": client_secret,
        "redirect_uri": redirect, "grant_type": "authorization_code"}).encode()
    with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=data)) as r:
        tok = json.loads(r.read().decode())
    if "refresh_token" not in tok:
        raise SystemExit("Google did not return a refresh token. Remove the app at "
                         "https://myaccount.google.com/permissions and run this again.")
    print("\nYT_REFRESH_TOKEN =", tok["refresh_token"])
    print("\nAdd it (with YT_CLIENT_ID and YT_CLIENT_SECRET) in GitHub: Settings > Secrets and variables > Actions.")


if __name__ == "__main__":
    main()
