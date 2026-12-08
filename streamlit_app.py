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
    all_videos, selected = selected_videos(api_key, channel)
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

    return {
        "channel": {
            key: value for key, value in channel.items()
            if key not in ("description", "uploadsPlaylistId")
        },
        "videoCountScanned": len(all_videos),
        "videos": video_results,
        "commentInsights": summarize_comments(all_comments),
    }


def _signal_count(insights, category):
    return next(
        (signal for signal in insights["signals"]
         if signal["category"] == category),
        {"count": 0, "sharePercent": 0, "examples": []},
    )


def _render_theme_section(title, themes):
    st.markdown(f"#### {title}")
    if not themes:
        st.caption("No repeated themes were detected in this sample.")
        return
    for theme in themes:
        st.markdown(
            f"**{theme['theme'].capitalize()}** — "
            f"{theme['commentCount']} comments ({theme['sharePercent']}%)"
        )
        if theme["examples"]:
            st.text("Example: " + theme["examples"][0])


def _idea_themes(insights):
    merged = {}
    for label, themes in (
        ("request", insights["requestThemes"]),
        ("question", insights["questionThemes"]),
    ):
        for theme in themes:
            key = theme["theme"].casefold()
            item = merged.setdefault(key, {
                "theme": theme["theme"],
                "commentCount": 0,
                "sharePercent": 0,
                "sources": set(),
                "examples": [],
            })
            item["commentCount"] = max(item["commentCount"], theme["commentCount"])
            item["sharePercent"] = max(item["sharePercent"], theme["sharePercent"])
            item["sources"].add(label)
            for example in theme["examples"]:
                if example not in item["examples"] and len(item["examples"]) < 2:
                    item["examples"].append(example)
    return sorted(
        merged.values(),
        key=lambda item: (-item["commentCount"], item["theme"]),
    )[:5]


def _render_channel_summary(result):
    channel = result["channel"]
    insights = result["commentInsights"]
    likes = _signal_count(insights, "praise")
    concerns = _signal_count(insights, "concerns")
    requests = _signal_count(insights, "requests")

    st.subheader(channel["title"])
    st.caption(
        f"{insights['commentCount']:,} comments sampled across "
        f"{len(result['videos'])} selected videos; scanned "
        f"{result['videoCountScanned']:,} public videos."
    )
    columns = st.columns(4)
    columns[0].metric("Comments sampled", f"{insights['commentCount']:,}")
    columns[1].metric("Praise signals", f"{likes['count']:,}",
                      f"{likes['sharePercent']}% of sample")
    columns[2].metric("Concern signals", f"{concerns['count']:,}",
                      f"{concerns['sharePercent']}% of sample")
    columns[3].metric("Request signals", f"{requests['count']:,}",
                      f"{requests['sharePercent']}% of sample")

    positive, negative = st.columns(2)
    with positive:
        _render_theme_section("What viewers seem to like", insights["praiseThemes"])
    with negative:
        _render_theme_section("Potential dislikes or friction", insights["concernThemes"])
    _render_theme_section("Recurring audience themes", insights["themes"])
    _render_theme_section("Repeated questions", insights["questionThemes"])

    ideas = _idea_themes(insights)
    st.markdown("#### Possible next-video ideas")
    if not ideas:
        st.caption(
            "No repeated question or request themes were detected. "
            "Treat these as audience signals, not guarantees of demand."
        )
    else:
        for idea in ideas:
            sources = " and ".join(sorted(idea["sources"]))
            st.markdown(
                f"**Explore: {idea['theme'].capitalize()}** — "
                f"raised in {idea['commentCount']} comments "
                f"({idea['sharePercent']}% of the sample; {sources})."
            )
            if idea["examples"]:
                st.text("Example: " + idea["examples"][0])


def _render_video(video):
    with st.expander(video["title"]):
        st.markdown(
            f"[Watch video]({video['url']}) · "
            f"{video['viewCount']:,} views · "
            f"{video['commentsFetched']:,} comments sampled · "
            f"Selected for: {', '.join(video['selectedFor'])}"
        )
        if video["commentStatus"]:
            st.warning(video["commentStatus"])

        insights = video["commentInsights"]
        liked, disliked = st.columns(2)
        with liked:
            _render_theme_section("Praise themes", insights["praiseThemes"])
        with disliked:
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
    selected_video_count = 0

    for channel_index, channel in enumerate(channels):
        status.info(f"Scanning videos for {channel['title']}…")

        def update_video_progress(video_index, video_total, title, video_title):
            status.info(
                f"{title}: fetching comments for video "
                f"{video_index + 1} of {video_total}: {video_title}"
            )

        result = _analyze_channel(api_key, channel, update_video_progress)
        results.append(result)
        selected_video_count += len(result["videos"])
        progress.progress((channel_index + 1) / len(channels))

    status.success(
        f"Analysis complete: {len(channels)} channels and "
        f"{selected_video_count} selected videos."
    )
    return results


st.set_page_config(
    page_title="YouTube Audience Insights",
    page_icon="📺",
    layout="wide",
)

st.title("YouTube Audience Insights")
st.caption(
    "Explore public comment themes, audience questions, recurring requests, "
    "and timestamp mentions across your channel and peer channels."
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
        placeholder="Channel name, @handle, or URL",
    )
    lookup_submitted = st.form_submit_button("Find channel and peers")

if lookup_submitted:
    st.session_state.pop("primary_channel", None)
    st.session_state.pop("suggested_peers", None)
    st.session_state.pop("analysis_results", None)
    try:
        lookup_kind, identifier = parse_channel_lookup(channel_input)
        primary = get_channel(api_key, identifier, lookup_kind)
        if not primary:
            st.error("No matching YouTube channel was found.")
        else:
            st.session_state["primary_channel"] = primary
            st.session_state["suggested_peers"] = suggest_peers(
                api_key, primary, MAX_PEERS
            )
            st.success(f"Found {primary['title']}. Review the peer suggestions below.")
    except ValueError as error:
        st.error(str(error))
    except YouTubeApiError as error:
        st.error(error.message)

primary_channel = st.session_state.get("primary_channel")
suggested_peers = st.session_state.get("suggested_peers", [])

if primary_channel:
    if primary_channel.get("thumbnail"):
        st.image(primary_channel["thumbnail"], width=100)
    st.markdown(
        f"**{primary_channel['title']}** · "
        f"{(primary_channel.get('subscriberCount') or 0):,} subscribers · "
        f"{primary_channel['videoCount']:,} videos"
    )
    st.markdown("### Choose up to five peer channels")
    if not suggested_peers:
        st.info("No peer suggestions were found. You can add channels manually.")

    peers_by_id = {peer["channelId"]: peer for peer in suggested_peers}
    peer_ids = list(peers_by_id)
    selected_peer_ids = st.multiselect(
        "Suggested peers",
        options=peer_ids,
        default=peer_ids[:MAX_PEERS],
        format_func=lambda channel_id: (
            f"{peers_by_id[channel_id]['title']} "
            f"({peers_by_id[channel_id]['score']}% match)"
        ),
    )
    manual_peer_text = st.text_area(
        "Add other channels (one channel name, @handle, or URL per line)",
        height=90,
    )

    if st.button("Analyze selected channels", type="primary"):
        st.session_state.pop("analysis_results", None)
        manual_values = [
            line.strip() for line in manual_peer_text.splitlines() if line.strip()
        ]
        channels = [primary_channel]
        channels.extend(peers_by_id[channel_id] for channel_id in selected_peer_ids)
        seen = {channel["channelId"] for channel in channels}
        try:
            too_many_peers = False
            for value in manual_values:
                kind, identifier = parse_channel_lookup(value)
                peer = get_channel(api_key, identifier, kind)
                if not peer:
                    st.warning(f"Could not find peer channel: {value}")
                elif peer["channelId"] not in seen:
                    if len(channels) >= MAX_PEERS + 1:
                        st.error("Choose no more than five distinct peer channels.")
                        too_many_peers = True
                        break
                    seen.add(peer["channelId"])
                    channels.append(peer)
            if not too_many_peers:
                st.session_state["analysis_results"] = _run_analysis(
                    api_key, channels
                )
        except (ValueError, YouTubeApiError) as error:
            st.error(str(error))

analysis_results = st.session_state.get("analysis_results")
if analysis_results:
    st.divider()
    overview_tab, peers_tab, videos_tab = st.tabs(
        ["Audience overview", "Peer comparison", "Video details"]
    )
    with overview_tab:
        _render_channel_summary(analysis_results[0])

    with peers_tab:
        if len(analysis_results) == 1:
            st.info("Add peers and run the analysis to compare channels.")
        else:
            rows = []
            for result in analysis_results:
                insights = result["commentInsights"]
                rows.append({
                    "Channel": result["channel"]["title"],
                    "Comments sampled": insights["commentCount"],
                    "Praise signals": _signal_count(insights, "praise")["sharePercent"],
                    "Concern signals": _signal_count(insights, "concerns")["sharePercent"],
                    "Request signals": _signal_count(insights, "requests")["sharePercent"],
                })
            st.dataframe(rows, use_container_width=True, hide_index=True)
            for result in analysis_results[1:]:
                with st.expander(result["channel"]["title"]):
                    _render_channel_summary(result)

    with videos_tab:
        for result in analysis_results:
            st.subheader(result["channel"]["title"])
            for video in result["videos"]:
                _render_video(video)

    st.caption(
        "The first version samples up to 100 top-level comments per video; replies "
        "are not included. Phrase-based signals are heuristic, primarily English, "
        "and can overlap. Timestamp results only reflect explicit timecodes in "
        "comments. Examples are provided so you can judge each inference."
    )
