# Design: demo/

- `demo/server.py`: `ThreadingHTTPServer` on `0.0.0.0:8080`. Routes: `GET /`, `POST /links`, `POST /pdf`, `GET /always-200/*`, `GET /samples/text.pdf`, `GET /samples/scanned.pdf`, `GET /healthz`. Unknown paths 404.
- `demo/guard.py`: `check_url_allowed(url) -> str | None` (returns the refusal reason or None) using `socket.getaddrinfo` + `ipaddress` properties. The link app gets the guard injected so it is applied before the first request, before each redirect hop and before the nonsense control. Prefer adding a small, optional hook parameter to `apps/linkcheck` (default: no guard, behaviour unchanged for the CLI) over patching sockets globally.
- `demo/limits.py`: in-memory sliding window rate limiter per IP (D7).
- Running the apps: call their Python functions in-process and capture the core report text and exit code; do not shell out.
- HTML is a string template in `server.py` with all output HTML-escaped.
