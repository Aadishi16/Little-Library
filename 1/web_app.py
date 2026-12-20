import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from library import Library


WEB_PAGE = Path(__file__).with_name("web") / "index.html"
MAX_REQUEST_BYTES = 1_000_000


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
        elif request.path == "/api/books":
            query = parse_qs(request.query).get("q", [""])[0]
            books = self.server.library.books if not query else self.server.library.search_books(query)
            self._send_json(200, books)
        else:
            self._send_json(404, {"error": "Not found."})

    def do_POST(self):
        if urlsplit(self.path).path != "/api/books":
            self._send_json(404, {"error": "Not found."})
            return

        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"error": "Invalid Content-Length."})
            return
        if content_length <= 0:
            self._send_json(400, {"error": "A JSON request body is required."})
            return
        if content_length > MAX_REQUEST_BYTES:
            self._send_json(413, {"error": "Request body is too large."})
            return

        try:
            payload = json.loads(self.rfile.read(content_length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send_json(400, {"error": "Request body must be valid JSON."})
            return
        if not isinstance(payload, dict):
            self._send_json(400, {"error": "Request body must be a JSON object."})
            return

        title = payload.get("title")
        author = payload.get("author")
        description = payload.get("description", "")
        if not all(isinstance(value, str) for value in (title, author, description)):
            self._send_json(400, {"error": "Title, author, and description must be text."})
            return

        try:
            book = self.server.library.add_book(title, author, description)
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
            return

        self._send_json(201, book)

    def do_DELETE(self):
        request_path = urlsplit(self.path).path
        prefix = "/api/books/"
        if not request_path.startswith(prefix):
            self._send_json(404, {"error": "Not found."})
            return

        try:
            book_id = int(request_path[len(prefix):])
        except ValueError:
            self._send_json(400, {"error": "Book ID must be a number."})
            return
        if book_id <= 0:
            self._send_json(400, {"error": "Book ID must be positive."})
            return
        if not self.server.library.remove_book(book_id):
            self._send_json(404, {"error": f"No book found with ID {book_id}."})
            return

        self._send_json(200, {"removed": book_id})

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


def create_server(port=8000, library=None):
    return LibraryHTTPServer(
        ("127.0.0.1", port),
        library if library is not None else Library(),
    )


def main():
    server = create_server()
    print("Library website running at http://127.0.0.1:8000")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nLibrary website stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
