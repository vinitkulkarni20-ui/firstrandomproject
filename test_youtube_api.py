import unittest
from unittest.mock import patch

from youtube_api import (
    YouTubeApiError,
    get_channel,
    parse_channel_lookup,
    selected_videos,
    suggest_peers,
)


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

    @patch("youtube_api._get")
    def test_suggest_peers_keeps_best_available_channel_below_preferred_score(self, get):
        get.side_effect = [
            {"items": [{"id": {"channelId": "small-channel"}}]},
            {"items": [{
                "id": "small-channel",
                "snippet": {
                    "title": "Space Channel",
                    "description": "Astronomy updates",
                },
                "statistics": {"subscriberCount": "100"},
                "contentDetails": {},
                "topicDetails": {},
            }]},
            {"items": []},
        ]
        primary = {
            "channelId": "primary",
            "title": "Cooking",
            "description": "Recipes and meals",
            "subscriberCount": 1000000,
            "topicCategories": [],
        }

        peers = suggest_peers("api-key", primary)

        self.assertEqual(len(peers), 1)
        self.assertEqual(peers[0]["channelId"], "small-channel")
        self.assertLess(peers[0]["score"], 40)

    @patch("youtube_api.list_channel_videos")
    def test_absent_upload_playlist_is_reported_without_request(self, list_videos):
        videos, selected, status = selected_videos(
            "api-key", {"subscriberCount": 1000}
        )

        self.assertEqual(videos, [])
        self.assertEqual(selected, [])
        self.assertIn("uploads playlist", status)
        list_videos.assert_not_called()

    @patch("youtube_api.list_channel_videos")
    def test_missing_uploads_playlist_is_reported_without_stopping(self, list_videos):
        list_videos.side_effect = YouTubeApiError(
            404, "playlistNotFound", "Playlist could not be found."
        )

        videos, selected, status = selected_videos(
            "api-key",
            {"subscriberCount": 1000, "uploadsPlaylistId": "UUexample"},
        )

        self.assertEqual(videos, [])
        self.assertEqual(selected, [])
        self.assertIn("playlistNotFound", status)

    @patch("youtube_api.list_channel_videos")
    def test_selected_videos_still_raises_other_api_errors(self, list_videos):
        error = YouTubeApiError(403, "quotaExceeded", "Quota exceeded.")
        list_videos.side_effect = error

        with self.assertRaises(YouTubeApiError) as raised:
            selected_videos(
                "api-key",
                {"subscriberCount": 1000, "uploadsPlaylistId": "UUexample"},
            )

        self.assertIs(raised.exception, error)


if __name__ == "__main__":
    unittest.main()
