import unittest
from unittest.mock import patch

from youtube_api import get_channel, parse_channel_lookup


class YouTubeApiTests(unittest.TestCase):
    def test_search_results_url_uses_its_search_term(self):
        self.assertEqual(
            parse_channel_lookup(
                "https://www.youtube.com/results?search_query=mymotortalks"
            ),
            ("search", "mymotortalks"),
        )

    @patch("youtube_api._get")
    def test_channel_search_prefers_matching_title(self, get):
        get.side_effect = [
            {"items": [
                {
                    "id": {"channelId": "wrong-id"},
                    "snippet": {"title": "Administrative Results"},
                },
                {
                    "id": {"channelId": "right-id"},
                    "snippet": {"title": "MyMotorTalks"},
                },
            ]},
            {"items": [{
                "id": "right-id",
                "snippet": {"title": "MyMotorTalks"},
                "statistics": {},
                "contentDetails": {},
                "topicDetails": {},
            }]},
        ]

        channel = get_channel("api-key", "mymotortalks", "search")

        self.assertEqual(channel["channelId"], "right-id")
        self.assertEqual(channel["url"], "https://www.youtube.com/channel/right-id")


if __name__ == "__main__":
    unittest.main()
