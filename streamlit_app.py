import os

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from analysis import recent_upload_stats, summarize_comments
from pdf_export import build_pdf_report
from youtube_api import (
    YouTubeApiError,
    get_channel,
    parse_channel_lookup,
    selected_videos,
    suggest_peers,
    top_level_comments,
)


MAX_PEERS = 5
RESULTS_VERSION = 2


@st.cache_data(show_spinner=False)
def _cached_pdf_report(export_data):
    return build_pdf_report(export_data)


def _api_key():
    key = os.getenv("YOUTUBE_API_KEY")
    if key:
        return key
    try:
        return st.secrets["YOUTUBE_API_KEY"]
    except (KeyError, StreamlitSecretNotFoundError):
        return None


def _analyze_channel(api_key, channel, progress_callback):
    all_videos, selected, channel_status = selected_videos(api_key, channel)
    all_comments = []
    video_results = []

    for index, video in enumerate(selected):
        progress_callback(index, len(selected), channel["title"], video["title"])
        try:
            comments = top_level_comments(api_key, video["videoId"])
            comment_status = None
        except YouTubeApiError as error:
            if error.reason in ("commentsDisabled", "videoNotFound", "forbidden"):
                comments = []
                comment_status = "Comments unavailable: " + error.message
            else:
                raise

        all_comments.extend(comments)
        video_results.append({
            **video,
            "commentsFetched": len(comments),
            "commentStatus": comment_status,
            "commentInsights": summarize_comments(comments),
        })

    result = {
        "channel": {
            key: value for key, value in channel.items()
            if key not in ("description", "uploadsPlaylistId")
        },
        "videoCountScanned": len(all_videos),
        "channelStatus": channel_status,
        "recentUploadStats": recent_upload_stats(all_videos),
        "videos": video_results,
        "commentInsights": summarize_comments(all_comments),
    }
    return result, all_comments


def _signal_count(insights, category):
    return next(
        (signal for signal in insights["signals"]
         if signal["category"] == category),
        {"count": 0, "sharePercent": 0, "examples": []},
    )


def _comment_takeaways(insights):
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
    if not recognized:
        takeaways = [
            "No clear praise, concern, request, or question pattern was "
            "recognized in this sample."
        ]
    else:
        category, count = max(recognized, key=lambda item: item[1])
        share = count / total * 100
        if share >= 5:
            lead = (
                f"The strongest detectable signal is {labels[category]}: "
                f"{count:,} comments ({share:.1f}% of the sample)."
            )
        else:
            lead = (
                "No single recognizable response pattern dominates. "
                f"The most common detected signal is {labels[category]} "
                f"in {count:,} comments ({share:.1f}%)."
            )
        takeaways = [lead]

    recurring = insights["themes"][:3]
    if recurring:
        phrases = ", ".join(
            f'"{theme["theme"]}" ({theme["commentCount"]:,}, '
            f"{theme['sharePercent']:.1f}%)"
            for theme in recurring
        )
        takeaways.append("Repeated topic phrases in the sample: " + phrases + ".")

    for signal_category, key in (
        ("concerns", "concernThemes"),
        ("praise", "praiseThemes"),
    ):
        themes = insights[key]
        if counts.get(signal_category, 0) >= 2 and themes:
            theme = themes[0]
            if signal_category == "concerns":
                takeaway = (
                    f'Potential friction to review: "{theme["theme"]}" '
                    "appears in concern-related comments"
                )
            else:
                takeaway = (
                    f'A possible strength to build on: viewers praised '
                    f'"{theme["theme"]}"'
                )
            takeaways.append(
                f"{takeaway} ({theme['commentCount']:,} comments)."
            )

    return takeaways


def _render_signal_metrics(insights):
    columns = st.columns(4)
    for column, category, label in zip(
        columns,
        ("praise", "concerns", "requests", "questions"),
        ("Praise", "Concerns", "Requests", "Questions"),
    ):
        signal = _signal_count(insights, category)
        column.metric(
            label,
            f"{signal['count']:,}",
            help=(
                f"{signal['count']:,} of {insights['commentCount']:,} sampled "
                f"comments matched the app's rule for {label.lower()}. "
                "A comment can match more than one category; this is not a "
                "percentage of all viewers."
            ),
        )
        column.caption(
            f"{signal['sharePercent']:.1f}% of "
            f"{insights['commentCount']:,} sampled comments"
        )
    st.caption(
        "Each percentage is the number of sampled comments matching that "
        "signal divided by the total sampled comments. Categories can overlap; "
        "these are not percentages of viewers."
    )
    with st.expander("What counts as praise, concern, request, or question?"):
        st.markdown(
            "- **Praise:** wording such as “love,” “great,” or “helpful.”\n"
            "- **Concerns:** wording such as “confusing,” “wrong,” “problem,” "
                "or “does not work.” A concern signal identifies wording to review; "
                "it does not establish that the video is wrong.\n"
            "- **Requests:** wording such as “please,” “could you,” or “next video.”\n"
            "- **Questions:** a question mark or question words such as “how,” "
            "“why,” or “what.”\n\n"
            "These are phrase-based signals, not a judgment of the whole comment. "
            "For example, one comment can praise the video and ask a question."
        )


def _render_audience_readout(insights):
    st.markdown("#### What the comments appear to be saying")
    takeaways = _comment_takeaways(insights)
    st.info(takeaways[0])
    for takeaway in takeaways[1:]:
        st.markdown(f"- {takeaway}")
    _render_question_request_signals(insights)
    _render_signal_metrics(insights)


def _render_question_request_signals(insights):
    for category, label, themes_key, action in (
        (
            "requests",
            "What viewers are requesting",
            "requestThemes",
            "A follow-up video or segment could address these requests.",
        ),
        (
            "questions",
            "What viewers are asking",
            "questionThemes",
            "These recurring questions may point to details worth clarifying.",
        ),
    ):
        signal = _signal_count(insights, category)
        if not signal["count"]:
            continue

        st.markdown(f"**{label}**")
        themes = insights[themes_key][:3]
        if themes:
            topic_summary = "; ".join(
                f'"{theme["theme"]}" ({theme["commentCount"]} comments)'
                for theme in themes
            )
            st.markdown(f"Recurring topics: {topic_summary}.")
            st.caption(action)
        else:
            st.caption(
                "No repeated topic phrase was clear enough to summarize; "
                "examples below show the actual wording."
            )

        for example in signal["examples"][:2]:
            st.text("Example comment: " + example)


def _render_theme_section(title, themes):
    st.markdown(f"#### {title}")
    if not themes:
        st.caption("No repeated themes were detected in this sample.")
        return
    for theme in themes:
        st.markdown(
            f"**{theme['theme'].capitalize()}** — "
            f"{theme['commentCount']} comments ({theme['sharePercent']:.1f}%)"
        )
        if theme["examples"]:
            st.text("Example: " + theme["examples"][0])


def _subscriber_label(channel):
    count = channel.get("subscriberCount")
    return f"{count:,} subscribers" if count is not None else "subscriber count hidden"


def _format_duration(seconds):
    if seconds is None:
        return "not available"
    minutes, remaining_seconds = divmod(seconds, 60)
    if minutes:
        return f"{minutes} min {remaining_seconds} sec"
    return f"{remaining_seconds} sec"


def _render_peer_suggestions(peers, peer_results):
    st.subheader("Top selected peer channels", anchor=False)
    if not peers:
        st.info(
            "No suitable peer channels were found. The analysis will still "
            "cover your channel."
        )
        return
    st.caption(
        f"Showing the {len(peers)} strongest matches found. If fewer than five "
        "strong matches are available, the app broadens its search and includes "
        "the best lower-scoring candidates it can find."
    )
    results_by_id = {
        result["channel"]["channelId"]: result for result in peer_results
    }
    for index, peer in enumerate(peers, start=1):
        st.markdown(
            f"{index}. [{peer['title']}]({peer['url']}) — "
            f"{_subscriber_label(peer)} · {peer['score']}% similarity"
        )
        result = results_by_id.get(peer["channelId"])
        if result:
            recent = result["recentUploadStats"]
            avg_duration = recent["averageStandardDurationSeconds"]
            avg_label = (
                _format_duration(avg_duration)
                if avg_duration is not None else "n/a"
            )
            st.caption(
                f"Last 30 days: {recent['totalVideos']} videos; "
                f"{recent['standardVideos']} over 3 min (average {avg_label}); "
                f"{recent['shortFormVideos']} 3 min or less."
                + (
                    f" Duration unavailable for "
                    f"{recent['durationUnavailableVideos']}."
                    if recent["durationUnavailableVideos"] else ""
                )
            )
    st.caption(
        "Short-form is classified by duration (3 minutes or less); YouTube's "
        "public API does not expose aspect ratio, so this cannot confirm every "
        "video is a YouTube Short."
    )


def _export_insights(insights):
    return {
        "sampled_comment_count": insights["commentCount"],
        "takeaways": _comment_takeaways(insights),
        "signals": [
            {
                "category": signal["category"],
                "comment_count": signal["count"],
                "share_of_sample_percent": signal["sharePercent"],
                "examples": signal["examples"],
            }
            for signal in insights["signals"]
        ],
        "recurring_themes": insights["themes"],
        "praise_themes": insights["praiseThemes"],
        "concern_themes": insights["concernThemes"],
        "request_themes": insights["requestThemes"],
        "question_themes": insights["questionThemes"],
    }


def _export_channel(result):
    channel = result["channel"]
    exported = {
        "title": channel["title"],
        "url": channel["url"],
        "subscriber_count": channel.get("subscriberCount"),
        "recent_uploads_last_30_days": result["recentUploadStats"],
        "comment_insights": _export_insights(result["commentInsights"]),
        "videos": [
            {
                "title": video["title"],
                "url": video["url"],
                "published_at": video["publishedAt"],
                "view_count": video["viewCount"],
                "sampled_comment_count": video["commentsFetched"],
                "comment_insights": _export_insights(video["commentInsights"]),
            }
            for video in result["videos"]
        ],
    }
    if "score" in channel:
        exported["similarity_score"] = channel["score"]
        exported["match_reasons"] = channel["reasons"]
    return exported


def _render_channel_identity(channel):
    st.markdown(
        f"**Your channel:** [{channel['title']}]({channel['url']}) · "
        f"{_subscriber_label(channel)} · {channel['videoCount']:,} videos"
    )


def _render_channel_status(result):
    status = result.get("channelStatus")
    if status:
        st.warning(
            f"{result['channel']['title']}: {status}"
        )


def _render_video_details(video):
    st.markdown(f"**{video['title']}**")
    st.markdown(
        f"[Watch video]({video['url']}) · "
        f"{video['viewCount']:,} views · "
        f"{video['commentsFetched']:,} comments sampled · "
        f"Selected for: {', '.join(video['selectedFor'])}"
    )
    if video["commentStatus"]:
        st.warning(video["commentStatus"])

    insights = video["commentInsights"]
    _render_theme_section("Repeated topics", insights["themes"])
    positive, negative = st.columns(2)
    with positive:
        _render_theme_section("Praise themes", insights["praiseThemes"])
    with negative:
        _render_theme_section("Concern themes", insights["concernThemes"])
    _render_theme_section("Requests", insights["requestThemes"])
    _render_theme_section("Questions", insights["questionThemes"])

    timestamps = insights["timestampMentions"]
    st.markdown("#### Timestamp mentions")
    if not timestamps:
        st.caption("No timestamp references were found in the sampled comments.")
    else:
        for mention in timestamps:
            timestamp_url = f"{video['url']}&t={mention['seconds']}s"
            st.markdown(
                f"[{mention['timestamp']}]({timestamp_url}) — "
                f"mentioned in {mention['commentCount']} comments"
            )
            if mention["examples"]:
                st.text("Example: " + mention["examples"][0])


def _run_analysis(api_key, channels):
    progress = st.progress(0.0)
    status = st.empty()
    results = []
    peer_comments = []
    selected_video_count = 0

    for channel_index, channel in enumerate(channels):
        status.info(f"Scanning videos for {channel['title']}...")

        def update_video_progress(video_index, video_total, title, video_title):
            status.info(
                f"{title}: fetching comments for video "
                f"{video_index + 1} of {video_total}: {video_title}"
            )

        result, comments = _analyze_channel(
            api_key, channel, update_video_progress
        )
        results.append(result)
        if channel_index:
            peer_comments.extend(comments)
        selected_video_count += len(result["videos"])
        progress.progress((channel_index + 1) / len(channels))

    status.success(
        f"Analysis complete: {len(channels)} channels and "
        f"{selected_video_count} selected videos."
    )
    return {
        "channels": results,
        "peerInsights": summarize_comments(peer_comments),
    }


st.set_page_config(
    page_title="YouTube Audience Insights",
    layout="wide",
)

if st.session_state.get("results_version") != RESULTS_VERSION:
    for key in ("primary_channel", "suggested_peers", "analysis_results"):
        st.session_state.pop(key, None)
    st.session_state["results_version"] = RESULTS_VERSION

st.title("YouTube Audience Insights", anchor=False)
st.caption(
    "Enter your channel once. The app will find peer channels, analyze both "
    "audiences, and show the evidence behind its takeaways."
)

api_key = _api_key()
if not api_key:
    st.error(
        "YouTube API key is not configured. Add YOUTUBE_API_KEY to "
        "Streamlit app secrets before using the analyzer."
    )
    st.stop()

with st.form("channel-lookup"):
    channel_input = st.text_input(
        "Your YouTube channel",
        placeholder="Channel name, @handle, or channel URL",
    )
    lookup_submitted = st.form_submit_button("Go", type="primary")

if lookup_submitted:
    for key in ("primary_channel", "suggested_peers", "analysis_results"):
        st.session_state.pop(key, None)
    try:
        lookup_kind, identifier = parse_channel_lookup(channel_input)
        primary = get_channel(api_key, identifier, lookup_kind)
        if not primary:
            st.error("No matching YouTube channel was found.")
        else:
            peers = suggest_peers(api_key, primary, MAX_PEERS)
            st.session_state["primary_channel"] = primary
            st.session_state["suggested_peers"] = peers
            st.session_state["analysis_results"] = _run_analysis(
                api_key, [primary, *peers]
            )
    except ValueError as error:
        st.error(str(error))
    except YouTubeApiError as error:
        st.error(error.message)

primary_channel = st.session_state.get("primary_channel")
suggested_peers = st.session_state.get("suggested_peers", [])
analysis_results = st.session_state.get("analysis_results")

if primary_channel:
    _render_channel_identity(primary_channel)

if analysis_results:
    channels = analysis_results["channels"]
    primary_result = channels[0]
    peer_results = channels[1:]
    if primary_channel:
        _render_peer_suggestions(suggested_peers, peer_results)
    st.divider()

    st.subheader("1. Your channel comments", anchor=False)
    _render_channel_status(primary_result)
    _render_audience_readout(primary_result["commentInsights"])
    st.caption(
        f"Based on {primary_result['commentInsights']['commentCount']:,} "
        f"sampled comments from {len(primary_result['videos'])} videos "
        "selected from your channel only."
    )

    st.subheader("2. Peer-channel comments", anchor=False)
    if peer_results:
        peer_insights = analysis_results["peerInsights"]
        for result in peer_results:
            _render_channel_status(result)
        analyzed_peer_count = sum(
            not result.get("channelStatus") for result in peer_results
        )
        peer_video_count = sum(len(result["videos"]) for result in peer_results)
        st.caption(
            f"Combined view across {analyzed_peer_count} analyzed peer channels "
            f"({len(peer_results)} selected) and "
            f"{peer_insights['commentCount']:,} sampled comments from "
            f"{peer_video_count} selected videos (up to 10 per peer)."
        )
        _render_audience_readout(peer_insights)
    else:
        st.info("No peer comments were available to compare.")

    export_data = {
        "your_channel": _export_channel(primary_result),
        "peers": [_export_channel(result) for result in peer_results],
        "combined_peer_comment_insights": _export_insights(
            analysis_results["peerInsights"]
        ),
    }
    st.download_button(
        "Download results",
        data=_cached_pdf_report(export_data),
        file_name="youtube-audience-insights.pdf",
        mime="application/pdf",
    )

    with st.expander("How we reached these conclusions: evidence and details"):
        st.markdown(
            "- For each channel, the app selects up to five newest videos and "
            "five best-performing videos. Duplicates are counted once.\n"
            "- Best-performing videos are ranked using views relative to "
            "subscribers (55%) and view velocity (45%).\n"
            "- Up to 100 top-level comments per selected video are sampled; "
            "replies and additional comment pages are not included.\n"
            "- Peer matching checks topic overlap, subscriber scale, stated "
            "language, and stated country. Candidates are ranked by topic "
            "similarity (50%), subscriber scale (30%), language (12%), and "
            "country (8%). If fewer than five candidates reach 40/100 after "
            "the first search, the app broadens its search; any candidates "
            "found can still be included below that preference. Country is only a "
            "weak proxy for region. Similarity is a ranking aid, not a probability.\n"
            "- Last-30-day video counts and durations use the same video metadata "
            "retrieved for analysis. Short-form is estimated from runtime at "
            "three minutes or less; aspect ratio is unavailable.\n"
            "- Comment signals are rule-based, primarily English, and categories "
            "can overlap. They are directional indicators, not an AI-generated "
            "or representative survey."
        )
        for result in channels:
            channel = result["channel"]
            st.subheader(channel["title"], anchor=False)
            _render_channel_status(result)
            st.caption(
                f"{result['commentInsights']['commentCount']:,} comments "
                f"sampled; scanned {result['videoCountScanned']:,} public videos."
            )
            for video in result["videos"]:
                _render_video_details(video)
