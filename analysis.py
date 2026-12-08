import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone


STOP_WORDS = {
    "about", "after", "again", "also", "and", "are", "because", "been",
    "before", "being", "but", "can", "could", "did", "does", "doing",
    "dont", "for", "from", "get", "got", "had", "has", "have", "her",
    "here", "him", "his", "how", "into", "its", "just", "like", "make",
    "more", "most", "much", "need", "not", "our", "out", "please", "really",
    "see", "should", "some", "than", "that", "the", "their", "them", "then",
    "there", "these", "they", "this", "those", "too", "very", "was", "way",
    "were", "what", "when", "where", "which", "who", "why", "will", "with",
    "would", "you", "your",
}

SIGNAL_PATTERNS = {
    "requests": re.compile(
        r"\b(please|can you|could you|would you|next video|tutorial on|"
        r"please make|please do|wish you would)\b",
        re.I,
    ),
    "questions": re.compile(r"\?|\b(why|when|where|which|who|what|how)\b", re.I),
    "praise": re.compile(
        r"\b(love|loved|great|awesome|amazing|excellent|helpful|thank you|"
        r"thanks|fantastic|brilliant|best)\b",
        re.I,
    ),
    "concerns": re.compile(
        r"\b(confusing|confused|wrong|issue|problem|bad|hate|disappoint|"
        r"boring|unclear|doesn't work|didn't work)\b",
        re.I,
    ),
}


def words(text):
    return {
        word for word in re.findall(r"[a-z0-9']+", (text or "").lower())
        if len(word) > 2 and word not in STOP_WORDS
    }


def topic_similarity(left, right):
    left_words = words(left)
    right_words = words(right)
    union = left_words | right_words
    return len(left_words & right_words) / len(union) if union else 0.0


def _relative_subscriber_score(left, right):
    if not left or not right:
        return 0.5
    distance = abs(math.log10(max(left, 1) / max(right, 1)))
    return max(0.0, 1.0 - distance / 2.0)


def peer_match(primary, candidate):
    primary_text = " ".join(
        [primary.get("title", ""), primary.get("description", "")]
        + primary.get("topicCategories", [])
    )
    candidate_text = " ".join(
        [candidate.get("title", ""), candidate.get("description", "")]
        + candidate.get("topicCategories", [])
    )
    topic_score = topic_similarity(primary_text, candidate_text)

    left_language = (primary.get("language") or "").lower()
    right_language = (candidate.get("language") or "").lower()
    language_score = (
        0.5 if not left_language or not right_language
        else 1.0 if left_language == right_language
        else 0.15
    )

    left_region = (primary.get("country") or "").upper()
    right_region = (candidate.get("country") or "").upper()
    region_score = (
        0.5 if not left_region or not right_region
        else 1.0 if left_region == right_region
        else 0.15
    )
    subscriber_score = _relative_subscriber_score(
        primary.get("subscriberCount"), candidate.get("subscriberCount")
    )

    total = (
        0.62 * topic_score
        + 0.20 * subscriber_score
        + 0.12 * language_score
        + 0.06 * region_score
    )
    reasons = []
    if topic_score >= 0.08:
        reasons.append("overlapping channel topics")
    if subscriber_score >= 0.65:
        reasons.append("similar subscriber scale")
    if language_score == 1.0:
        reasons.append("same stated language")
    if region_score == 1.0:
        reasons.append("same stated country")
    return {"score": round(total * 100), "topicOverlap": round(topic_score, 3),
            "reasons": reasons}


def _timestamp(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return 0.0


def _scale(values):
    if not values:
        return []
    low, high = min(values), max(values)
    if high == low:
        return [0.5] * len(values)
    return [(value - low) / (high - low) for value in values]


def rank_video_sets(videos, subscriber_count, count=5):
    newest = sorted(
        videos, key=lambda video: _timestamp(video.get("publishedAt")), reverse=True
    )[:count]

    now = datetime.now(timezone.utc).timestamp()
    performance = []
    for video in videos:
        views = int(video.get("viewCount") or 0)
        age_days = max((now - _timestamp(video.get("publishedAt"))) / 86400, 1)
        reach = views / max(subscriber_count or 0, 1)
        velocity = views / age_days
        performance.append((video, math.log1p(reach), math.log1p(velocity)))

    reach_scores = _scale([row[1] for row in performance])
    velocity_scores = _scale([row[2] for row in performance])
    ranked = []
    for index, (video, _, _) in enumerate(performance):
        scored_video = dict(video)
        scored_video["performanceScore"] = round(
            0.55 * reach_scores[index] + 0.45 * velocity_scores[index], 3
        )
        ranked.append(scored_video)
    best = sorted(
        ranked,
        key=lambda video: (video["performanceScore"], int(video.get("viewCount") or 0)),
        reverse=True,
    )[:count]

    selections = defaultdict(set)
    for video in newest:
        selections[video["videoId"]].add("latest")
    for video in best:
        selections[video["videoId"]].add("best")
    combined = []
    by_id = {video["videoId"]: video for video in videos}
    for video_id, labels in selections.items():
        video = dict(by_id[video_id])
        video["selectedFor"] = sorted(labels)
        video["performanceScore"] = next(
            (item["performanceScore"] for item in ranked if item["videoId"] == video_id),
            None,
        )
        combined.append(video)
    combined.sort(key=lambda video: _timestamp(video.get("publishedAt")), reverse=True)
    return combined


def summarize_comments(comments):
    category_examples = defaultdict(list)
    category_counts = Counter()
    term_counts = Counter()

    for comment in comments:
        text = comment.get("text", "")
        matched = [name for name, pattern in SIGNAL_PATTERNS.items()
                   if pattern.search(text)]
        category = matched[0] if matched else "other"
        category_counts[category] += 1
        if len(category_examples[category]) < 3:
            category_examples[category].append(text[:240])
        term_counts.update(words(text))

    return {
        "commentCount": len(comments),
        "signals": [
            {"category": category, "count": amount,
             "examples": category_examples[category]}
            for category, amount in category_counts.most_common()
        ],
        "commonTerms": [
            {"term": term, "count": amount}
            for term, amount in term_counts.most_common(10)
        ],
    }
