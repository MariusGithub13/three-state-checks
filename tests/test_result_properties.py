"""Property-based tests for threestate/result.py using Hypothesis.

Covers R2 (partial run is never OK) and R4 (combine precedence).
"""

from __future__ import annotations

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from threestate.result import Item, Result, State, combine

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

states = st.sampled_from(list(State))

non_ok_states = st.sampled_from([State.PROBLEM, State.COULD_NOT_VERIFY])


def result_strategy(*, force_state: State | None = None):
    """Build a valid Result for the given state (or any state)."""

    def make(state, examined, total, reason):
        # Adjust counts to avoid invalid combos.
        if state is State.OK:
            # examined must equal total for OK; clamp examined to total.
            examined = total
        else:
            # Allow examined <= total; partial is fine for non-OK.
            if examined > total:
                examined, total = total, examined  # swap so examined <= total

        # Build with safe defaults; reason is not used for OK.
        try:
            return Result(
                state=state,
                examined=examined,
                total=total,
                reason="" if state is State.OK else (reason or "generated"),
            )
        except ValueError:
            assume(False)  # discard this example

    state_st = st.just(force_state) if force_state is not None else states
    return st.builds(
        make,
        state=state_st,
        examined=st.integers(min_value=0, max_value=50),
        total=st.integers(min_value=0, max_value=50),
        reason=st.text(min_size=1, max_size=40),
    )


ok_result = result_strategy(force_state=State.OK)
problem_result = result_strategy(force_state=State.PROBLEM)
cnv_result = result_strategy(force_state=State.COULD_NOT_VERIFY)

results_list = st.lists(
    result_strategy(),
    min_size=1,
    max_size=10,
)


# ---------------------------------------------------------------------------
# R2: a partial run can never be OK
# ---------------------------------------------------------------------------

class TestR2Properties:
    @given(
        examined=st.integers(min_value=0, max_value=100),
        total=st.integers(min_value=1, max_value=100),
    )
    def test_partial_ok_always_raises(self, examined, total):
        """For any examined < total, building an OK Result must raise."""
        assume(examined < total)
        with pytest.raises(ValueError):
            Result(state=State.OK, examined=examined, total=total)

    @given(
        total=st.integers(min_value=0, max_value=100),
    )
    def test_full_coverage_ok_never_raises(self, total):
        """For examined == total, building an OK Result must succeed."""
        r = Result(state=State.OK, examined=total, total=total)
        assert r.state is State.OK

    @given(results=results_list)
    def test_combine_partial_never_ok(self, results):
        """If any input has examined < total, the combined result is not OK."""
        has_partial = any(r.examined < r.total for r in results)
        combined = combine(results)
        if has_partial:
            assert combined.state is not State.OK

    @given(
        examined=st.integers(min_value=0, max_value=50),
        total=st.integers(min_value=0, max_value=50),
        reason=st.text(min_size=1, max_size=40),
    )
    def test_non_ok_states_allow_partial(self, examined, total, reason):
        """PROBLEM and COULD_NOT_VERIFY accept examined < total."""
        assume(examined <= total)
        for state in (State.PROBLEM, State.COULD_NOT_VERIFY):
            r = Result(state=state, examined=examined, total=total, reason=reason)
            assert r.state is state


# ---------------------------------------------------------------------------
# R4: combine precedence
# ---------------------------------------------------------------------------

class TestR4Properties:
    @given(problems=st.lists(problem_result, min_size=1, max_size=5),
           others=st.lists(result_strategy(), min_size=0, max_size=5))
    def test_problem_always_wins(self, problems, others):
        """If any result is PROBLEM, combine must return PROBLEM."""
        combined = combine(problems + others)
        assert combined.state is State.PROBLEM

    @given(cnvs=st.lists(cnv_result, min_size=1, max_size=5),
           oks=st.lists(ok_result, min_size=0, max_size=5))
    def test_cnv_beats_ok(self, cnvs, oks):
        """If there are COULD_NOT_VERIFY results but no PROBLEM, result is COULD_NOT_VERIFY."""
        combined = combine(cnvs + oks)
        assert combined.state is State.COULD_NOT_VERIFY

    @given(oks=st.lists(ok_result, min_size=1, max_size=10))
    def test_all_ok_gives_ok(self, oks):
        """If every result is OK, combine returns OK."""
        combined = combine(oks)
        assert combined.state is State.OK

    @given(results=results_list)
    def test_counts_are_summed(self, results):
        """Combined examined and total equal the sum of parts."""
        combined = combine(results)
        assert combined.examined == sum(r.examined for r in results)
        assert combined.total == sum(r.total for r in results)

    @given(results=results_list)
    def test_findings_all_present(self, results):
        """Every finding from every part appears in the combined result."""
        combined = combine(results)
        all_finding_ids = {i.id for r in results for i in r.findings}
        combined_finding_ids = {i.id for i in combined.findings}
        assert all_finding_ids == combined_finding_ids

    @given(results=results_list)
    def test_unverified_all_present(self, results):
        """Every unverified item from every part appears in the combined result."""
        combined = combine(results)
        all_unverified_ids = {i.id for r in results for i in r.unverified}
        combined_unverified_ids = {i.id for i in combined.unverified}
        assert all_unverified_ids == combined_unverified_ids

    @given(results=results_list)
    def test_combined_state_is_one_of_three(self, results):
        """The combined state is always one of the three valid states."""
        combined = combine(results)
        assert combined.state in (State.OK, State.PROBLEM, State.COULD_NOT_VERIFY)

    @given(r=result_strategy())
    def test_combine_single_identity(self, r):
        """Combining a single result gives back a result with the same state and counts."""
        combined = combine([r])
        assert combined.state is r.state
        assert combined.examined == r.examined
        assert combined.total == r.total

    @given(results=results_list)
    def test_non_ok_combined_has_reason(self, results):
        """A combined result that is not OK always has a non-empty reason."""
        combined = combine(results)
        if combined.state is not State.OK:
            assert combined.reason != ""

    @given(oks=st.lists(ok_result, min_size=1, max_size=10))
    def test_ok_combined_has_empty_reason(self, oks):
        """A combined OK result always has an empty reason."""
        combined = combine(oks)
        assert combined.reason == ""
