"""The counting and the verdict of tools/two_node_test.py."""

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "two_node_test_tool", Path(__file__).resolve().parents[1] / "tools" / "two_node_test.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


def count(*numbers):
    c = tool.Counter()
    for i, n in enumerate(numbers):
        c.add(n, float(i))
    return c.result([-50, -52])


GOOD = {"to both together": {"sent": 10, "ok": 10}}


def test_lost_messages_are_counted_by_their_number():
    r = count(5, 6, 8, 9, 12)
    assert (r["received"], r["missed"], r["missed_in_a_row"], r["signal_dbm"]) == (5, 3, 2, -51)
    assert count(65535, 0, 1)["missed"] == 0            # the number starts over at 65536


def test_good_result_passes():
    assert tool.verdict({"N01": count(*range(30)), "N02": count(*range(30))}, GOOD) == []


def test_each_kind_of_problem_is_named():
    bad = tool.verdict({"N01": count(), "N02": count(0, 1, 2, 8, 9), "W01": count(3000, 3001, 0, 1)},
                       {"to N02 alone": {"sent": 5, "ok": 4}})
    text = "\n".join(bad)
    assert "N01 was not heard" in text and "in a row" in text and "restarted 1" in text and "4 of 5" in text
