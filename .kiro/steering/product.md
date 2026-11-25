---
inclusion: always
---
# Product: three-state-checks

A small open-source starter for writing checks that can end in exactly three ways:

- OK: the check ran over the whole surface and found nothing wrong.
- PROBLEM: the check ran and found something wrong. It names what and where.
- COULD NOT VERIFY: the check did not run over the whole surface (timeout, error, partial read, a host that answers the same to every request). It never counts as OK.

The point of the project: a check that could not run must never read as a pass. "I found nothing" and "there is nothing" are different statements, and the code keeps them apart.

Two applications are built on the starter, each in its own folder:
1. `apps/linkcheck`: checks a list of URLs. Before trusting any answer from a host, it requests a deliberate nonsense path on the same host. A host that answers 200 to nonsense proves nothing, so its 200s become COULD NOT VERIFY.
2. `apps/pdfcheck`: searches a PDF for a term. It counts pages and the pages that actually yielded text. If any page yielded no text (a scan), a "not found" is COULD NOT VERIFY, never PROBLEM-free OK.
