import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from library import Library, ask_to_display_all_books, format_books_table


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.data_file = Path(self.temp_dir.name) / "library.json"
        self.library = Library(self.data_file)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_add_and_search_books_case_insensitively(self):
        book = self.library.add_book(
            "  Dune  ", "Frank Herbert", "  Desert planet  ", "9780441172719"
        )

        self.assertEqual(
            book,
            {
                "id": 1,
                "title": "Dune",
                "author": "Frank Herbert",
                "description": "Desert planet",
                "isbn": "9780441172719",
            },
        )
        self.assertEqual(self.library.search_books("HERB"), [book])
        self.assertEqual(self.library.search_books("dUnE"), [book])
        self.assertEqual(self.library.search_books("planet"), [book])
        self.assertEqual(self.library.search_books("9780441172719"), [book])

    def test_old_book_records_load_with_an_empty_description(self):
        self.data_file.write_text(
            json.dumps([{"id": 1, "title": "Dune", "author": "Frank Herbert"}])
        )

        reopened = Library(self.data_file)

        self.assertEqual(reopened.books[0]["description"], "")
        self.assertEqual(reopened.books[0]["isbn"], "")
        self.assertEqual(reopened.search_books("Dune"), reopened.books)

    def test_books_persist_when_library_is_reopened(self):
        self.library.add_book("Dune", "Frank Herbert")

        reopened = Library(self.data_file)

        self.assertEqual(reopened.books[0]["title"], "Dune")

    def test_remove_book_persists_and_reports_missing_ids(self):
        book = self.library.add_book("Dune", "Frank Herbert")

        self.assertTrue(self.library.remove_book(book["id"]))
        self.assertFalse(self.library.remove_book(book["id"]))
        self.assertEqual(json.loads(self.data_file.read_text()), [])

    def test_add_book_requires_title_and_author(self):
        with self.assertRaises(ValueError):
            self.library.add_book("  ", "Frank Herbert")

    def test_book_table_is_indented_aligned_and_numbered(self):
        books = [
            {
                "id": 7,
                "title": "Dune",
                "author": "Frank Herbert",
                "description": "Desert planet",
            },
            {
                "id": 12,
                "title": "A longer title",
                "author": "A. Writer",
                "isbn": "9780000000000",
                "description": "",
            },
        ]

        table = format_books_table(books)
        rows = [line for line in table.splitlines() if "|" in line]
        separator_positions = [
            tuple(index for index, character in enumerate(line) if character == "|")
            for line in rows
        ]

        self.assertIn("Description", table)
        self.assertTrue(all(line.startswith("  ") for line in table.splitlines()))
        self.assertTrue(rows[1].startswith("  | 1 "))
        self.assertTrue(rows[2].startswith("  | 2 "))
        self.assertTrue(
            all(positions == separator_positions[0] for positions in separator_positions)
        )
        self.assertIn("(none)", table)
        self.assertIn("9780000000000", table)

    def test_prompt_displays_table_when_user_accepts(self):
        books = [{"id": 1, "title": "Dune", "author": "Frank Herbert", "description": "Sci-fi"}]
        output = io.StringIO()

        with patch("builtins.input", return_value="yes") as mock_input:
            with redirect_stdout(output):
                ask_to_display_all_books(books)

        mock_input.assert_called_once_with("Would you like to see all the books? (y/n): ")
        self.assertIn("Frank Herbert", output.getvalue())


if __name__ == "__main__":
    unittest.main()
