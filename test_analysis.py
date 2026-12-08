import unittest

from analysis import (
    comment_takeaways,
    peer_match,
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

    def test_comment_takeaways_state_the_strongest_pattern_plainly(self):
        summary = summarize_comments([
            {"text": "Could you make a beginner recipe next?"},
            {"text": "Please make a beginner recipe with lentils."},
            {"text": "Why use red lentils instead of green lentils?"},
        ])
        takeaways = comment_takeaways(summary)
        self.assertIn("strongest detectable signal is requests", takeaways[0])
        self.assertTrue(any("beginner recipe" in takeaway for takeaway in takeaways))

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
