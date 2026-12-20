import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


TABLE = "books"
MAX_RESPONSE_BYTES = 2_000_000


class SupabaseStoreError(Exception):
    status = 502


class SupabaseConfigurationError(SupabaseStoreError):
    status = 503


class SupabaseLibrary:
    def __init__(self, project_url, secret_key):
        project_url = project_url.strip().rstrip("/")
        secret_key = secret_key.strip()
        try:
            parsed = urlsplit(project_url)
            hostname = parsed.hostname or ""
        except ValueError as error:
            raise SupabaseConfigurationError("SUPABASE_URL is invalid.") from error

        local_http = parsed.scheme == "http" and hostname in {
            "localhost",
            "127.0.0.1",
            "::1",
        }
        if (
            not parsed.netloc
            or parsed.path not in {"", "/rest/v1"}
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
            or (parsed.scheme != "https" and not local_http)
        ):
            raise SupabaseConfigurationError(
                "SUPABASE_URL must be an HTTPS project URL."
            )
        if not secret_key:
            raise SupabaseConfigurationError("SUPABASE_SECRET_KEY is required.")

        self.endpoint = f"{parsed.scheme}://{parsed.netloc}/rest/v1/{TABLE}"
        self.secret_key = secret_key
        self.books = self.refresh()

    @classmethod
    def from_env(cls):
        project_url = os.environ.get("SUPABASE_URL", "").strip()
        secret_key = os.environ.get("SUPABASE_SECRET_KEY", "").strip()
        if not project_url or not secret_key:
            raise SupabaseConfigurationError(
                "Set SUPABASE_URL and SUPABASE_SECRET_KEY before starting the library."
            )
        return cls(project_url, secret_key)

    def _request(self, method, query="", payload=None, prefer=None):
        url = self.endpoint
        if query:
            url = f"{url}?{query}"
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {
            "Accept": "application/json",
            "apikey": self.secret_key,
        }
        if data is not None:
            headers["Content-Type"] = "application/json"
        if prefer:
            headers["Prefer"] = prefer

        request = Request(url, data=data, headers=headers, method=method)
        try:
            with urlopen(request, timeout=15) as response:
                body = response.read(MAX_RESPONSE_BYTES + 1)
        except HTTPError as error:
            raise SupabaseStoreError(
                f"Supabase rejected the request (HTTP {error.code}). Check the project URL, key, and table permissions."
            ) from error
        except (OSError, TimeoutError, URLError) as error:
            raise SupabaseStoreError(
                "Could not connect to Supabase. Check the project URL and network."
            ) from error

        if len(body) > MAX_RESPONSE_BYTES:
            raise SupabaseStoreError("Supabase returned an oversized response.")
        if not body:
            return []
        try:
            return json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise SupabaseStoreError("Supabase returned invalid JSON.") from error

    @staticmethod
    def _book_from_row(row):
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("id"), int)
            or not isinstance(row.get("title"), str)
            or not isinstance(row.get("author"), str)
            or not isinstance(row.get("description", ""), str)
            or not isinstance(row.get("isbn", ""), str)
        ):
            raise SupabaseStoreError("Supabase returned an invalid book record.")
        return {
            "id": row["id"],
            "title": row["title"],
            "author": row["author"],
            "description": row.get("description", ""),
            "isbn": row.get("isbn", ""),
        }

    def refresh(self):
        rows = self._request(
            "GET",
            "select=id,title,author,description,isbn&order=id.asc",
        )
        if not isinstance(rows, list):
            raise SupabaseStoreError("Supabase returned an invalid books response.")
        self.books = [self._book_from_row(row) for row in rows]
        return self.books

    def add_book(self, title, author, description="", isbn=""):
        title = title.strip()
        author = author.strip()
        description = description.strip()
        isbn = isbn.strip()
        if not title or not author:
            raise ValueError("Title and author are required.")

        rows = self._request(
            "POST",
            payload={
                "title": title,
                "author": author,
                "description": description,
                "isbn": isbn,
            },
            prefer="return=representation",
        )
        if not isinstance(rows, list) or not rows:
            raise SupabaseStoreError("Supabase did not return the saved book.")
        book = self._book_from_row(rows[0])
        self.books.append(book)
        self.books.sort(key=lambda item: item["id"])
        return book

    def search_books(self, query):
        query = query.strip().casefold()
        if not query:
            return []
        isbn_query = "".join(character for character in query if character.isalnum())

        return [
            book
            for book in self.books
            if query in book["title"].casefold()
            or query in book["author"].casefold()
            or query in book["description"].casefold()
            or (
                isbn_query
                and isbn_query
                in "".join(
                    character
                    for character in book.get("isbn", "").casefold()
                    if character.isalnum()
                )
            )
        ]

    def remove_book(self, book_id):
        rows = self._request(
            "DELETE",
            f"id=eq.{book_id}&select=id",
            prefer="return=representation",
        )
        if not isinstance(rows, list):
            raise SupabaseStoreError("Supabase returned an invalid delete response.")
        if not any(
            isinstance(row, dict) and row.get("id") == book_id for row in rows
        ):
            return False
        self.books = [book for book in self.books if book["id"] != book_id]
        return True
