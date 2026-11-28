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

## Ports

The server listens on `0.0.0.0:8080` by default.
