import html
import os
import re
from urllib.parse import unquote, urlparse

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from analysis import peer_match, rank_video_sets, summarize_comments, words


API_ROOT = "https://www.googleapis.com/youtube/v3"
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
app = FastAPI(title="YouTube Comment Insights")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class YouTubeAPIError(Exception):
    def __init__(self, status, reason, message):
        self.status = status
        self.reason = reason
        self.message = message
        super().__init__(message)


class AnalyzeRequest(BaseModel):
    channelId: str
    peerIds: list[str] = Field(default_factory=list, max_length=5)


def yt_get(resource, params):
    api_key = os.getenv("YOUTUBE_API_KEY")
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Set YOUTUBE_API_KEY before starting the app.",
        )
    try:
        response = httpx.get(
            f"{API_ROOT}/{resource}",
            params={**params, "key": api_key},
            timeout=30,
        )
    except httpx.TimeoutException as exc:
        raise YouTubeAPIError(504, "timeout", "YouTube API request timed out.") from exc
    except httpx.RequestError as exc:
        raise YouTubeAPIError(502, "networkError", "Could not reach the YouTube API.") from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise YouTubeAPIError(502, "invalidResponse", "YouTube API returned invalid data.") from exc
    if response.is_error:
        error = payload.get("error", {})
        errors = error.get("errors", [])
        reason = errors[0].get("reason", "apiError") if errors else "apiError"
        message = error.get("message", "YouTube API request failed.")
        raise YouTubeAPIError(response.status_code, reason, message)
    return payload


def _api_error(error):
    status = error.status if 400 <= error.status < 600 else 502
    raise HTTPException(status_code=status, detail=error.message) from error


def _channel_from_item(item):
    snippet = item.get("snippet", {})
    statistics = item.get("statistics", {})
    content = item.get("contentDetails", {}).get("relatedPlaylists", {})
    topics = item.get("topicDetails", {}).get("topicCategories", [])
    return {
        "channelId": item.get("id", ""),
        "title": snippet.get("title", "Unknown channel"),
        "description": snippet.get("description", ""),
        "subscriberCount": int(statistics["subscriberCount"])
        if statistics.get("subscriberCount", "").isdigit() else None,
        "viewCount": int(statistics.get("viewCount", 0) or 0),
        "videoCount": int(statistics.get("videoCount", 0) or 0),
        "country": snippet.get("country"),
        "language": snippet.get("defaultLanguage") or snippet.get("defaultAudioLanguage"),
        "topicCategories": [unquote(value.rstrip("/").split("/")[-1]).replace("_", " ")
                            for value in topics],
        "uploadsPlaylistId": content.get("uploads"),
        "thumbnail": snippet.get("thumbnails", {}).get("medium", {}).get("url"),
    }


def _extract_lookup(raw):
    raw = raw.strip()
    if not raw:
        raise HTTPException(status_code=400, detail="Enter a channel name or URL.")
    if raw.startswith("UC") and len(raw) >= 20:
        return "id", raw
    value = raw
    if "://" in raw:
        parsed = urlparse(raw)
        if parsed.netloc.lower() not in ("youtube.com", "www.youtube.com", "m.youtube.com"):
            raise HTTPException(status_code=400, detail="Enter a YouTube channel URL.")
        segments = [unquote(part) for part in parsed.path.split("/") if part]
        if segments and segments[0] == "channel" and len(segments) > 1:
            return "id", segments[1]
        if segments and segments[0].startswith("@"):
            return "handle", segments[0][1:]
        if segments and segments[0] in ("c", "user") and len(segments) > 1:
            value = segments[1]
        else:
            value = parsed.path.strip("/")
    if value.startswith("@"):
        return "handle", value[1:]
    return "search", value


def get_channel(identifier, kind="id"):
    if kind == "id":
        payload = yt_get("channels", {
            "part": "snippet,statistics,contentDetails,topicDetails",
            "id": identifier,
        })
    elif kind == "handle":
        payload = yt_get("channels", {
            "part": "snippet,statistics,contentDetails,topicDetails",
            "forHandle": identifier,
        })
    else:
        search = yt_get("search", {
            "part": "snippet", "type": "channel", "maxResults": 1, "q": identifier,
        })
        items = search.get("items", [])
        if not items:
            return None
        return get_channel(items[0]["id"]["channelId"])
    items = payload.get("items", [])
    return _channel_from_item(items[0]) if items else None


def _channel_query(channel):
    combined = channel["title"] + " " + channel.get("description", "")
    terms = sorted(words(combined), key=lambda word: (-len(word), word))
    return " ".join(terms[:5]) or channel["title"]


def suggest_peers(channel):
    search = yt_get("search", {
        "part": "snippet", "type": "channel", "maxResults": 25,
        "q": _channel_query(channel),
    })
    ids = list(dict.fromkeys(
        item.get("id", {}).get("channelId")
        for item in search.get("items", [])
        if item.get("id", {}).get("channelId") != channel["channelId"]
    ))
    if not ids:
        return []
    payload = yt_get("channels", {
        "part": "snippet,statistics,contentDetails,topicDetails",
        "id": ",".join(ids[:50]),
    })
    candidates = []
    for item in payload.get("items", []):
        candidate = _channel_from_item(item)
        match = peer_match(channel, candidate)
        candidate.update(match)
        candidates.append(candidate)
    candidates.sort(key=lambda item: (item["score"], item["topicOverlap"]), reverse=True)
    return candidates[:5]


def _all_channel_videos(channel):
    playlist_id = channel.get("uploadsPlaylistId")
    if not playlist_id:
        return []
    video_ids = []
    page_token = None
    while True:
        params = {"part": "contentDetails", "playlistId": playlist_id, "maxResults": 50}
        if page_token:
            params["pageToken"] = page_token
        page = yt_get("playlistItems", params)
        video_ids.extend(
            item.get("contentDetails", {}).get("videoId")
            for item in page.get("items", [])
            if item.get("contentDetails", {}).get("videoId")
        )
        page_token = page.get("nextPageToken")
        if not page_token:
            break

    videos = []
    for start in range(0, len(video_ids), 50):
        batch = yt_get("videos", {
            "part": "snippet,statistics,contentDetails",
            "id": ",".join(video_ids[start:start + 50]),
        })
        for item in batch.get("items", []):
            snippet = item.get("snippet", {})
            stats = item.get("statistics", {})
            videos.append({
                "videoId": item.get("id"),
                "title": snippet.get("title", ""),
                "description": snippet.get("description", ""),
                "publishedAt": snippet.get("publishedAt", ""),
                "viewCount": int(stats.get("viewCount", 0) or 0),
                "likeCount": int(stats.get("likeCount", 0) or 0),
                "commentCount": int(stats.get("commentCount", 0) or 0),
                "thumbnail": snippet.get("thumbnails", {}).get("medium", {}).get("url"),
                "url": f"https://www.youtube.com/watch?v={item.get('id')}",
            })
    return videos


def _comments_for_video(video_id):
    try:
        payload = yt_get("commentThreads", {
            "part": "snippet", "videoId": video_id, "maxResults": 100,
            "order": "relevance", "textFormat": "plainText",
        })
    except YouTubeAPIError as error:
        if error.reason in ("commentsDisabled", "videoNotFound", "forbidden"):
            return [], "Comments unavailable: " + error.message
        return [], "Comment fetch failed: " + error.message
    comments = []
    for item in payload.get("items", []):
        snippet = item.get("snippet", {}).get("topLevelComment", {}).get("snippet", {})
        text = snippet.get("textOriginal") or snippet.get("textDisplay") or ""
        comments.append({"text": html.unescape(re.sub(r"<[^>]*>", "", text))})
    return comments, None


def _analyze_channel(channel):
    videos = _all_channel_videos(channel)
    selected_videos = rank_video_sets(videos, channel.get("subscriberCount"))
    all_comments = []
    video_results = []
    for video in selected_videos:
        comments, error = _comments_for_video(video["videoId"])
        all_comments.extend(comments)
        video_results.append({
            **video,
            "commentsFetched": len(comments),
            "commentStatus": error,
            "commentInsights": summarize_comments(comments),
        })
    return {
        "channel": {key: value for key, value in channel.items()
                    if key not in ("description", "uploadsPlaylistId")},
        "videoCountScanned": len(videos),
        "videos": video_results,
        "commentInsights": summarize_comments(all_comments),
    }


@app.get("/")
def home():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/api/channel")
def channel_lookup(channel: str = Query(min_length=1, max_length=300)):
    try:
        kind, identifier = _extract_lookup(channel)
        result = get_channel(identifier, kind)
    except YouTubeAPIError as error:
        _api_error(error)
    if not result:
        raise HTTPException(status_code=404, detail="No matching YouTube channel was found.")
    return result


@app.get("/api/peers")
def peer_suggestions(channelId: str = Query(min_length=5, max_length=40)):
    try:
        channel = get_channel(channelId)
        if not channel:
            raise HTTPException(status_code=404, detail="Channel not found.")
        return {"peers": suggest_peers(channel)}
    except YouTubeAPIError as error:
        _api_error(error)


@app.post("/api/analyze")
def analyze(request: AnalyzeRequest):
    try:
        primary = get_channel(request.channelId)
        if not primary:
            raise HTTPException(status_code=404, detail="Channel not found.")
        peer_channels = []
        seen_ids = {primary["channelId"]}
        for value in request.peerIds:
            kind, identifier = _extract_lookup(value)
            peer = get_channel(identifier, kind)
            if peer and peer["channelId"] not in seen_ids:
                seen_ids.add(peer["channelId"])
                peer_channels.append(peer)
        results = [_analyze_channel(primary)]
        results.extend(_analyze_channel(peer) for peer in peer_channels)
        return {"channels": results}
    except YouTubeAPIError as error:
        _api_error(error)
