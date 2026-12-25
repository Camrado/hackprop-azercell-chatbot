"""Run the organizer kit's service.py (unchanged) as a cloud practice service: same Store and
Handler, but bound to 0.0.0.0:$PORT so Railway can route to it. Practice routes enabled."""
import os
import sys
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import service  # copied next to this file at image build time (kit file, not modified)


class PublicServer(service.Server):
    def __init__(self, store, port, practice=True):  # same attributes as service.Server, other bind
        self.store, self.practice = store, practice
        ThreadingHTTPServer.__init__(self, ("0.0.0.0", port), service.Handler)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8765"))
    db = os.environ.get("PRACTICE_DB", "/data/practice.sqlite3" if os.path.isdir("/data") else "practice.sqlite3")
    srv = PublicServer(service.Store(db), port, practice=True)
    print(f"PRACTICE http://0.0.0.0:{port} {db}", flush=True)
    srv.serve_forever()
