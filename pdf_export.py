import html
import io
import os
import unicodedata

import reportlab
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


FONT_NAME = "AudienceVera"
FONT_BOLD = "AudienceVera-Bold"


def _register_fonts():
    if FONT_NAME not in pdfmetrics.getRegisteredFontNames():
        font_dir = os.path.join(os.path.dirname(reportlab.__file__), "fonts")
        pdfmetrics.registerFont(
            TTFont(FONT_NAME, os.path.join(font_dir, "Vera.ttf"))
        )
        pdfmetrics.registerFont(
            TTFont(FONT_BOLD, os.path.join(font_dir, "VeraBd.ttf"))
        )
    return set(pdfmetrics.getFont(FONT_NAME).face.charToGlyph)


def _safe_text(value, supported_characters):
    normalized = unicodedata.normalize("NFKC", str(value))
    safe = []
    for character in normalized:
        if character.isspace():
            safe.append(" ")
        else:
            safe.append(
                character if ord(character) in supported_characters else "?"
            )
    return html.escape("".join(safe), quote=False)


def _styles():
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="ReportTitle",
        parent=styles["Title"],
        fontName=FONT_BOLD,
        fontSize=20,
        leading=25,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#183153"),
        spaceAfter=8,
    ))
    styles.add(ParagraphStyle(
        name="ReportHeading1",
        parent=styles["Heading1"],
        fontName=FONT_BOLD,
        fontSize=16,
        leading=20,
        textColor=colors.HexColor("#183153"),
        spaceBefore=12,
        spaceAfter=7,
    ))
    styles.add(ParagraphStyle(
        name="ReportHeading2",
        parent=styles["Heading2"],
        fontName=FONT_BOLD,
        fontSize=12,
        leading=15,
        textColor=colors.HexColor("#24527a"),
        spaceBefore=9,
        spaceAfter=5,
    ))
    styles.add(ParagraphStyle(
        name="ReportBody",
        parent=styles["BodyText"],
        fontName=FONT_NAME,
        fontSize=9,
        leading=12,
        spaceAfter=4,
    ))
    styles.add(ParagraphStyle(
        name="ReportSmall",
        parent=styles["BodyText"],
        fontName=FONT_NAME,
        fontSize=8,
        leading=10,
        textColor=colors.HexColor("#4b5563"),
        spaceAfter=3,
    ))
    styles.add(ParagraphStyle(
        name="ReportTableHeader",
        parent=styles["BodyText"],
        fontName=FONT_BOLD,
        fontSize=8,
        leading=10,
        textColor=colors.white,
    ))
    return styles


def _paragraph(value, style, supported_characters):
    return Paragraph(_safe_text(value, supported_characters), style)


def _add_signal_table(story, insights, styles, supported_characters):
    signals = insights.get("signals", [])
    if not signals:
        return

    rows = [[
        _paragraph("Signal", styles["ReportTableHeader"], supported_characters),
        _paragraph("Comments", styles["ReportTableHeader"], supported_characters),
        _paragraph("Share of sample", styles["ReportTableHeader"],
                   supported_characters),
    ]]
    for signal in signals:
        rows.append([
            _paragraph(signal.get("category", "").capitalize(),
                       styles["ReportBody"], supported_characters),
            _paragraph(f"{signal.get('comment_count', 0):,}",
                       styles["ReportBody"], supported_characters),
            _paragraph(
                f"{signal.get('share_of_sample_percent', 0):.1f}%",
                styles["ReportBody"],
                supported_characters,
            ),
        ])

    table = Table(rows, colWidths=[60 * mm, 35 * mm, 55 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#24527a")),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, colors.HexColor("#f3f6f9")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(table)
    story.append(Spacer(1, 4))
    story.append(_paragraph(
        "Shares are percentages of sampled comments, not viewers. A comment "
        "can match more than one signal.",
        styles["ReportSmall"],
        supported_characters,
    ))


def _add_theme_group(story, label, themes, styles, supported_characters):
    if not themes:
        return
    story.append(_paragraph(label, styles["ReportHeading2"], supported_characters))
    for theme in themes:
        heading = (
            f"{theme.get('theme', 'Theme')} — "
            f"{theme.get('commentCount', 0):,} comments "
            f"({theme.get('sharePercent', 0):.1f}%)"
        )
        story.append(_paragraph(heading, styles["ReportBody"], supported_characters))
        for example in theme.get("examples", [])[:2]:
            story.append(_paragraph(
                "Example: " + example,
                styles["ReportSmall"],
                supported_characters,
            ))


def _add_insights(story, title, insights, styles, supported_characters):
    story.append(_paragraph(title, styles["ReportHeading2"], supported_characters))
    story.append(_paragraph(
        f"{insights.get('sampled_comment_count', 0):,} comments sampled",
        styles["ReportBody"],
        supported_characters,
    ))
    for takeaway in insights.get("takeaways", []):
        story.append(_paragraph(
            "• " + takeaway,
            styles["ReportBody"],
            supported_characters,
        ))

    _add_signal_table(story, insights, styles, supported_characters)
    signals = {
        signal.get("category"): signal for signal in insights.get("signals", [])
    }
    for category, label in (
        ("requests", "Request examples"),
        ("questions", "Question examples"),
    ):
        examples = signals.get(category, {}).get("examples", [])[:2]
        if examples:
            story.append(_paragraph(
                label, styles["ReportHeading2"], supported_characters
            ))
            for example in examples:
                story.append(_paragraph(
                    "Example comment: " + example,
                    styles["ReportBody"],
                    supported_characters,
                ))

    for key, label in (
        ("recurring_themes", "Recurring topics"),
        ("praise_themes", "Praise themes"),
        ("concern_themes", "Concern themes"),
        ("request_themes", "Request themes"),
        ("question_themes", "Question themes"),
    ):
        _add_theme_group(
            story, label, insights.get(key, []), styles, supported_characters
        )


def _add_channel(story, channel, styles, supported_characters):
    story.append(_paragraph(
        channel.get("title", "Channel"),
        styles["ReportHeading1"],
        supported_characters,
    ))
    identity = [channel.get("url", "")]
    subscriber_count = channel.get("subscriber_count")
    if subscriber_count is not None:
        identity.append(f"{subscriber_count:,} subscribers")
    if channel.get("similarity_score") is not None:
        identity.append(f"{channel['similarity_score']}% similarity")
    story.append(_paragraph(
        " | ".join(identity), styles["ReportBody"], supported_characters
    ))

    recent = channel.get("recent_uploads_last_30_days") or {}
    if recent:
        avg_seconds = recent.get("averageStandardDurationSeconds")
        avg_duration = (
            f"{avg_seconds // 60} min {avg_seconds % 60} sec"
            if avg_seconds is not None else "not available"
        )
        story.append(_paragraph(
            "Last 30 days: "
            f"{recent.get('totalVideos', 0)} videos; "
            f"{recent.get('standardVideos', 0)} over 3 min "
            f"(average {avg_duration}); "
            f"{recent.get('shortFormVideos', 0)} 3 min or less.",
            styles["ReportBody"],
            supported_characters,
        ))

    _add_insights(
        story,
        "Comment overview",
        channel.get("comment_insights", {}),
        styles,
        supported_characters,
    )
    for video in channel.get("videos", []):
        video_title = video.get("title", "Video")
        story.append(_paragraph(
            video_title, styles["ReportHeading2"], supported_characters
        ))
        story.append(_paragraph(
            f"{video.get('published_at', '')} | "
            f"{video.get('view_count', 0):,} views | "
            f"{video.get('sampled_comment_count', 0):,} comments sampled | "
            f"{video.get('url', '')}",
            styles["ReportSmall"],
            supported_characters,
        ))
        _add_insights(
            story,
            "Video comment signals",
            video.get("comment_insights", {}),
            styles,
            supported_characters,
        )


def _draw_page_number(canvas, document):
    canvas.saveState()
    canvas.setFont(FONT_NAME, 8)
    canvas.setFillColor(colors.HexColor("#64748b"))
    canvas.drawString(18 * mm, 12 * mm, "YouTube Audience Insights")
    canvas.drawRightString(
        A4[0] - 18 * mm,
        12 * mm,
        f"Page {document.page}",
    )
    canvas.restoreState()


def build_pdf_report(export_data):
    supported_characters = _register_fonts()
    styles = _styles()
    output = io.BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=17 * mm,
        bottomMargin=20 * mm,
        title="YouTube Audience Insights",
        author="YouTube Audience Insights",
    )
    story = [
        _paragraph("YouTube Audience Insights", styles["ReportTitle"],
                   supported_characters),
        _paragraph(
            "Audience comment analysis and selected peer-channel results",
            styles["ReportBody"],
            supported_characters,
        ),
    ]

    _add_channel(
        story,
        export_data.get("your_channel", {}),
        styles,
        supported_characters,
    )

    peer_insights = export_data.get("combined_peer_comment_insights", {})
    if export_data.get("peers"):
        story.append(PageBreak())
        _add_insights(
            story,
            "Combined peer-channel comments",
            peer_insights,
            styles,
            supported_characters,
        )
        for peer in export_data["peers"]:
            _add_channel(story, peer, styles, supported_characters)

    document.build(
        story,
        onFirstPage=_draw_page_number,
        onLaterPages=_draw_page_number,
    )
    return output.getvalue()
