# three-state-checks demo

A small web page that lets anyone run linkcheck and pdfcheck without installing anything.

## Run with Docker

```
docker build -t three-state-checks-demo -f demo/Dockerfile .
docker run --rm -p 8080:8080 three-state-checks-demo
```

Then open http://localhost:8080 in a browser.

## Run directly

```
pip install -r requirements.txt
python -m demo.server
```

## What it does

- **Check links**: paste up to 10 URLs (http/https only). The server checks each one using linkcheck and shows a three-state result.
- **Search a PDF**: upload a PDF (max 5 MB) and enter a search term. The file is deleted immediately after the check.

## Safety

- Private, loopback, link-local, multicast, and cloud metadata addresses are blocked (SSRF guard).
- Rate limit: 20 runs per IP per hour.
- No uploaded files are kept or logged.

## Environment variables

**`DEMO_TRUSTED_PROXIES`**

Comma-separated list of IP addresses or CIDR ranges whose `X-Forwarded-For` header is trusted. When a request arrives from a trusted peer, the client IP is taken from the last entry in `X-Forwarded-For` (the address the proxy received the request from). When the peer is not trusted, `X-Forwarded-For` is ignored and the direct connection address is used instead.

Default: `127.0.0.1`.

Example for a local proxy on 10.0.0.1 and a /24 subnet of load balancers:

```
DEMO_TRUSTED_PROXIES=127.0.0.1,10.0.0.1,10.1.2.0/24
```

**`DEMO_BLOCKED_IPS`**

Comma-separated list of extra IP addresses or CIDR ranges that the SSRF guard refuses in addition to the built-in private ranges. Use this to list the public IP addresses of the server itself, so the demo cannot be used to probe the host.

Default: empty (no extra blocked addresses).

Example:

```
DEMO_BLOCKED_IPS=203.0.113.5,203.0.113.0/24
```

**`DEMO_SELF_HOSTS`**

Comma-separated list of hostnames that the server treats as its own public address (D14). Two things happen when this is set.

First, any request whose `Host` header matches a listed hostname gets a 200 response for every path, including nonsense paths. This lets the link checker's control probe work correctly on the demo's own address: the control probe returns 200, so the host is correctly classified as "answers 200 to nonsense", and the result is COULD NOT VERIFY rather than OK.

Second, the link checker bypasses DNS for URLs whose hostname is in the list and connects directly to `127.0.0.1` on the server's own port over plain HTTP, keeping the original Host header. This avoids the problem where the server's own public IP is blocked by `DEMO_BLOCKED_IPS`.

A URL that uses a listed hostname but a different port is refused immediately.

The "fill example links" button uses `https://<first entry>/any-page` as the example URL instead of the `/always-200/` route when this variable is set.

Default: empty (self-host bypass disabled).

Example for a server reachable as `demo.example.com`:

```
DEMO_SELF_HOSTS=demo.example.com
DEMO_BLOCKED_IPS=203.0.113.5
```

## Ports

The server listens on `0.0.0.0:8080` by default.
