from datetime import date

import numpy as np
import pandas as pd
import pytest

from chartbook_deck import changes
from chartbook_deck.changes import Baseline, baseline, mark_reviewed, rank, revisions, save_snapshot, takeaway
from chartbook_deck.sources import Result

TODAY = date(2026, 12, 26)


def monthly(values, end="2026-11-01"):
    return pd.Series([float(v) for v in values], index=pd.date_range(end=end, periods=len(values), freq="MS"))


def results(**series):
    return {k: Result(s, "M", TODAY) for k, s in series.items()}


def wobble(size, n=140, seed=1):
    return monthly(100 + np.random.default_rng(seed).normal(0, size, n))


def base_of(now, cut="2026-08-01"):
    return Baseline({k: s[:cut] for k, s in now.items()}, date(2026, 9, 1), False)


def test_refreshing_does_not_move_the_baseline(tmp_path):
    def save(day, last):
        d = date.fromisoformat(day)
        return save_snapshot(results(A=monthly([1, 2, last])), tmp_path, d)
    save("2026-10-01", 3)
    assert mark_reviewed(tmp_path) == date(2026, 10, 1)
    save("2026-12-25", 4), save("2026-12-26", 5)
    b = baseline(tmp_path, results(A=monthly([1, 2, 5])), TODAY)
    assert b.asof == date(2026, 10, 1) and not b.first_run and b.values["A"].iloc[-1] == 3


def test_refreshing_on_the_review_day_does_not_change_what_was_reviewed(tmp_path):
    save_snapshot(results(A=monthly([1, 2])), tmp_path, TODAY)
    mark_reviewed(tmp_path)
    save_snapshot(results(A=monthly([1, 9])), tmp_path, TODAY)
    assert baseline(tmp_path, results(A=monthly([1, 9])), TODAY).values["A"].iloc[-1] == 2


def test_marking_without_a_snapshot_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        mark_reviewed(tmp_path)


def test_first_run_uses_data_from_three_months_ago(tmp_path):
    b = baseline(tmp_path, results(A=monthly(range(24)), B=monthly(range(30), "2026-12-01")), TODAY)
    assert b.first_run and set(b.values) == {"A", "B"}
    assert all(s.index[-1] <= pd.Timestamp("2026-09-26") for s in b.values.values())


def test_unreviewed_snapshots_still_count_as_first_run(tmp_path):
    save_snapshot(results(A=monthly([1, 2])), tmp_path, TODAY)
    assert baseline(tmp_path, results(A=monthly(range(24))), TODAY).first_run


def test_snapshot_skips_failed_sources_and_tables(tmp_path):
    got = {**results(A=monthly([1, 2])), "DOWN": Result(None, error="x"), "CURVE": Result(pd.DataFrame({"10 Yr": [1.0]}, index=[pd.Timestamp("2026-12-24")]), "D")}
    save_snapshot(got, tmp_path, TODAY)
    mark_reviewed(tmp_path)
    assert set(baseline(tmp_path, got, TODAY).values) == {"A"}


def test_ranking_is_relative_to_normal_moves():
    calm, jumpy = wobble(0.1), wobble(100, seed=2)
    calm.iloc[-1], jumpy.iloc[-1] = calm["2026-08-01"] + 1, jumpy["2026-08-01"] + 50
    now = dict(jumpy=jumpy, calm=calm)
    moves = rank(now, base_of(now))
    assert [m.id for m in moves] == ["calm", "jumpy"]
    assert (moves[0].before, moves[0].after) == (calm["2026-08-01"], calm.iloc[-1]) and moves[0].score > moves[1].score


def test_covid_excluded_from_normal():
    plain = wobble(1)
    plain.iloc[-1] = plain["2026-08-01"] + 3
    spike = plain.copy()
    spike["2020-04":"2021-06"] += 500
    score = lambda s: rank(dict(x=s), base_of(dict(x=s)))[0].score
    assert score(spike) == pytest.approx(score(plain))


def test_revision_is_listed_not_ranked():
    now = wobble(1)
    old = now.copy()
    old["2026-05-01"] += 2
    b = Baseline(dict(x=old), date(2026, 12, 1), False)
    assert rank(dict(x=now), b) == []
    [r] = revisions(dict(x=now), b)
    assert (r.id, r.date, r.before, r.after) == ("x", date(2026, 5, 1), old["2026-05-01"], now["2026-05-01"])


def test_first_run_has_no_revisions():
    now = dict(x=wobble(1))
    assert revisions(now, base_of(now)) == []


def test_no_new_data_is_not_a_move():
    same = dict(x=wobble(1))
    assert rank(same, Baseline(same, TODAY, False)) == []


def test_flat_history_and_new_series_do_not_break_ranking():
    flat = monthly([5] * 100)
    now = dict(flat=flat, new=wobble(1))
    assert rank(now, Baseline(dict(flat=flat[:"2026-08-01"]), TODAY, False)) == []


def test_only_the_largest_are_listed():
    now = {f"s{i}": wobble(1, seed=i) for i in range(12)}
    assert len(rank(now, base_of(now))) == 8


# takeaways

T = "Core PCE inflation is {last}%, {move}"
rising, flat = monthly([3.0] * 10 + [3.05, 3.2, 3.42]), monthly([3.41] * 10 + [3.3, 3.2, 3.44])


def test_takeaway_direction_words():
    assert takeaway(T, rising, "M") == "Core PCE inflation is 3.4%, up 0.4 points in three months"
    assert takeaway(T, -rising + 10, "M") == "Core PCE inflation is 6.6%, down 0.4 points in three months"
    assert takeaway(T, flat, "M") == "Core PCE inflation is 3.4%, unchanged in three months"


def test_change_agrees_with_the_rounded_values_shown():
    s = monthly([3.0] * 9 + [3.04, 3.1, 3.2, 3.36])  # 3.0 to 3.4 as shown, though 0.32 unrounded
    assert "up 0.4 points" in takeaway(T, s, "M")


def test_change_over_a_gap_is_left_out_not_invented():
    s = monthly([3.0] * 9 + [np.nan, 3.1, 3.2, 3.4])
    assert takeaway(T, s, "M") == "Core PCE inflation is 3.4%"


def test_takeaway_can_name_lines_and_spans():
    lines = {"U-3": (monthly([4.4] * 12 + [4.0]), "M", ",.1f"), "U-6": (monthly([8.0] * 12 + [7.5]), "M", ",.1f")}
    assert takeaway("Unemployment is {last}%, {move:1y}. U-6 is {U-6.last}%", lines) == \
        "Unemployment is 4.0%, down 0.4 points in a year. U-6 is 7.5%"


def test_takeaway_words():
    s = lambda *v: monthly([1] * 10 + list(v))
    assert takeaway("Payrolls {rose} by {size},000", s(5, -6), "M", ",.0f") == "Payrolls fell by 6,000"
    assert takeaway("Orders {pct:1y}", monthly([100] * 12 + [103.2]), "M") == "Orders up 3.2% in a year"
    assert takeaway("Trade {added} {size} points", s(-3.1), "M") == "Trade subtracted 3.1 points"
    assert takeaway("In {when}", s(1), "M") == "In November 2026"
    assert takeaway("In {when}", pd.Series(range(5), index=pd.date_range("2025-07-01", periods=5, freq="QS")), "Q") == "In the third quarter"


def test_takeaway_comparisons():
    lines = {"Wages": (monthly([3.6]), "M", ",.1f"), "CPI": (monthly([3.64]), "M", ",.1f")}
    assert takeaway("{last}% is {vs:3} 3 and {vs:CPI} CPI", lines) == "3.6% is above 3 and level with CPI"
    assert takeaway("{vs:4}", lines) == "below"


def test_minus_sign_is_typographic():
    assert takeaway("{last}", monthly([1, -2]), "M") == "\u22122.0"


def test_unknown_field_names_the_template():
    with pytest.raises(ValueError, match="nonsense"):
        takeaway("{nonsense}", rising, "M")


def test_first_run_counts_a_period_only_once_it_has_ended(tmp_path):
    # by September 26 neither September nor the third quarter was over, so neither can have been seen
    q = pd.Series([1.0, 2, 3], index=pd.to_datetime(["2026-01-01", "2026-04-01", "2026-07-01"]))
    d = pd.Series([1.0, 2], index=pd.to_datetime(["2026-09-25", "2026-10-01"]))
    b = baseline(tmp_path, dict(Q=Result(q, "Q", TODAY), M=Result(monthly(range(24)), "M", TODAY), D=Result(d, "D", TODAY)), TODAY)
    assert [str(b.values[k].index[-1].date()) for k in "QMD"] == ["2026-04-01", "2026-08-01", "2026-09-25"]


def test_quarterly_series_are_still_ranked_after_a_long_gap():
    q = pd.Series(100 + np.random.default_rng(1).normal(0, 1, 60), index=pd.date_range(end="2026-07-01", periods=60, freq="QS"))
    assert rank(dict(q=q), Baseline(dict(q=q[:"2025-01-01"]), date(2025, 6, 1), False))


def test_unnamed_fields_mean_the_main_line_or_nothing():
    lines = {"U-6": (monthly([7.5]), "M", ",.1f")}
    with pytest.raises(ValueError, match="last"):
        takeaway("Unemployment is {last}%", lines, first="U-3")


def test_clauses_that_cannot_be_filled_are_dropped():
    lines = {"A": (monthly([1.0]), "M", ",.1f")}
    assert changes.sentence("Growth is {G.last}%; inflation is {A.last}%; jobs {J.last}", lines) == "Inflation is 1.0%"
    assert changes.sentence("Growth is {G.last}%", lines) is None


def test_points_are_added_to_growth_and_subtracted_from_it():
    say = lambda v: changes.takeaway("{added} {size} points {to} growth", pd.Series([v], index=[pd.Timestamp("2026-07-01")]), "Q")
    assert say(0.4) == "added 0.4 points to growth" and say(-0.6) == "subtracted 0.6 points from growth"


def test_no_change_in_thousands_reads_as_zero():
    lines = {"All": (pd.Series([0.2], index=[pd.Timestamp("2026-07-01")]), "M", ",.0f")}
    assert changes.sentence("Payrolls {All.rose} by {All.size},000", lines).endswith(" by 0")
