# Aadishi16

## Library program

Run the interactive library manager with Python 3:

```sh
python3 1/library.py
```

To run the website, start the local server:

```sh
python3 1/web_app.py
```

Then open http://127.0.0.1:8000 in your browser. The website and command-line
program use the same `1/library.json` file.

Use the menu to store a book with its title, author, and description; search
by title, author, or description; remove a book by ID; or list all books. The
book details are displayed in aligned, numbered tables. After storing a book,
you can choose to display the full library. The program saves its books in
`1/library.json` so they remain available the next time it runs.

Run the tests with:

```sh
python3 -m unittest discover -s 1 -p 'test_*.py'
```