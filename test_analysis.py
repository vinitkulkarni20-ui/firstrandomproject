import unittest
from datetime import datetime, timezone

from analysis import (
    duration_seconds,
    peer_match,
    recent_upload_stats,
    rank_video_sets,
    summarize_comments,
)


class AnalysisTests(unittest.TestCase):
    def test_peer_score_rewards_topic_and_language_match(self):
        primary = {
            "title": "Home cooking",
            "description": "Simple vegetarian recipes and kitchen tips",
            "subscriberCount": 10000,
            "language": "en",
            "country": "US",
        }
        close = {
            "title": "Vegetarian cooking",
            "description": "Easy recipes and kitchen tips",
            "subscriberCount": 12000,
            "language": "en",
            "country": "US",
        }
        distant = {
            "title": "Space news",
            "description": "Rocket launches and astronomy",
            "subscriberCount": 12000,
            "language": "fr",
            "country": "FR",
        }
        self.assertGreater(peer_match(primary, close)["score"],
                           peer_match(primary, distant)["score"])

    def test_peer_scale_affects_ranking_without_excluding_small_channels(self):
        primary = {
            "title": "Cooking recipes",
            "subscriberCount": 100000,
            "language": "en",
            "country": "US",
        }
        similar_scale = {
            "title": "Cooking recipes",
            "subscriberCount": 20000,
            "language": "en",
            "country": "US",
        }
        much_smaller = {
            "title": "Cooking recipes",
            "subscriberCount": 1000,
            "language": "en",
            "country": "US",
        }

        preferred = peer_match(primary, similar_scale)
        smaller = peer_match(primary, much_smaller)

        self.assertGreater(preferred["score"], smaller["score"])
        self.assertGreater(smaller["score"], 0)

    def test_recent_upload_stats_separates_short_duration_and_averages_long(self):
        now = datetime(2025, 2, 1, tzinfo=timezone.utc)
        videos = [
            {"publishedAt": "2025-01-20T00:00:00Z", "durationSeconds": 60},
            {"publishedAt": "2025-01-15T00:00:00Z", "durationSeconds": 600},
            {"publishedAt": "2025-01-10T00:00:00Z", "durationSeconds": 1200},
            {"publishedAt": "2024-12-31T00:00:00Z", "durationSeconds": 900},
        ]

        stats = recent_upload_stats(videos, now=now)

        self.assertEqual(stats["totalVideos"], 3)
        self.assertEqual(stats["shortFormVideos"], 1)
        self.assertEqual(stats["standardVideos"], 2)
        self.assertEqual(stats["averageStandardDurationSeconds"], 900)

    def test_iso_video_durations_support_hours_and_days(self):
        self.assertEqual(duration_seconds("PT10M"), 600)
        self.assertEqual(duration_seconds("P1DT1H"), 90000)
        self.assertIsNone(duration_seconds(""))

    def test_video_selection_unions_latest_and_best_without_duplicates(self):
        videos = [
            {"videoId": "old-hit", "publishedAt": "2024-01-01T00:00:00Z",
             "viewCount": 1000000},
            {"videoId": "new", "publishedAt": "2025-01-01T00:00:00Z",
             "viewCount": 100},
        ]
        selected = rank_video_sets(videos, 1000, count=1)
        self.assertEqual({video["videoId"] for video in selected}, {"old-hit", "new"})
        self.assertIn("best", next(v for v in selected if v["videoId"] == "old-hit")["selectedFor"])
        self.assertIn("latest", next(v for v in selected if v["videoId"] == "new")["selectedFor"])

    def test_comment_summary_keeps_counts_and_examples(self):
        summary = summarize_comments([
            {"text": "Could you make a beginner recipe next?"},
            {"text": "Thanks, this was really helpful!"},
        ])
        self.assertEqual(summary["commentCount"], 2)
        counts = {signal["category"]: signal["count"] for signal in summary["signals"]}
        self.assertEqual(counts["requests"], 1)
        self.assertEqual(counts["praise"], 1)
        self.assertTrue(summary["signals"][0]["examples"])

    def test_request_and_question_signals_keep_comment_wording_for_context(self):
        summary = summarize_comments([
            {"text": "Could you explain how the repair costs are calculated?"},
        ])
        signals = {signal["category"]: signal for signal in summary["signals"]}

        self.assertIn("repair costs", signals["requests"]["examples"][0])
        self.assertIn("repair costs", signals["questions"]["examples"][0])

    def test_filler_phrases_do_not_become_a_recurring_theme(self):
        summary = summarize_comments([
            {"text": "I watched this years ago."},
            {"text": "This was years ago."},
            {"text": "I came here years ago."},
        ])

        self.assertNotIn("years ago", {
            theme["theme"] for theme in summary["themes"]
        })

    def test_does_not_work_is_counted_as_a_concern_not_a_theme(self):
        summary = summarize_comments([
            {"text": "The setup does not work."},
            {"text": "This update does not work."},
        ])

        counts = {signal["category"]: signal["count"] for signal in summary["signals"]}
        self.assertEqual(counts["concerns"], 2)
        self.assertNotIn("does not work", {
            theme["theme"] for theme in summary["themes"]
        })

    def test_comment_themes_connect_repeated_requests_to_examples(self):
        summary = summarize_comments([
            {"text": "Could you make a beginner recipe next?"},
            {"text": "Please make a beginner recipe with lentils."},
            {"text": "Why use red lentils instead of green lentils?"},
        ])
        self.assertIn("beginner recipe", {
            theme["theme"] for theme in summary["requestThemes"]
        })
        request_theme = next(
            theme for theme in summary["requestThemes"]
            if theme["theme"] == "beginner recipe"
        )
        self.assertEqual(request_theme["commentCount"], 2)
        self.assertEqual(request_theme["sharePercent"], 66.7)
        self.assertEqual(len(request_theme["examples"]), 2)

    def test_theme_shares_preserve_small_sample_precision(self):
        summary = summarize_comments([
            {"text": "Could you make a beginner recipe next?"},
            {"text": "Please make a beginner recipe with lentils."},
            {"text": "Why use red lentils instead of green lentils?"},
        ])
        request_theme = next(
            theme for theme in summary["requestThemes"]
            if theme["theme"] == "beginner recipe"
        )
        self.assertEqual(request_theme["sharePercent"], 66.7)

    def test_comment_can_register_as_both_question_and_request(self):
        summary = summarize_comments([
            {"text": "Could you make a beginner recipe next?"},
        ])
        counts = {signal["category"]: signal["count"] for signal in summary["signals"]}
        self.assertEqual(counts["requests"], 1)
        self.assertEqual(counts["questions"], 1)

    def test_timestamp_mentions_are_deduplicated_per_comment_and_sorted(self):
        summary = summarize_comments([
            {"text": "The explanation at 1:23 was useful; see 1:23 again."},
            {"text": "Could you revisit 1:23 and 1:02:30?"},
        ])
        mentions = {item["timestamp"]: item for item in summary["timestampMentions"]}
        self.assertEqual(mentions["1:23"]["commentCount"], 2)
        self.assertEqual(mentions["1:23"]["seconds"], 83)
        self.assertEqual(mentions["1:02:30"]["seconds"], 3750)
        self.assertEqual(len(mentions["1:23"]["examples"]), 2)


if __name__ == "__main__":
    unittest.main()
