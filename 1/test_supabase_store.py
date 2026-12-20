import io
import json
import os
import unittest
from unittest.mock import patch
from urllib.error import URLError

from supabase_store import (
    SupabaseConfigurationError,
    SupabaseLibrary,
    SupabaseStoreError,
)


class SupabaseLibraryTests(unittest.TestCase):
    def test_from_env_requires_project_url_and_secret_key(self):
        with patch.dict(
            os.environ,
            {"SUPABASE_URL": "", "SUPABASE_SECRET_KEY": ""},
        ):
            with self.assertRaises(SupabaseConfigurationError):
                SupabaseLibrary.from_env()

    def test_url_requires_https_outside_local_development(self):
        with self.assertRaises(SupabaseConfigurationError):
            SupabaseLibrary("http://project.supabase.co", "secret")

    def test_rest_api_root_url_uses_project_root_for_requests(self):
        response = io.BytesIO(b"[]")
        with patch("supabase_store.urlopen", return_value=response) as open_url:
            SupabaseLibrary(
                "https://example.supabase.co/rest/v1/",
                "sb_secret_test",
            )

        request = open_url.call_args.args[0]
        self.assertTrue(
            request.full_url.startswith("https://example.supabase.co/rest/v1/books?")
        )

    def test_refresh_add_search_and_remove_use_supabase_rest(self):
        existing = {
            "id": 3,
            "title": "Dune",
            "author": "Frank Herbert",
            "description": "Desert planet",
            "isbn": "978-0-441-17271-9",
        }
        added = {
            "id": 4,
            "title": "Foundation",
            "author": "Isaac Asimov",
            "description": "",
            "isbn": "",
        }
        responses = [
            io.BytesIO(json.dumps([existing]).encode("utf-8")),
            io.BytesIO(json.dumps([added]).encode("utf-8")),
            io.BytesIO(json.dumps([{"id": 4}]).encode("utf-8")),
        ]
        with patch("supabase_store.urlopen", side_effect=responses) as open_url:
            library = SupabaseLibrary("https://example.supabase.co", "sb_secret_test")
            self.assertEqual(library.search_books("9780441172719"), [existing])

            self.assertEqual(
                library.add_book(" Foundation ", " Isaac Asimov "),
                added,
            )
            self.assertTrue(library.remove_book(4))

        get_request = open_url.call_args_list[0].args[0]
        post_request = open_url.call_args_list[1].args[0]
        delete_request = open_url.call_args_list[2].args[0]
        self.assertEqual(get_request.get_method(), "GET")
        self.assertEqual(get_request.get_header("Apikey"), "sb_secret_test")
        self.assertEqual(post_request.get_method(), "POST")
        self.assertEqual(
            json.loads(post_request.data),
            {
                "title": "Foundation",
                "author": "Isaac Asimov",
                "description": "",
                "isbn": "",
            },
        )
        self.assertEqual(delete_request.get_method(), "DELETE")
        self.assertIn("id=eq.4", delete_request.full_url)

    def test_supabase_http_errors_are_reported_without_response_body(self):
        with patch("supabase_store.urlopen", side_effect=URLError("network down")):
            with self.assertRaises(SupabaseStoreError) as error:
                SupabaseLibrary("https://example.supabase.co", "secret")

        self.assertIn("connect to Supabase", str(error.exception))


if __name__ == "__main__":
    unittest.main()
