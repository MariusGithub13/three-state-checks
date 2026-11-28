"""Runner: execute a check function over a list of items with per-item timeout.

R3: an item that raises an exception, times out, or returns a response
indistinguishable from a nonsense control is recorded as COULD_NOT_VERIFY.
The overall result follows R4 precedence.
"""

from __future__ import annotations

import threading
from typing import Callable, Iterable, TypeVar

from threestate.result import Item, Result, State, combine

T = TypeVar("T")

# Default per-item timeout in seconds.
DEFAULT_TIMEOUT: float = 10.0


def _call_with_timeout(
    fn: Callable[[T], Item],
    arg: T,
    timeout: float,
) -> Item:
    """Call fn(arg) on a daemon thread, returning an Item.

    If the call exceeds *timeout* seconds or raises, return a
    COULD_NOT_VERIFY Item instead.  The daemon thread is not joined after
    a timeout, so a hung fn (e.g. blocking on I/O or sleep) will not
    prevent the calling process from exiting.
    """
    result_holder: list[Item] = []
    exc_holder: list[BaseException] = []

    def _target() -> None:
        try:
            result_holder.append(fn(arg))
        except Exception as exc:  # noqa: BLE001
            exc_holder.append(exc)

    t = threading.Thread(target=_target, daemon=True)
    t.start()
    t.join(timeout=timeout)

    if t.is_alive():
        # Thread is still running: timed out.
        return Item(
            id=str(arg),
            state=State.COULD_NOT_VERIFY,
            detail="timed out",
        )
    if exc_holder:
        return Item(
            id=str(arg),
            state=State.COULD_NOT_VERIFY,
            detail=f"exception: {exc_holder[0]}",
        )
    return result_holder[0]


def run(
    items: Iterable[T],
    check_fn: Callable[[T], Item],
    timeout: float = DEFAULT_TIMEOUT,
) -> Result:
    """Run check_fn on every item and return a combined Result.

    Parameters
    ----------
    items:
        The items to check. Must be finite; consumed once.
    check_fn:
        A callable that takes one item and returns an Item. If it raises
        any exception or exceeds *timeout* seconds, the item is recorded
        as COULD_NOT_VERIFY.
    timeout:
        Maximum seconds allowed per item. Must be > 0.

    Returns
    -------
    Result
        Combined result following R4 precedence.

    Raises
    ------
    ValueError
        If the items sequence is empty or timeout is not positive.
    """
    if timeout <= 0:
        raise ValueError(f"timeout must be > 0, got {timeout!r}.")

    item_list = list(items)
    if not item_list:
        raise ValueError("items must not be empty.")

    total = len(item_list)
    part_results: list[Result] = []

    for raw_item in item_list:
        checked = _call_with_timeout(check_fn, raw_item, timeout)

        if checked.state is State.OK:
            part_results.append(
                Result(state=State.OK, examined=1, total=1)
            )
        elif checked.state is State.PROBLEM:
            part_results.append(
                Result(
                    state=State.PROBLEM,
                    examined=1,
                    total=1,
                    findings=[checked],
                    reason=checked.detail or "problem found",
                )
            )
        else:  # COULD_NOT_VERIFY
            part_results.append(
                Result(
                    state=State.COULD_NOT_VERIFY,
                    examined=0,
                    total=1,
                    unverified=[checked],
                    reason=checked.detail or "could not verify",
                )
            )

    combined = combine(part_results)
    assert combined.total == total
    return combined
