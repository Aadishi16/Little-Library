from functools import lru_cache
from pathlib import Path
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "1"))

from supabase_store import SupabaseLibrary
from web_app import LibraryRequestHandler, _restore_vercel_request_path


@lru_cache(maxsize=1)
def _get_library():
    return SupabaseLibrary.from_env()


class handler(LibraryRequestHandler):
    def __init__(self, request, client_address, server):
        server.library = _get_library()
        super().__init__(request, client_address, server)

    def do_GET(self):
        self.path = _restore_vercel_request_path(self.path)
        super().do_GET()

    def do_POST(self):
        self.path = _restore_vercel_request_path(self.path)
        super().do_POST()

    def do_DELETE(self):
        self.path = _restore_vercel_request_path(self.path)
        super().do_DELETE()
