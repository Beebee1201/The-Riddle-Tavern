"""Local-only server for the standalone visual demo. No game services are started."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Timer
from urllib.parse import urlsplit
import argparse
import webbrowser

ROOT = Path(__file__).resolve().parents[1]

class DemoHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if urlsplit(self.path).path == "/credits.csv":
            data = (ROOT / "assets" / "SELECTED-CREDITS.csv").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        super().do_GET()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8082)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    handler = partial(DemoHandler, directory=str(ROOT / "web"))
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    except OSError as exc:
        raise SystemExit(f"Cannot start demo on port {args.port}: {exc}. Try --port 8083.") from exc
    url = f"http://127.0.0.1:{args.port}/demos/index.html"
    print(f"Pixel style demo: {url}\nPress Ctrl+C to stop.", flush=True)
    if not args.no_browser:
        Timer(0.5, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__ == "__main__":
    main()
