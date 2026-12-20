import json
import os
import re
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

from supabase_store import SupabaseLibrary, SupabaseStoreError


WEB_PAGE = Path(__file__).with_name("web") / "index.html"
GOOGLE_BOOKS_API = "https://www.googleapis.com/books/v1/volumes"
MAX_REQUEST_BYTES = 1_000_000


class GoogleBooksError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class GoogleVerificationUnavailable(Exception):
    pass


def verify_google_id_token(token, client_id):
    try:
        from google.auth.exceptions import GoogleAuthError
        from google.auth.transport.requests import Request as GoogleAuthRequest
        from google.oauth2 import id_token
    except ImportError as error:
        raise GoogleVerificationUnavailable(
            "Install the project requirements to enable Google sign-in."
        ) from error

    try:
        return id_token.verify_oauth2_token(token, GoogleAuthRequest(), client_id)
    except GoogleAuthError as error:
        raise GoogleVerificationUnavailable(
            "Google sign-in verification is temporarily unavailable."
        ) from error


def _normalize(value):
    if not isinstance(value, str):
        return ""
    return "".join(character for character in value.casefold() if character.isalnum())


def _restore_vercel_request_path(request_target):
    request = urlsplit(request_target)
    query = parse_qs(request.query, keep_blank_values=True)
    original_path = query.pop("__vercel_path", [None])[0]
    if (
        not isinstance(original_path, str)
        or not original_path.startswith("/")
        or original_path.startswith("//")
    ):
        return request_target

    forwarded_query = urlencode(query, doseq=True)
    return original_path + (f"?{forwarded_query}" if forwarded_query else "")


def _normalize_isbn(value):
    return re.sub(r"[^0-9Xx]", "", value).upper()


def _google_link(value):
    if not isinstance(value, str) or not value:
        return ""
    try:
        parsed = urlsplit(value)
    except ValueError:
        return ""
    host = parsed.hostname or ""
    trusted_host = (
        host in {"books.google.com", "play.google.com"}
        or host.endswith(".googleusercontent.com")
    )
    return (
        value
        if parsed.scheme == "https"
        and trusted_host
        and parsed.username is None
        and parsed.password is None
        else ""
    )


def _volume_summary(volume, requested_book):
    info = volume.get("volumeInfo")
    access = volume.get("accessInfo")
    if not isinstance(info, dict):
        info = {}
    if not isinstance(access, dict):
        access = {}

    raw_identifiers = info.get("industryIdentifiers", [])
    if not isinstance(raw_identifiers, list):
        raw_identifiers = []
    identifiers = [
        item
        for item in raw_identifiers
        if isinstance(item, dict)
        and isinstance(item.get("type"), str)
        and isinstance(item.get("identifier"), str)
    ]
    authors = info.get("authors")
    authors = (
        [author for author in authors if isinstance(author, str)]
        if isinstance(authors, list)
        else []
    )

    requested_isbn = _normalize_isbn(requested_book.get("isbn", ""))
    isbn_match = bool(requested_isbn) and any(
        _normalize_isbn(item["identifier"]) == requested_isbn
        for item in identifiers
    )
    title_match = _normalize(info.get("title", "")) == _normalize(
        requested_book["title"]
    )
    author_match = any(
        _normalize(author) == _normalize(requested_book["author"])
        for author in authors
    )

    def download_link(kind):
        resource = access.get(kind)
        if not isinstance(resource, dict) or resource.get("isAvailable") is not True:
            return ""
        return _google_link(resource.get("downloadLink"))

    preview_link = _google_link(access.get("webReaderLink")) or _google_link(
        info.get("previewLink")
    )
    info_link = _google_link(info.get("infoLink"))
    title = info.get("title")
    publisher = info.get("publisher")
    published_date = info.get("publishedDate")
    viewability = access.get("viewability")

    return {
        "title": title if isinstance(title, str) else "Untitled",
        "authors": authors,
        "publisher": publisher if isinstance(publisher, str) else "",
        "publishedDate": published_date if isinstance(published_date, str) else "",
        "identifiers": identifiers,
        "isbnMatch": isbn_match,
        "titleAuthorMatch": title_match and author_match,
        "viewability": viewability if isinstance(viewability, str) else "UNKNOWN",
        "previewLink": preview_link,
        "infoLink": info_link,
        "pdfDownloadLink": download_link("pdf"),
        "epubDownloadLink": download_link("epub"),
    }


def lookup_google_book(book):
    api_key = os.environ.get("GOOGLE_BOOKS_API_KEY", "").strip()
    if not api_key:
        raise GoogleBooksError(
            503, "Set GOOGLE_BOOKS_API_KEY to enable Google Books checks."
        )

    isbn = _normalize_isbn(book.get("isbn", ""))
    if isbn:
        query = f"isbn:{isbn}"
    else:
        query = f'intitle:{book["title"]} inauthor:{book["author"]}'

    url = f"{GOOGLE_BOOKS_API}?{urlencode({'q': query, 'maxResults': 5, 'key': api_key})}"
    request = Request(url, headers={"Accept": "application/json"})
    try:
        with urlopen(request, timeout=10) as response:
            response_body = response.read(2_000_001)
            if len(response_body) > 2_000_000:
                raise GoogleBooksError(502, "Google Books returned an oversized response.")
            payload = json.loads(response_body.decode("utf-8"))
    except HTTPError as error:
        raise GoogleBooksError(
            502, f"Google Books returned HTTP {error.code}."
        ) from error
    except (TimeoutError, URLError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise GoogleBooksError(502, "Google Books is temporarily unavailable.") from error

    items = payload.get("items", []) if isinstance(payload, dict) else []
    if not isinstance(items, list):
        items = []
    results = [
        _volume_summary(item, book)
        for item in items
        if isinstance(item, dict)
    ]

    if isbn:
        if any(result["isbnMatch"] for result in results):
            verification = {
                "status": "isbn_match",
                "message": "Google Books lists this ISBN. This checks catalog metadata, not the authenticity of a physical copy.",
            }
        elif results:
            verification = {
                "status": "isbn_not_matched",
                "message": "Google Books returned listings, but none contained the entered ISBN.",
            }
        else:
            verification = {
                "status": "no_match",
                "message": "Google Books found no listing for this ISBN.",
            }
    elif any(result["titleAuthorMatch"] for result in results):
        verification = {
            "status": "title_author_match",
            "message": "A Google Books listing matches the title and author. Add an ISBN for a stronger catalog check; this cannot authenticate a physical copy.",
        }
    elif results:
        verification = {
            "status": "possible_match",
            "message": "Possible Google Books listings found. Compare their details; no exact title-and-author match was found.",
        }
    else:
        verification = {
            "status": "no_match",
            "message": "Google Books found no matching listing.",
        }

    return {"verification": verification, "results": results}


class LibraryRequestHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        request = urlsplit(self.path)

        if request.path == "/":
            page = WEB_PAGE.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
        elif request.path == "/api/auth/config":
            self._send_json(
                200,
                {
                    "clientId": os.environ.get("GOOGLE_CLIENT_ID", "").strip(),
                    "booksApiConfigured": bool(
                        os.environ.get("GOOGLE_BOOKS_API_KEY", "").strip()
                    ),
                    "supabaseConfigured": bool(
                        os.environ.get("SUPABASE_URL", "").strip()
                        and os.environ.get("SUPABASE_SECRET_KEY", "").strip()
                    ),
                },
            )
        elif request.path == "/api/books":
            if self._authenticated_user() is None:
                return
            query = parse_qs(request.query).get("q", [""])[0]
            try:
                stored_books = self.server.library.refresh()
            except SupabaseStoreError as error:
                self._send_json(error.status, {"error": str(error)})
                return
            books = stored_books if not query else self.server.library.search_books(query)
            self._send_json(200, books)
        elif request.path.startswith("/api/books/") and request.path.endswith("/google"):
            if self._authenticated_user() is None:
                return
            raw_id = request.path[len("/api/books/") : -len("/google")].rstrip("/")
            try:
                book_id = int(raw_id)
            except ValueError:
                self._send_json(400, {"error": "Book ID must be a number."})
                return
            try:
                self.server.library.refresh()
            except SupabaseStoreError as error:
                self._send_json(error.status, {"error": str(error)})
                return
            book = next(
                (book for book in self.server.library.books if book["id"] == book_id),
                None,
            )
            if book is None:
                self._send_json(404, {"error": f"No book found with ID {book_id}."})
                return
            try:
                result = lookup_google_book(book)
            except GoogleBooksError as error:
                self._send_json(error.status, {"error": str(error)})
                return
            self._send_json(200, result)
        else:
            self._send_json(404, {"error": "Not found."})

    def do_POST(self):
        path = urlsplit(self.path).path
        if path == "/api/auth/google":
            payload = self._read_json_object()
            if payload is None:
                return
            credential = payload.get("credential")
            if not isinstance(credential, str) or not credential:
                self._send_json(400, {"error": "A Google sign-in credential is required."})
                return
            claims = self._verify_credential(credential)
            if claims is None:
                return
            self._send_json(
                200,
                {
                    "name": claims.get("name", ""),
                    "email": claims.get("email", ""),
                },
            )
            return

        if path != "/api/books":
            self._send_json(404, {"error": "Not found."})
            return
        if self._authenticated_user() is None:
            return

        payload = self._read_json_object()
        if payload is None:
            return
        title = payload.get("title")
        author = payload.get("author")
        description = payload.get("description", "")
        isbn = payload.get("isbn", "")
        if not all(
            isinstance(value, str)
            for value in (title, author, description, isbn)
        ):
            self._send_json(
                400,
                {"error": "Title, author, description, and ISBN must be text."},
            )
            return

        try:
            book = self.server.library.add_book(title, author, description, isbn)
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
            return
        except SupabaseStoreError as error:
            self._send_json(error.status, {"error": str(error)})
            return

        self._send_json(201, book)

    def do_DELETE(self):
        if self._authenticated_user() is None:
            return
        request_path = urlsplit(self.path).path
        prefix = "/api/books/"
        if not request_path.startswith(prefix):
            self._send_json(404, {"error": "Not found."})
            return

        try:
            book_id = int(request_path[len(prefix) :])
        except ValueError:
            self._send_json(400, {"error": "Book ID must be a number."})
            return
        if book_id <= 0:
            self._send_json(400, {"error": "Book ID must be positive."})
            return
        try:
            removed = self.server.library.remove_book(book_id)
        except SupabaseStoreError as error:
            self._send_json(error.status, {"error": str(error)})
            return
        if not removed:
            self._send_json(404, {"error": f"No book found with ID {book_id}."})
            return

        self._send_json(200, {"removed": book_id})

    def _read_json_object(self):
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"error": "Invalid Content-Length."})
            return None
        if content_length <= 0:
            self._send_json(400, {"error": "A JSON request body is required."})
            return None
        if content_length > MAX_REQUEST_BYTES:
            self._send_json(413, {"error": "Request body is too large."})
            return None

        try:
            payload = json.loads(self.rfile.read(content_length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send_json(400, {"error": "Request body must be valid JSON."})
            return None
        if not isinstance(payload, dict):
            self._send_json(400, {"error": "Request body must be a JSON object."})
            return None
        return payload

    def _verify_credential(self, credential):
        client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
        if not client_id:
            self._send_json(503, {"error": "Set GOOGLE_CLIENT_ID to enable Google sign-in."})
            return None
        try:
            claims = verify_google_id_token(credential, client_id)
        except ValueError:
            self._send_json(401, {"error": "Google sign-in credential is invalid or expired."})
            return None
        except GoogleVerificationUnavailable as error:
            self._send_json(503, {"error": str(error)})
            return None
        if not isinstance(claims, dict) or not isinstance(claims.get("sub"), str):
            self._send_json(401, {"error": "Google sign-in credential is invalid."})
            return None
        return claims

    def _authenticated_user(self):
        authorization = self.headers.get("Authorization", "")
        scheme, separator, credential = authorization.partition(" ")
        if scheme.casefold() != "bearer" or not separator or not credential:
            self._send_json(401, {"error": "Sign in with Google to continue."})
            return None
        return self._verify_credential(credential)

    def _send_json(self, status, data):
        response = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(response)))
        self.end_headers()
        self.wfile.write(response)


class LibraryHTTPServer(HTTPServer):
    def __init__(self, address, library):
        self.library = library
        super().__init__(address, LibraryRequestHandler)


def create_server(port=8000, library=None, host="127.0.0.1"):
    return LibraryHTTPServer(
        (host, port),
        library if library is not None else SupabaseLibrary.from_env(),
    )


def main():
    try:
        port = int(os.environ.get("PORT", "8000"))
    except ValueError as error:
        print("PORT must be a valid integer.")
        raise SystemExit(1) from error

    host = os.environ.get("HOST", "127.0.0.1").strip() or "127.0.0.1"
    try:
        server = create_server(port=port, host=host)
    except SupabaseStoreError as error:
        print(f"Supabase setup error: {error}")
        raise SystemExit(1) from error
    print(f"Library website listening on {host}:{server.server_port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nLibrary website stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
