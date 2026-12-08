# YouTube Audience Insights

A Streamlit dashboard for comparing public comment signals on a YouTube channel and up to five creator-approved peer channels.

## What it does

- Accepts a channel name, `@handle`, or YouTube channel URL.
- Suggests up to five peers using topic overlap, subscriber scale, stated language, and stated country. Country is only a weak proxy for region; public channel data does not reliably reveal audience geography.
- Lets you select suggested peers or add channels yourself.
- Scans each selected channel's upload history and chooses its five newest videos plus five best-performing videos. Best-performing is a per-channel ranking that combines views relative to subscribers (55%) and view velocity (45%). Videos appearing in both groups are shown once.
- Fetches up to 100 top-level comments per selected video, ordered by relevance. Replies and additional comment pages are not included in this first version.
- Summarizes recurring themes, English-language praise/concern/question/request signals, and explicit video timestamps mentioned in comments. Repeated questions and requests are surfaced as possible follow-up video ideas, with counts and example comments.

The analysis is heuristic, not a representative survey or definitive sentiment model. Categories can overlap; English phrase rules may miss or misclassify other languages. Timestamp links are shown only when a comment contains an explicit timecode. Review example comments before acting on a suggested theme or idea.

## Run locally (optional)

Local development requires Python 3.10+:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:YOUTUBE_API_KEY = "YOUR_API_KEY"
streamlit run streamlit_app.py
```

Alternatively, create `.streamlit\secrets.toml` using `.streamlit\secrets.toml.example`. Do not commit the real secrets file.

## Deploy without installing Python locally

Streamlit Community Cloud runs the app remotely:

1. Sign in to [Streamlit Community Cloud](https://share.streamlit.io/) with the GitHub account that can access this repository.
2. Deploy `streamlit_app.py` from `vinitkulkarni20-ui/firstrandomproject`.
3. In the deployment's **Advanced settings → Secrets**, add:

   ```toml
   YOUTUBE_API_KEY = "your-key"
   ```

4. After deployment, set the app's sharing to **Only specific people can view this app** and keep the viewer list private.

The repository is currently public, so its source code remains visible even if the Streamlit app is private. The API key must only be entered in Streamlit's secrets settings, never committed to GitHub or embedded in the UI. Restrict the key to YouTube Data API v3.

## Tests

```powershell
python -m unittest
```

## API usage

YouTube API quota applies. A request returns at most 100 top-level comments; this app currently makes one request per selected video. Larger channel histories require scanning more video metadata to find best-performing videos. Streamlit Cloud hosting may have limits or costs separate from YouTube API quota.
