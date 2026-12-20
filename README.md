# Aadishi16

## Library program

Run the interactive library manager with Python 3:

```sh
python3 1/library.py
```

To run the website, start the local server:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export GOOGLE_CLIENT_ID="your-web-oauth-client-id"
export GOOGLE_BOOKS_API_KEY="your-restricted-books-api-key"
python 1/web_app.py
```

Then open http://127.0.0.1:8000 in your browser. The website and command-line
program use the same `1/library.json` file.

Create a Web application OAuth client in Google Cloud and add
`http://127.0.0.1:8000` as an authorized JavaScript origin. Enable the Google
Books API and create an API key restricted to that API. Keep both values in
environment variables; do not commit them. Google sign-in is required for the
website, and all signed-in Google accounts share the same library and can edit
its books.

Use **Check on Google** on a book to compare its ISBN or title and author with
Google Books metadata. Google Books preview and download links are shown only
when Google provides them. A catalog match cannot prove that a physical copy
is genuine.

Use the menu to store a book with its title, author, optional ISBN, and
description; search by title, author, ISBN, or description; remove a book by ID;
or list all books. Book details are displayed in aligned, numbered tables.
After storing a book, you can choose to display the full library. The program
saves its books in `1/library.json` so they remain available the next time it
runs.

Run the tests with:

```sh
python3 -m unittest discover -s 1 -p 'test_*.py'
```