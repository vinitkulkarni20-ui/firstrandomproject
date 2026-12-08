import os

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from analysis import summarize_comments
from youtube_api import (
    YouTubeApiError,
    get_channel,
    parse_channel_lookup,
    selected_videos,
    suggest_peers,
    top_level_comments,
)


MAX_PEERS = 5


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
            f"{signal['sharePercent']:.1f}% of comments",
        )


def _render_audience_readout(insights):
    st.markdown("#### What the comments appear to be saying")
    takeaways = _comment_takeaways(insights)
    st.info(takeaways[0])
    for takeaway in takeaways[1:]:
        st.markdown(f"- {takeaway}")
    _render_signal_metrics(insights)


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


def _render_peer_suggestions(peers):
    st.subheader("Automatically selected peer channels", anchor=False)
    if not peers:
        st.info(
            "No suitable peer channels were found. The analysis will still "
            "cover your channel."
        )
        return
    st.caption(
        f"Selected the {len(peers)} strongest matches found; fewer than five "
        "may be available for some channel topics."
    )
    for index, peer in enumerate(peers, start=1):
        reasons = ", ".join(peer["reasons"]) or "overall channel similarity"
        st.markdown(
            f"{index}. [{peer['title']}]({peer['url']}) — "
            f"{_subscriber_label(peer)} · {peer['score']}% match"
        )
        st.caption(f"Match signals: {reasons}.")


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
    _render_peer_suggestions(suggested_peers)

if analysis_results:
    channels = analysis_results["channels"]
    primary_result = channels[0]
    peer_results = channels[1:]
    st.divider()

    st.subheader("1. Your channel comments", anchor=False)
    _render_channel_status(primary_result)
    _render_audience_readout(primary_result["commentInsights"])
    st.caption(
        f"Based on {primary_result['commentInsights']['commentCount']:,} "
        f"sampled comments across {len(primary_result['videos'])} videos."
    )

    st.subheader("2. Peer-channel comments", anchor=False)
    if peer_results:
        peer_insights = analysis_results["peerInsights"]
        for result in peer_results:
            _render_channel_status(result)
        analyzed_peer_count = sum(
            not result.get("channelStatus") for result in peer_results
        )
        st.caption(
            f"Combined view across {analyzed_peer_count} analyzed peer channels "
            f"({len(peer_results)} selected) and "
            f"{peer_insights['commentCount']:,} sampled comments."
        )
        _render_audience_readout(peer_insights)
    else:
        st.info("No peer comments were available to compare.")

    with st.expander("How we reached these conclusions: evidence and details"):
        st.markdown(
            "- For each channel, the app selects up to five newest videos and "
            "five best-performing videos. Duplicates are counted once.\n"
            "- Best-performing videos are ranked using views relative to "
            "subscribers (55%) and view velocity (45%).\n"
            "- Up to 100 top-level comments per selected video are sampled; "
            "replies and additional comment pages are not included.\n"
            "- Peer matching considers topic overlap, subscriber scale, stated "
            "language, and stated country. Country is only a weak proxy for region.\n"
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
