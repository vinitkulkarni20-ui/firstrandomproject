import html
import re
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from analysis import (
    duration_seconds,
    peer_match,
    peer_scale_eligible,
    rank_video_sets,
    words,
)


API_ROOT = "https://www.googleapis.com/youtube/v3"
MAX_COMMENTS_PER_VIDEO = 100


class YouTubeApiError(RuntimeError):
    def __init__(self, status, reason, message):
        self.status = status
        self.reason = reason
        self.message = message
        super().__init__(message)


def _get(api_key, resource, params):
    try:
        response = httpx.get(
            f"{API_ROOT}/{resource}",
            params={**params, "key": api_key},
            timeout=30,
        )
    except httpx.TimeoutException as exc:
        raise YouTubeApiError(504, "timeout", "YouTube API request timed out.") from exc
    except httpx.RequestError as exc:
        raise YouTubeApiError(502, "networkError", "Could not reach the YouTube API.") from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise YouTubeApiError(
            502, "invalidResponse", "YouTube API returned invalid data."
        ) from exc

    if response.is_error:
        error = payload.get("error", {})
        errors = error.get("errors", [])
        reason = errors[0].get("reason", "apiError") if errors else "apiError"
        message = error.get("message", "YouTube API request failed.")
        raise YouTubeApiError(response.status_code, reason, message)
    return payload


def _channel_from_item(item):
    snippet = item.get("snippet", {})
    statistics = item.get("statistics", {})
    related = item.get("contentDetails", {}).get("relatedPlaylists", {})
    topics = item.get("topicDetails", {}).get("topicCategories", [])
    subscriber_count = statistics.get("subscriberCount")
    return {
        "channelId": item.get("id", ""),
        "url": f"https://www.youtube.com/channel/{item.get('id', '')}",
        "title": snippet.get("title", "Unknown channel"),
        "description": snippet.get("description", ""),
        "subscriberCount": int(subscriber_count) if subscriber_count else None,
        "viewCount": int(statistics.get("viewCount", 0) or 0),
        "videoCount": int(statistics.get("videoCount", 0) or 0),
        "country": snippet.get("country"),
        "language": snippet.get("defaultLanguage") or snippet.get("defaultAudioLanguage"),
        "topicCategories": [
            unquote(value.rstrip("/").split("/")[-1]).replace("_", " ")
            for value in topics
        ],
        "uploadsPlaylistId": related.get("uploads"),
        "thumbnail": snippet.get("thumbnails", {}).get("medium", {}).get("url"),
    }


def parse_channel_lookup(raw):
    raw = raw.strip()
    if not raw:
        raise ValueError("Enter a channel name, @handle, or YouTube channel URL.")
    if raw.startswith("UC") and len(raw) >= 20:
        return "id", raw

    if re.match(r"^(www\.|m\.)?youtube\.com/", raw, re.I):
        raw = "https://" + raw

    value = raw
    if "://" in raw:
        parsed = urlparse(raw)
        if parsed.netloc.lower() not in (
            "youtube.com", "www.youtube.com", "m.youtube.com",
        ):
            raise ValueError("Enter a YouTube channel URL.")
        segments = [unquote(part) for part in parsed.path.split("/") if part]
        if segments and segments[0] == "results":
            query = parse_qs(parsed.query).get("search_query", [""])[0].strip()
            if not query:
                raise ValueError("The YouTube search URL does not include a search term.")
            return "search", query
        if segments and segments[0] == "channel" and len(segments) > 1:
            return "id", segments[1]
        if segments and segments[0].startswith("@"):
            return "handle", segments[0][1:]
        if segments and segments[0] in ("c", "user") and len(segments) > 1:
            value = segments[1]
        else:
            raise ValueError(
                "Use a channel URL, @handle, or channel name—not a video URL."
            )

    if value.startswith("@"):
        return "handle", value[1:]
    return "search", value


def get_channel(api_key, identifier, kind="id"):
    if kind == "search":
        search = _get(api_key, "search", {
            "part": "snippet",
            "type": "channel",
            "maxResults": 25,
            "q": identifier,
        })
        items = search.get("items", [])
        if not items:
            return None
        query = re.sub(r"[^a-z0-9]+", "", identifier.casefold())

        def match_score(item):
            snippet = item.get("snippet", {})
            title = snippet.get("title", "")
            normalized_title = re.sub(r"[^a-z0-9]+", "", title.casefold())
            if query and query == normalized_title:
                return 100
            if query and (query in normalized_title or normalized_title in query):
                return 80
            query_words = words(identifier)
            title_words = words(title)
            description_words = words(snippet.get("description", ""))
            if not query_words:
                return 0
            return round(
                60 * len(query_words & title_words) / len(query_words)
                + 10 * len(query_words & description_words) / len(query_words),
                3,
            )

        best = max(items, key=match_score)
        identifier = best["id"]["channelId"]
        kind = "id"

    params = {
        "part": "snippet,statistics,contentDetails,topicDetails",
        "forHandle" if kind == "handle" else "id": identifier,
    }
    payload = _get(api_key, "channels", params)
    items = payload.get("items", [])
    return _channel_from_item(items[0]) if items else None


def _channel_query(channel):
    title = channel.get("title", "")
    topics = channel.get("topicCategories", [])[:2]
    description_terms = sorted(
        words(channel.get("description", "")) - words(title),
        key=lambda word: (-len(word), word),
    )[:4]
    return " ".join([title, *topics, *description_terms]).strip() or title


def suggest_peers(api_key, channel, limit=5):
    queries = list(dict.fromkeys(
        query for query in (_channel_query(channel), channel.get("title", ""))
        if query
    ))
    ids = []
    seen = {channel["channelId"]}
    candidates = []

    def fetch_candidates(channel_ids):
        if not channel_ids:
            return []
        payload = _get(api_key, "channels", {
            "part": "snippet,statistics,contentDetails,topicDetails",
            "id": ",".join(channel_ids[:50]),
        })
        found = []
        for item in payload.get("items", []):
            candidate = _channel_from_item(item)
            if not peer_scale_eligible(channel, candidate):
                continue
            candidate.update(peer_match(channel, candidate))
            found.append(candidate)
        return found

    for query in queries:
        search = _get(api_key, "search", {
            "part": "snippet",
            "type": "channel",
            "maxResults": 50,
            "q": query,
        })
        new_ids = []
        for item in search.get("items", []):
            channel_id = item.get("id", {}).get("channelId")
            if channel_id and channel_id not in seen:
                seen.add(channel_id)
                ids.append(channel_id)
                new_ids.append(channel_id)
        candidates.extend(fetch_candidates(new_ids))
        viable = [candidate for candidate in candidates if candidate["score"] >= 40]
        if len(viable) >= limit:
            break
    if not ids:
        return []
    candidates.sort(key=lambda item: (item["score"], item["topicOverlap"]), reverse=True)
    return [candidate for candidate in candidates if candidate["score"] >= 40][:limit]


def list_channel_videos(api_key, channel):
    playlist_id = channel.get("uploadsPlaylistId")
    if not playlist_id:
        return []

    video_ids = []
    page_token = None
    while True:
        params = {
            "part": "contentDetails",
            "playlistId": playlist_id,
            "maxResults": 50,
        }
        if page_token:
            params["pageToken"] = page_token
        page = _get(api_key, "playlistItems", params)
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
        batch = _get(api_key, "videos", {
            "part": "snippet,statistics,contentDetails",
            "id": ",".join(video_ids[start:start + 50]),
        })
        for item in batch.get("items", []):
            snippet = item.get("snippet", {})
            statistics = item.get("statistics", {})
            videos.append({
                "videoId": item.get("id"),
                "title": snippet.get("title", ""),
                "description": snippet.get("description", ""),
                "publishedAt": snippet.get("publishedAt", ""),
                "duration": item.get("contentDetails", {}).get("duration", ""),
                "durationSeconds": duration_seconds(
                    item.get("contentDetails", {}).get("duration", "")
                ),
                "viewCount": int(statistics.get("viewCount", 0) or 0),
                "likeCount": int(statistics.get("likeCount", 0) or 0),
                "commentCount": int(statistics.get("commentCount", 0) or 0),
                "thumbnail": snippet.get("thumbnails", {}).get("medium", {}).get("url"),
                "url": f"https://www.youtube.com/watch?v={item.get('id')}",
            })
    return videos


def selected_videos(api_key, channel):
    if not channel.get("uploadsPlaylistId"):
        return (
            [],
            [],
            "YouTube did not provide an uploads playlist for this channel. "
            "Its videos and comments were skipped.",
        )
    try:
        videos = list_channel_videos(api_key, channel)
    except YouTubeApiError as error:
        if error.reason != "playlistNotFound":
            raise
        message = (
            "The YouTube API could not find this channel's uploads playlist "
            "(playlistNotFound). Its videos and comments were skipped."
        )
        return [], [], message
    return videos, rank_video_sets(videos, channel.get("subscriberCount")), None


def top_level_comments(api_key, video_id):
    payload = _get(api_key, "commentThreads", {
        "part": "snippet",
        "videoId": video_id,
        "maxResults": MAX_COMMENTS_PER_VIDEO,
        "order": "relevance",
        "textFormat": "plainText",
    })
    comments = []
    for item in payload.get("items", []):
        snippet = item.get("snippet", {}).get("topLevelComment", {}).get("snippet", {})
        text = snippet.get("textOriginal") or snippet.get("textDisplay") or ""
        comments.append({
            "commentId": item.get("snippet", {}).get("topLevelComment", {}).get("id"),
            "text": html.unescape(text),
            "publishedAt": snippet.get("publishedAt"),
            "likeCount": int(snippet.get("likeCount", 0) or 0),
        })
    return comments
