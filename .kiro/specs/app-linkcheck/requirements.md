# Requirements: apps/linkcheck

Built on the three-state core (`threestate/`). It shares all counting, precedence and verdict logic with the core and adds only what is specific to links.

## L1. Input
WHEN given a file with one URL per line THE SYSTEM SHALL check every non-empty, non-comment line, and SHALL set `total` to the number of those lines.

## L2. One nonsense control per host
BEFORE trusting any answer from a host THE SYSTEM SHALL request one deliberate nonsense path on that host (random, at least 24 characters), once per host per run, and SHALL cache the outcome.

## L3. A host that answers the same to everything proves nothing
IF the control answers 2xx, or answers with the same status and body length (within 2 percent) as the real URL, THEN THE SYSTEM SHALL record every 2xx from that host as COULD_NOT_VERIFY, with the reason "host answers 200 to nonsense".

## L4. Trusted host
IF the control answers 404 or 410 THEN THE SYSTEM SHALL trust that host: a 2xx is OK for the item, a 4xx or 5xx is a PROBLEM finding naming the URL and the status.

## L5. Failures to read
WHEN a request times out, fails DNS, fails TLS or raises any error THE SYSTEM SHALL record the item as unverified (core R3), never as OK and never as a broken link.

## L6. Redirects
THE SYSTEM SHALL follow at most 5 redirects and SHALL report the final URL beside the original in any finding.

## L7. Output and exit
THE SYSTEM SHALL use the core report: `examined N of M`, the unverified list, one verdict line, exit 0, 1 or 2.

## L8. Polite
THE SYSTEM SHALL wait at least 0.5 seconds between requests to the same host and SHALL send a User-Agent naming the project.
