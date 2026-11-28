# Tasks: demo/

- [x] 1. `guard.py` with tests: loopback, 10/8, 172.16/12, 192.168/16, 169.254.169.254, ::1, fc00::/7, fe80::/10, a hostname resolving to a private address, and a public address that is allowed (mock `getaddrinfo`; no real DNS in tests).
- [x] 2. Optional guard hook in `apps/linkcheck` applied before the first request, each redirect hop and the control; tests that a redirect to a private address is refused as COULD NOT VERIFY; existing linkcheck tests stay green.
- [x] 3. `limits.py` rate limiter with tests (21st run in an hour gets 429; window slides).
- [x] 4. `server.py` with routes D1, D3, D5, D6, D8 and tests using a local server instance: link form limits, PDF size and magic-bytes checks, temp file deleted after the run, `/always-200/*`, samples served, HTML escaping of output.
- [x] 5. Property-based test (hypothesis): for any submitted text, the server never returns OK for a run where at least one line was refused or not reached.
- [x] 6. `Dockerfile`, `demo/README.md`; build passes `python -m pytest -q` for the whole repo.
- [x] 7. D11 + D12: pin the connection to the checked address in the guarded fetch path (HTTP and HTTPS, Host header and SNI kept, certificate still verified against the hostname); refuse IPv4-mapped forbidden IPv6, 100.64.0.0/10 and `DEMO_BLOCKED_IPS`. Tests with mocked getaddrinfo returning a public address on the check and a private one afterwards: the connection must still go to the public address (or be refused), never to the private one. CLI behaviour without a guard stays unchanged.
- [x] 8. D13: `DEMO_TRUSTED_PROXIES` with tests (trusted peer + header = header's last entry; untrusted peer + header = peer address; default 127.0.0.1); document both env variables (`DEMO_TRUSTED_PROXIES`, `DEMO_BLOCKED_IPS`) in demo/README.md.
