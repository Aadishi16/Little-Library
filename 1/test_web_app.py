import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from library import Library
from web_app import create_server


class LibraryWebsiteTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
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
        self.temp_dir.cleanup()

    def test_homepage_is_served(self):
        with urlopen(self.base_url) as response:
            page = response.read().decode("utf-8")

        self.assertEqual(response.status, 200)
        self.assertIn("Little Library", page)
        self.assertIn("Add to library", page)

    def test_add_search_and_remove_book_through_api(self):
        request = Request(
            f"{self.base_url}/api/books",
            data=json.dumps(
                {
                    "title": "Dune",
                    "author": "Frank Herbert",
                    "description": "A desert planet",
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request) as response:
            book = json.load(response)
            self.assertEqual(response.status, 201)

        with urlopen(f"{self.base_url}/api/books?q=desert") as response:
            self.assertEqual(json.load(response), [book])

        with urlopen(Request(f"{self.base_url}/api/books/{book['id']}", method="DELETE")) as response:
            self.assertEqual(json.load(response), {"removed": book["id"]})

        with urlopen(f"{self.base_url}/api/books") as response:
            self.assertEqual(json.load(response), [])

    def test_api_rejects_missing_required_book_fields(self):
        request = Request(
            f"{self.base_url}/api/books",
            data=json.dumps({"title": "Dune", "author": "  "}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        with self.assertRaises(HTTPError) as error:
            urlopen(request)

        self.assertEqual(error.exception.code, 400)
        with error.exception as response:
            self.assertEqual(json.load(response)["error"], "Title and author are required.")


if __name__ == "__main__":
    unittest.main()
