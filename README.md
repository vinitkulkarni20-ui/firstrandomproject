# YouTube Audience Insights

A Streamlit dashboard for comparing public comment signals on a YouTube channel and up to five automatically suggested peer channels.

## What it does

- Accepts a channel name, `@handle`, channel URL, or YouTube search-results URL.
- Automatically ranks up to five peer candidates by channel/topic similarity, subscriber scale, stated language, and stated country. If the first search returns fewer than five strong candidates, it broadens discovery and can include lower-scoring peers rather than dropping them at a fixed cutoff. Similarity is a heuristic index, not a probability. Country is only a weak proxy for region; public channel data does not reliably reveal audience geography.
- Shows peer links, subscriber counts, match signals, and video-upload/duration statistics for the last 30 days.
- Reports channels with unavailable uploads playlists and continues analyzing the remaining channels.
- Scans each selected channel's upload history and chooses its five newest videos plus five best-performing videos. Best-performing is a per-channel ranking that combines views relative to subscribers (55%) and view velocity (45%). Videos appearing in both groups are shown once.
- Fetches up to 100 top-level comments per selected video, ordered by relevance. Replies and additional comment pages are not included in this first version.
- Presents separate plain-language takeaways for your channel and the combined peer audience, followed by evidence, per-video details, and selection methodology.
- Summarizes recurring themes, English-language praise/concern/question/request signals, and explicit video timestamps mentioned in comments. Question and request signals include recurring topics and sample comment wording.
- Downloads the results summary as JSON without including the methodology/details section.

Recent video counts and durations are computed from video metadata already fetched for channel analysis; they do not add API requests. Videos of three minutes or less are labeled short-form, but the public API does not expose aspect ratio to verify that each one is a YouTube Short. The analysis is rule-based, not an LLM-generated summary, representative survey, or definitive sentiment model. Signal percentages are the share of sampled comments matching each rule (categories can overlap), not the share of viewers. English phrase rules may miss or misclassify other languages. Timestamp links are shown only when a comment contains an explicit timecode. Review example comments before acting on a suggested theme or idea.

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

YouTube API quota applies. A request returns at most 100 top-level comments; this app currently makes one request per selected video. Peer discovery can make a second channel-search request when the first query returns fewer than five preferred candidates; lower-scoring candidates are still eligible. Larger channel histories require scanning more video metadata to find best-performing videos. Streamlit Cloud hosting may have limits or costs separate from YouTube API quota.
