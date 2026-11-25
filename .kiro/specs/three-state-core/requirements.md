# Requirements: three-state core

## R1. Three states, never two
WHEN a check finishes THE SYSTEM SHALL return exactly one of OK, PROBLEM, COULD_NOT_VERIFY.

## R2. Partial is never OK
IF `examined` is less than `total` THEN THE SYSTEM SHALL refuse to build an OK result and SHALL raise an error naming both numbers.

## R3. A failure to read is not an empty result
WHEN reading an item raises an error, times out, or returns a response that cannot be told apart from a nonsense control THE SYSTEM SHALL record that item as unverified, and the overall result SHALL be COULD_NOT_VERIFY unless a PROBLEM was found.

## R4. Precedence
WHEN results are combined THE SYSTEM SHALL rank PROBLEM above COULD_NOT_VERIFY above OK, and SHALL keep the counts and findings of every part.

## R5. Honest output
THE SYSTEM SHALL print `examined N of M`, the list of unverified items, and one final verdict line, and SHALL exit 0, 1 or 2 to match the verdict.

## R6. Reusable
THE SYSTEM SHALL let a new check be written as one function that yields per-item outcomes, so the two apps share all counting and verdict logic.
