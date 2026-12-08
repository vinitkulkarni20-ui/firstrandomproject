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

THEME_STOP_WORDS = STOP_WORDS | {
    "thanks", "thank", "love", "loved", "great", "awesome", "amazing",
    "excellent", "helpful", "fantastic", "brilliant", "best", "please",
    "video", "videos", "channel", "watch", "watched", "watching",
    "subscribe", "subscribed", "comment", "comments",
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

TIMESTAMP_PATTERN = re.compile(
    r"(?<!\d)(?:(\d{1,2}):([0-5]\d):([0-5]\d)|(\d{1,3}):([0-5]\d))(?!\d)"
)


def _tokens(text):
    return re.findall(r"[^\W_]+(?:['’][^\W_]+)?", (text or "").lower(), re.UNICODE)


def words(text):
    return {
        word for word in _tokens(text)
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


def _extract_themes(comments, total_comments):
    phrase_counts = Counter()
    phrase_examples = defaultdict(list)
    term_counts = Counter()
    term_examples = defaultdict(list)

    for comment in comments:
        text = comment.get("text", "")
        tokens = [
            token for token in _tokens(text)
            if len(token) > 2 and token not in THEME_STOP_WORDS
        ]
        comment_terms = set(tokens)
        comment_phrases = set()
        for size in (2, 3):
            comment_phrases.update(
                " ".join(tokens[start:start + size])
                for start in range(len(tokens) - size + 1)
                if len(set(tokens[start:start + size])) > 1
            )

        for term in comment_terms:
            term_counts[term] += 1
            if len(term_examples[term]) < 2:
                term_examples[term].append(text[:240])
        for phrase in comment_phrases:
            phrase_counts[phrase] += 1
            if len(phrase_examples[phrase]) < 2:
                phrase_examples[phrase].append(text[:240])

    phrases = [
        (phrase, count) for phrase, count in phrase_counts.items() if count >= 2
    ]
    if phrases:
        selected = sorted(phrases, key=lambda row: (-row[1], row[0]))[:8]
        examples = phrase_examples
    else:
        selected = [
            (term, count) for term, count in term_counts.items() if count >= 2
        ]
        selected = sorted(selected, key=lambda row: (-row[1], row[0]))[:8]
        examples = term_examples

    return [
        {
            "theme": theme,
            "commentCount": count,
            "sharePercent": round(count / total_comments * 100, 1)
            if total_comments else 0,
            "examples": examples[theme],
        }
        for theme, count in selected
    ]


def comment_takeaways(insights):
    total = insights["commentCount"]
    if not total:
        return ["No comments were available to analyze."]

    labels = {
        "praise": "praise",
        "concerns": "concerns",
        "requests": "requests",
        "questions": "questions",
    }
    counts = {
        signal["category"]: signal["count"]
        for signal in insights["signals"]
    }
    recognized = [
        (category, counts.get(category, 0))
        for category in labels
        if counts.get(category, 0)
    ]
    takeaways = []
    if not recognized:
        takeaways.append(
            "No clear praise, concern, request, or question pattern was "
            "recognized in this sample."
        )
    else:
        category, count = max(recognized, key=lambda item: item[1])
        share = count / total * 100
        if share >= 5:
            takeaways.append(
                f"The strongest detectable signal is {labels[category]}: "
                f"{count:,} comments ({share:.1f}% of the sample)."
            )
        else:
            takeaways.append(
                "No single recognizable response pattern dominates. "
                f"The most common detected signal is {labels[category]} "
                f"in {count:,} comments ({share:.1f}%)."
            )

    recurring = insights["themes"][:3]
    if recurring:
        phrases = ", ".join(
            f'"{theme["theme"]}" ({theme["commentCount"]:,}, '
            f"{theme['sharePercent']:.1f}%)"
            for theme in recurring
        )
        takeaways.append("Repeated topic phrases in the sample: " + phrases + ".")

    for signal_category, category_label, key in (
        ("requests", "request", "requestThemes"),
        ("questions", "question", "questionThemes"),
        ("concerns", "concern", "concernThemes"),
        ("praise", "praise", "praiseThemes"),
    ):
        themes = insights[key]
        if counts.get(signal_category, 0) >= 2 and themes:
            theme = themes[0]
            takeaways.append(
                f'A repeated {category_label} topic is "{theme["theme"]}" '
                f"({theme['commentCount']:,} comments)."
            )

    return takeaways


def _comment_timestamps(comments):
    mentions = defaultdict(lambda: {"commentCount": 0, "examples": []})
    for comment in comments:
        text = comment.get("text", "")
        seconds_in_comment = set()
        for match in TIMESTAMP_PATTERN.finditer(text):
            if match.group(1) is not None:
                hours, minutes, seconds = map(int, match.groups()[:3])
                value = hours * 3600 + minutes * 60 + seconds
            else:
                minutes, seconds = map(int, match.groups()[3:])
                value = minutes * 60 + seconds
            seconds_in_comment.add(value)

        for value in seconds_in_comment:
            item = mentions[value]
            item["commentCount"] += 1
            if len(item["examples"]) < 2:
                item["examples"].append(text[:240])

    return [
        {
            "seconds": seconds,
            "timestamp": (
                f"{seconds // 3600}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"
                if seconds >= 3600
                else f"{seconds // 60}:{seconds % 60:02d}"
            ),
            **item,
        }
        for seconds, item in sorted(
            mentions.items(), key=lambda row: (-row[1]["commentCount"], row[0])
        )
    ]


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
    comments_by_category = defaultdict(list)

    for comment in comments:
        text = comment.get("text", "")
        matched = [name for name, pattern in SIGNAL_PATTERNS.items()
                   if pattern.search(text)]
        if not matched:
            matched = ["other"]
        for category in matched:
            category_counts[category] += 1
            comments_by_category[category].append(comment)
            if len(category_examples[category]) < 3:
                category_examples[category].append(text[:240])
        term_counts.update(words(text))

    return {
        "commentCount": len(comments),
        "signals": [
            {"category": category, "count": amount,
             "sharePercent": round(amount / len(comments) * 100, 1)
             if comments else 0,
             "examples": category_examples[category]}
            for category, amount in category_counts.most_common()
        ],
        "commonTerms": [
            {"term": term, "count": amount}
            for term, amount in term_counts.most_common(10)
        ],
        "themes": _extract_themes(comments, len(comments)),
        "requestThemes": _extract_themes(
            comments_by_category["requests"], len(comments)
        ),
        "questionThemes": _extract_themes(
            comments_by_category["questions"], len(comments)
        ),
        "praiseThemes": _extract_themes(
            comments_by_category["praise"], len(comments)
        ),
        "concernThemes": _extract_themes(
            comments_by_category["concerns"], len(comments)
        ),
        "timestampMentions": _comment_timestamps(comments),
    }
