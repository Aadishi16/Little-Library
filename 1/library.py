import json
from pathlib import Path


DATA_FILE = Path(__file__).with_name("library.json")


def format_books_table(books):
    headers = ("No.", "ID", "Title", "Author", "ISBN", "Description")
    rows = [
        (
            str(number),
            str(book["id"]),
            " ".join(book["title"].split()),
            " ".join(book["author"].split()),
            " ".join((book.get("isbn", "") or "(none)").split()),
            " ".join((book["description"] or "(none)").split()),
        )
        for number, book in enumerate(books, start=1)
    ]
    if not rows:
        return "  No books found."

    widths = [
        max(len(headers[index]), *(len(row[index]) for row in rows))
        for index in range(len(headers))
    ]

    def format_row(row):
        return "  | " + " | ".join(
            value.ljust(width) for value, width in zip(row, widths)
        ) + " |"

    separator = "  +" + "+".join("-" * (width + 2) for width in widths) + "+"
    return "\n".join(
        [separator, format_row(headers), separator]
        + [format_row(row) for row in rows]
        + [separator]
    )


def ask_to_display_all_books(books):
    while True:
        answer = input("Would you like to see all the books? (y/n): ").strip().casefold()
        if answer in {"y", "yes"}:
            print(format_books_table(books))
            return
        if answer in {"n", "no"}:
            return
        print("Please answer yes or no.")


class Library:
    def __init__(self, data_file=DATA_FILE):
        self.data_file = Path(data_file)
        self.books = self._load()

    def _load(self):
        if not self.data_file.exists():
            return []

        with self.data_file.open(encoding="utf-8") as file:
            data = json.load(file)

        if not isinstance(data, list):
            raise ValueError("Library data must be a list of books.")

        for book in data:
            if (
                not isinstance(book, dict)
                or not isinstance(book.get("id"), int)
                or not isinstance(book.get("title"), str)
                or not isinstance(book.get("author"), str)
                or not isinstance(book.get("description", ""), str)
                or not isinstance(book.get("isbn", ""), str)
            ):
                raise ValueError("Library data contains an invalid book record.")
            book.setdefault("description", "")
            book.setdefault("isbn", "")

        return data

    def _save(self):
        self.data_file.parent.mkdir(parents=True, exist_ok=True)
        with self.data_file.open("w", encoding="utf-8") as file:
            json.dump(self.books, file, indent=2)

    def refresh(self):
        self.books = self._load()
        return self.books

    def add_book(self, title, author, description="", isbn=""):
        title = title.strip()
        author = author.strip()
        description = description.strip()
        isbn = isbn.strip()
        if not title or not author:
            raise ValueError("Title and author are required.")

        book = {
            "id": max((book["id"] for book in self.books), default=0) + 1,
            "title": title,
            "author": author,
            "description": description,
            "isbn": isbn,
        }
        self.books.append(book)
        self._save()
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
        for index, book in enumerate(self.books):
            if book["id"] == book_id:
                del self.books[index]
                self._save()
                return True
        return False


def main():
    from supabase_store import SupabaseLibrary, SupabaseStoreError

    try:
        library = SupabaseLibrary.from_env()
    except SupabaseStoreError as error:
        print(f"Supabase setup error: {error}")
        raise SystemExit(1) from error

    while True:
        try:
            library.refresh()
        except SupabaseStoreError as error:
            print(f"Could not load books from Supabase: {error}")
            raise SystemExit(1) from error

        print("\nLibrary")
        print("1. Store a book")
        print("2. Search books")
        print("3. Remove a book")
        print("4. List all books")
        print("5. Exit")

        choice = input("Choose an option: ").strip()

        if choice == "1":
            title = input("Title: ")
            author = input("Author: ")
            isbn = input("ISBN (optional): ")
            description = input("Description: ")
            try:
                book = library.add_book(title, author, description, isbn)
            except (ValueError, SupabaseStoreError) as error:
                print(error)
            else:
                print(f"Stored book #{book['id']}: {book['title']} by {book['author']}")
                print(f"Description: {book['description'] or '(none)'}")
                ask_to_display_all_books(library.books)
        elif choice == "2":
            query = input("Search by title, author, or description: ")
            results = library.search_books(query)
            if results:
                print(format_books_table(results))
            else:
                print("No matching books found.")
        elif choice == "3":
            try:
                book_id = int(input("Book ID to remove: "))
            except ValueError:
                print("Enter a valid numeric book ID.")
                continue
            try:
                removed = library.remove_book(book_id)
            except SupabaseStoreError as error:
                print(f"Could not remove book from Supabase: {error}")
                continue
            if removed:
                print(f"Removed book #{book_id}.")
            else:
                print(f"No book found with ID #{book_id}.")
        elif choice == "4":
            if library.books:
                print(format_books_table(library.books))
            else:
                print("The library is empty.")
        elif choice == "5":
            print("Goodbye.")
            break
        else:
            print("Choose an option from 1 to 5.")


if __name__ == "__main__":
    main()
