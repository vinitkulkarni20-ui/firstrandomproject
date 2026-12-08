import unittest

from analysis import peer_match, rank_video_sets, summarize_comments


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


if __name__ == "__main__":
    unittest.main()
