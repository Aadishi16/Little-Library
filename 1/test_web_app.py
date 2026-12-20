import io
import json
import os
import tempfile
import threading
import unittest
from http.server import HTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from api.index import handler as VercelRequestHandler
from library import Library
from supabase_store import SupabaseStoreError
from web_app import (
    GoogleBooksError,
    _restore_vercel_request_path,
    create_server,
    lookup_google_book,
)


class LibraryWebsiteTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.env_patch = patch.dict(
            os.environ,
            {
                "GOOGLE_CLIENT_ID": "test-client-id",
                "GOOGLE_BOOKS_API_KEY": "test-books-key",
                "SUPABASE_URL": "",
                "SUPABASE_SECRET_KEY": "",
            },
        )
        self.env_patch.start()
        library = Library(Path(self.temp_dir.name) / "library.json")
        self.server = create_server(port=0, library=library)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.server.server_address
        self.base_url = f"http://{host}:{port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.env_patch.stop()
        self.temp_dir.cleanup()

    def request_json(self, path, method="GET", payload=None, token=None):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {}
        if data is not None:
            headers["Content-Type"] = "application/json"
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        request = Request(
            f"{self.base_url}{path}",
            data=data,
            headers=headers,
            method=method,
        )
        with urlopen(request) as response:
            return response.status, json.load(response)

    def test_vercel_rewrite_restores_path_and_preserves_query(self):
        self.assertEqual(
            _restore_vercel_request_path(
                "/api?__vercel_path=%2Fapi%2Fbooks&q=desert+planet"
            ),
            "/api/books?q=desert+planet",
        )
        self.assertEqual(
            _restore_vercel_request_path("/api?__vercel_path=%2F"),
            "/",
        )

    def test_vercel_handler_dispatches_rewritten_routes(self):
        server = HTTPServer(("127.0.0.1", 0), VercelRequestHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base_url = f"http://127.0.0.1:{server.server_port}"
        try:
            with patch("api.index._get_library", return_value=self.server.library):
                with urlopen(
                    f"{base_url}/api?__vercel_path=%2Fapi%2Fauth%2Fconfig"
                ) as response:
                    config = json.load(response)
                self.assertEqual(config["clientId"], "test-client-id")

                with urlopen(f"{base_url}/api?__vercel_path=%2F") as response:
                    page = response.read().decode("utf-8")
                self.assertIn("Sign in with Google", page)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_homepage_and_auth_configuration_are_served(self):
        with urlopen(self.base_url) as response:
            page = response.read().decode("utf-8")
        self.assertIn("Sign in with Google", page)
        self.assertIn("Check on Google", page)

        status, config = self.request_json("/api/auth/config")

        self.assertEqual(status, 200)
        self.assertEqual(
            config,
            {
                "clientId": "test-client-id",
                "booksApiConfigured": True,
                "supabaseConfigured": False,
            },
        )

    def test_book_api_requires_google_sign_in(self):
        with self.assertRaises(HTTPError) as error:
            urlopen(f"{self.base_url}/api/books")

        self.assertEqual(error.exception.code, 401)
        with error.exception as response:
            self.assertEqual(json.load(response)["error"], "Sign in with Google to continue.")

    def test_book_api_reports_supabase_read_errors(self):
        with patch("web_app.verify_google_id_token", return_value={"sub": "reader"}):
            with patch.object(
                self.server.library,
                "refresh",
                side_effect=SupabaseStoreError("Could not connect to Supabase."),
            ):
                with self.assertRaises(HTTPError) as error:
                    self.request_json("/api/books", token="valid-google-id-token")

        self.assertEqual(error.exception.code, 502)
        with error.exception as response:
            self.assertEqual(
                json.load(response)["error"],
                "Could not connect to Supabase.",
            )

    def test_login_then_add_search_and_remove_book(self):
        claims = {
            "sub": "google-user-id",
            "name": "Test Reader",
            "email": "reader@example.com",
        }
        with patch("web_app.verify_google_id_token", return_value=claims) as verify:
            status, user = self.request_json(
                "/api/auth/google",
                method="POST",
                payload={"credential": "valid-google-id-token"},
            )
            self.assertEqual(status, 200)
            self.assertEqual(user, {"name": "Test Reader", "email": "reader@example.com"})
            verify.assert_called_once_with("valid-google-id-token", "test-client-id")

            status, book = self.request_json(
                "/api/books",
                method="POST",
                payload={
                    "title": "Dune",
                    "author": "Frank Herbert",
                    "isbn": "978-0-441-17271-9",
                    "description": "A desert planet",
                },
                token="valid-google-id-token",
            )
            self.assertEqual(status, 201)
            self.assertEqual(book["isbn"], "978-0-441-17271-9")

            status, results = self.request_json(
                "/api/books?q=9780441172719",
                token="valid-google-id-token",
            )
            self.assertEqual(status, 200)
            self.assertEqual(results, [book])

            status, removed = self.request_json(
                f"/api/books/{book['id']}",
                method="DELETE",
                token="valid-google-id-token",
            )
            self.assertEqual(status, 200)
            self.assertEqual(removed, {"removed": book["id"]})

    def test_invalid_google_credential_is_rejected(self):
        with patch("web_app.verify_google_id_token", side_effect=ValueError):
            with self.assertRaises(HTTPError) as error:
                self.request_json(
                    "/api/auth/google",
                    method="POST",
                    payload={"credential": "invalid-token"},
                )

        self.assertEqual(error.exception.code, 401)
        error.exception.close()

    def test_google_sign_in_requires_a_client_id(self):
        with patch.dict(os.environ, {"GOOGLE_CLIENT_ID": ""}):
            with self.assertRaises(HTTPError) as error:
                self.request_json(
                    "/api/auth/google",
                    method="POST",
                    payload={"credential": "some-token"},
                )

        self.assertEqual(error.exception.code, 503)
        with error.exception as response:
            self.assertIn("GOOGLE_CLIENT_ID", json.load(response)["error"])

    def test_google_books_isbn_match_and_available_downloads(self):
        payload = {
            "items": [
                {
                    "volumeInfo": {
                        "title": "Dune",
                        "authors": ["Frank Herbert"],
                        "publisher": "Ace",
                        "industryIdentifiers": [
                            {"type": "ISBN_13", "identifier": "978-0-441-17271-9"}
                        ],
                        "previewLink": "https://books.google.com/books?id=dune",
                        "infoLink": "https://external.example/book",
                    },
                    "accessInfo": {
                        "viewability": "PARTIAL",
                        "webReaderLink": "https://books.google.com/books/reader?id=dune",
                        "pdf": {
                            "isAvailable": False,
                            "downloadLink": "https://books.google.com/books/download?id=dune",
                        },
                        "epub": {
                            "isAvailable": True,
                            "downloadLink": "https://books.google.com/books/download?id=dune&format=epub",
                        },
                    },
                }
            ]
        }
        response = io.BytesIO(json.dumps(payload).encode("utf-8"))
        with patch("web_app.urlopen", return_value=response) as open_url:
            result = lookup_google_book(
                {
                    "title": "Dune",
                    "author": "Frank Herbert",
                    "isbn": "978 0 441 17271 9",
                }
            )

        self.assertEqual(result["verification"]["status"], "isbn_match")
        self.assertIn("not the authenticity", result["verification"]["message"])
        self.assertEqual(result["results"][0]["infoLink"], "")
        self.assertTrue(
            result["results"][0]["previewLink"].startswith("https://books.google.com/")
        )
        self.assertEqual(result["results"][0]["pdfDownloadLink"], "")
        self.assertIn("format=epub", result["results"][0]["epubDownloadLink"])
        self.assertIn("isbn%3A9780441172719", open_url.call_args.args[0].full_url)

    def test_title_author_match_is_not_claimed_as_physical_authenticity(self):
        payload = {
            "items": [
                {
                    "volumeInfo": {
                        "title": "Dune",
                        "authors": ["Frank Herbert"],
                    }
                }
            ]
        }
        response = io.BytesIO(json.dumps(payload).encode("utf-8"))
        with patch("web_app.urlopen", return_value=response):
            result = lookup_google_book({"title": "Dune", "author": "Frank Herbert"})

        self.assertEqual(result["verification"]["status"], "title_author_match")
        self.assertIn("Add an ISBN", result["verification"]["message"])

    def test_google_books_check_requires_an_api_key(self):
        with patch.dict(os.environ, {"GOOGLE_BOOKS_API_KEY": ""}):
            with self.assertRaises(GoogleBooksError) as error:
                lookup_google_book({"title": "Dune", "author": "Frank Herbert"})

        self.assertEqual(error.exception.status, 503)

    def test_google_books_http_errors_include_upstream_status(self):
        response_error = HTTPError(
            "https://www.googleapis.com/books/v1/volumes",
            403,
            "Forbidden",
            {},
            None,
        )
        with patch("web_app.urlopen", side_effect=response_error):
            with self.assertRaises(GoogleBooksError) as error:
                lookup_google_book({"title": "Dune", "author": "Frank Herbert"})

        self.assertIn("HTTP 403", str(error.exception))


if __name__ == "__main__":
    unittest.main()
