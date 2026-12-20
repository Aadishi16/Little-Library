# Aadishi16

## Deployments

- **Vercel (production):** [Open Little Library](https://little-library-kohl.vercel.app)

## Screenshots

![Little Library Home page](Authentication.png)
![Little Library Entry page](Page1.png)
![Little Library Google Search page](google_search.png)

## Library program

## Set up cloud storage and Google integrations

Create a Supabase project, then run [`supabase/schema.sql`](./supabase/schema.sql)
in its SQL Editor to create the shared `books` table. Copy the project URL (or
REST API URL ending in `/rest/v1`) and a **Secret key** from Supabase Settings
→ API Keys. The secret key bypasses row-level security, so it must stay on the
server and must never be committed or sent to the browser.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export SUPABASE_URL="https://your-project.supabase.co"
export SUPABASE_SECRET_KEY="sb_secret_..."
export GOOGLE_CLIENT_ID="your-web-oauth-client-id"
export GOOGLE_BOOKS_API_KEY="your-restricted-books-api-key"
```

Create a Web application OAuth client in Google Cloud and add
`http://127.0.0.1:8000` as an authorized JavaScript origin. Enable the Google
Books API and create an API key restricted to that API. Keep all credentials
in environment variables; do not commit them.

## Run the project

Start the website. The launcher asks for any missing settings and hides
secret-key input; values are kept only in the running process:

```sh
python run_local.py
```

Then open http://127.0.0.1:8000 in your browser. The website and command-line
program both use the same Supabase `books` table.

To start the server non-interactively, set the environment variables first and
run `python 1/web_app.py`.

## Deploy from GitHub with Render

The root [`render.yaml`](./render.yaml) configures a Render web service. In
Render, choose **New → Blueprint**, connect
[`Aadishi16/Little-Library`](https://github.com/Aadishi16/Little-Library), and
select the `main` branch. During setup, enter `SUPABASE_URL`,
`SUPABASE_SECRET_KEY`, `GOOGLE_CLIENT_ID`, and `GOOGLE_BOOKS_API_KEY` as
private environment values in Render; never commit them. Render assigns a
public `onrender.com` URL after the service deploys.

After deployment, add the Render URL (without a path) to the authorized
JavaScript origins for the Google OAuth client in Google Cloud. If this is
the first Supabase setup, run `supabase/schema.sql` in the project's SQL
Editor before using the website.

## Deploy with Vercel

The root [`vercel.json`](./vercel.json) routes requests through the Python
function in [`api/index.py`](./api/index.py), which reuses the existing website
handler. In Vercel, import this GitHub repository, use the repository root as
the project root, and select **Other** as the framework preset. Add
`SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `GOOGLE_CLIENT_ID`, and
`GOOGLE_BOOKS_API_KEY` as environment variables for the deployments you want
to use. Keep the Supabase secret and Google Books API key private; do not
commit them.

After the first deployment, add its Vercel origin (for example,
`https://your-project.vercel.app`, without a path) to the authorized JavaScript
origins for the Google OAuth client in Google Cloud. If this is the first
Supabase setup, run `supabase/schema.sql` in the project's SQL Editor before
using the website.

Run the interactive command-line manager after setting the same environment
variables:

```sh
python 1/library.py
```

Google sign-in is required for the website, and all signed-in Google accounts
share the same library and can edit its books. The Supabase secret key is used
only by the backend and local CLI; Google ID tokens are not stored in Supabase.

Use **Check on Google** on a book to compare its ISBN or title and author with
Google Books metadata. Google Books preview and download links are shown only
when Google provides them. A catalog match cannot prove that a physical copy
is genuine.

Use the menu to store a book with its title, author, optional ISBN, and
description; search by title, author, ISBN, or description; remove a book by ID;
or list all books. Book details are displayed in aligned, numbered tables.
After storing a book, you can choose to display the full library. Book records
are saved in Supabase so they persist across computers and server restarts.

Run the tests with:

```sh
python3 -m unittest discover -s 1 -p 'test_*.py'
```