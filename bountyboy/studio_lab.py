"""Second disposable theme client. No audit, persistence or external traffic."""
from http.server import ThreadingHTTPServer
import json

from .theme_lab import Handler, ORIGIN, PAGE, CASES

STUDIO = {
    "/studio/ink": "header",
    "/studio/clay": "plain",
    "/studio/linen": "field",
    "/studio/sage": "plain",
}
HOME = PAGE.replace(json.dumps(list(CASES)), json.dumps(list(STUDIO))).replace(
    "Theme control lab", "Studio colours").replace("five controls", "four swatches")


class Studio(Handler):
    def do_GET(self):
        if self.headers.get("Host") != ORIGIN[7:]:
            return self.send_error(403)
        if self.path == "/":
            return self.reply(HOME)
        mode = STUDIO.get(self.path)
        if not mode:
            return self.send_error(404)
        self.reply({"lab_token": "sample"} if mode == "field" else {},
                   f"bb_theme=example; Path={self.path}; SameSite=Lax; HttpOnly",
                   token_header="sample" if mode == "header" else None)

    def do_POST(self):
        mode = STUDIO.get(self.path)
        if not mode:
            return self.send_error(404)
        if (self.headers.get("Host") != ORIGIN[7:] or self.headers.get("Origin") != ORIGIN
                or self.headers.get("Content-Type") != "application/json"
                or "bb_theme=example" not in self.headers.get("Cookie", "").split("; ")):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 256:
                raise ValueError
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict) or body.get("theme") != "dark":
                raise ValueError
        except ValueError:
            return self.send_error(400)
        if ((mode == "header" and self.headers.get("X-CSRF-Token") != "sample")
                or (mode == "field" and body.get("lab_token") != "sample")):
            return self.send_error(403)
        self.reply({"theme": body["theme"]})


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 39182), Studio) as server:
        server.serve_forever()
