import getpass
import os
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "1"))


def prompt_for_environment_variable(name, prompt, secret=False):
    if os.environ.get(name, "").strip():
        return

    value = getpass.getpass(prompt) if secret else input(prompt)
    if value.strip():
        os.environ[name] = value.strip()


def main():
    prompt_for_environment_variable("SUPABASE_URL", "Supabase project URL: ")
    prompt_for_environment_variable(
        "SUPABASE_SECRET_KEY",
        "Supabase secret key (input hidden): ",
        secret=True,
    )
    prompt_for_environment_variable("GOOGLE_CLIENT_ID", "Google web client ID: ")
    prompt_for_environment_variable(
        "GOOGLE_BOOKS_API_KEY",
        "Google Books API key (input hidden; optional): ",
        secret=True,
    )

    from web_app import main as start_web_app

    start_web_app()


if __name__ == "__main__":
    main()
