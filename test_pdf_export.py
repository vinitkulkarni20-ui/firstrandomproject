import unittest

from pdf_export import build_pdf_report


def _insights():
    return {
        "sampled_comment_count": 2,
        "takeaways": ["Requests repeatedly mention repair costs."],
        "signals": [{
            "category": "requests",
            "comment_count": 1,
            "share_of_sample_percent": 50.0,
            "examples": ["Could you explain the flat rate?"],
        }],
        "recurring_themes": [{
            "theme": "flat rate",
            "commentCount": 1,
            "sharePercent": 50.0,
            "examples": ["Could you explain the flat rate?"],
        }],
        "praise_themes": [],
        "concern_themes": [],
        "request_themes": [],
        "question_themes": [],
    }


class PdfExportTests(unittest.TestCase):
    def test_build_pdf_report_returns_a_valid_pdf_document(self):
        channel = {
            "title": "Cars & Repairs 日本語 🚗",
            "url": "https://www.youtube.com/channel/example",
            "subscriber_count": 1000,
            "recent_uploads_last_30_days": {
                "totalVideos": 1,
                "standardVideos": 1,
                "shortFormVideos": 0,
                "averageStandardDurationSeconds": 600,
            },
            "comment_insights": _insights(),
            "videos": [],
        }

        report = build_pdf_report({
            "your_channel": channel,
            "peers": [],
            "combined_peer_comment_insights": _insights(),
        })

        self.assertTrue(report.startswith(b"%PDF-"))
        self.assertTrue(report.rstrip().endswith(b"%%EOF"))


if __name__ == "__main__":
    unittest.main()
