# linkcheck

A link checker built on the three-state core. Every check ends in exactly one of three ways:

- **OK** - every URL was reachable on a trustworthy host.
- **PROBLEM** - one or more URLs returned a 4xx or 5xx on a trustworthy host.
- **COULD NOT VERIFY** - one or more URLs could not be checked (the host answers 200 to nonsense, the connection failed, timed out, or too many redirects).

A result of "COULD NOT VERIFY" is never a pass.

## Usage

```
python -m apps.linkcheck URLS.txt
```

`URLS.txt` contains one URL per line. Blank lines and lines starting with `#` are ignored.

## How it works

Before trusting any answer from a host, the checker sends a request to a random nonsense path on the same host (at least 24 characters, once per host per run). A host that answers 2xx to nonsense proves nothing, so its 2xx responses become COULD NOT VERIFY instead of OK.

- If the control probe returns 404 or 410: host is trustworthy. A 2xx real response is OK; a 4xx or 5xx is PROBLEM.
- If the control probe returns 2xx: host is untrustworthy. Every URL on that host is COULD NOT VERIFY.
- If the control probe fails (timeout, DNS, TLS): verdict is COULD NOT VERIFY.

The checker follows up to 5 redirects and waits at least 0.5 seconds between requests to the same host.

Exit codes: `0` = OK, `1` = PROBLEM, `2` = COULD NOT VERIFY.

## Example runs

### OK - all links reachable (exit 0)

```
examined 1 of 1

VERDICT: OK
```

### PROBLEM - one broken link (exit 1)

```
examined 2 of 2

problems found:
  - http://127.0.0.1:43411/missing (HTTP 404)

VERDICT: PROBLEM - HTTP 404
```

### COULD NOT VERIFY - host answers 200 to nonsense (exit 2)

```
examined 0 of 2

could not verify:
  - http://127.0.0.1:34731/page1 (host answers 200 to nonsense)
  - http://127.0.0.1:34731/page2 (host answers 200 to nonsense)

VERDICT: COULD NOT VERIFY - host answers 200 to nonsense; host answers 200 to nonsense
```

### COULD NOT VERIFY - connection failure (exit 2)

```
examined 1 of 2

could not verify:
  - http://127.0.0.1:39027/path (control probe inconclusive)

VERDICT: COULD NOT VERIFY - control probe inconclusive
```

## Running the tests

```
.venv/bin/python -m pytest apps/linkcheck/tests/ -v
```

Tests use only local servers started inside the test module. No requests are made to any real internet host.
