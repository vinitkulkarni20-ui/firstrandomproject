# YouTube Comment Insights

A local MVP for comparing public comment signals on a YouTube channel and a creator-approved set of similar channels.

## What it does

- Accepts a channel name, `@handle`, or YouTube channel URL.
- Suggests up to five peers and explains the match using topic overlap, subscriber scale, stated language, and stated country. Public data does not reliably reveal a channel's audience geography; country is only a weak proxy.
- Lets you select suggested peers or add channels yourself.
- Scans each selected channel's public uploads and selects five newest videos plus five best-performing videos. “Best” is a per-channel ranking that combines views relative to subscribers (55%) and view velocity (45%). Videos appearing in both groups are shown once.
- Fetches up to 100 top-level comments per selected video and summarizes common terms, recurring phrases, questions, requests, praise, concerns, and example comments using transparent lexical rules. Repeated request, question, and concern phrases are shown with comment counts and examples.

This is a directional aid, not a representative survey or an AI-generated understanding of every comment. Signal categories use English-language phrase patterns, can overlap, and should not be read as sentiment or intent detection for other languages. Theme extraction uses recurring words and phrases, so it can miss paraphrases and context; inspect examples before acting on a theme. Replies are not included. Videos with disabled or unavailable comments are marked. The app scans the channel's full uploads playlist to find best-performing videos, so large channels can take longer and use more API quota.

## Requirements

- Python 3.10+
- A Google Cloud project with **YouTube Data API v3** enabled and an API key

Keep the API key private. Do not commit it, put it in browser code, or share it in screenshots.

## Run locally (Windows PowerShell)

From this folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:YOUTUBE_API_KEY = "YOUR_API_KEY"
uvicorn app:app --reload
```

Open <http://127.0.0.1:8000>. The API key is read from the server environment and is not saved by the app.

## Tests

```powershell
python -m unittest
```

## Using it on another device

GitHub stores the source code, not the running app or your API key. To access the project elsewhere, create a private GitHub repository and push this folder using Git after installing Git and signing in. On the other device, clone that repository. Set `YOUTUBE_API_KEY` separately on each device. To use the app remotely without running it on your own computer, deploy the server to a hosting provider and configure the API key as a server-side secret.

## API usage notes

YouTube API quota applies. Scanning many years of uploads and sampling comments for every selected video can take time. Peer suggestions are generated from YouTube's public channel search results, so review them before analysis.
