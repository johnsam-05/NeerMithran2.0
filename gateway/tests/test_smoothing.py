from neermithran.smoothing import MedianFilter


def test_single_spike_is_removed():
    f = MedianFilter(window=5)
    out = [f.add("n", v) for v in [600, 610, 980, 605, 600]]
    assert out[-1] == 605
    assert max(out[2:]) <= 610  # the 980 spike never shows


def test_real_change_is_followed():
    f = MedianFilter(window=5)
    for v in [600] * 5:
        f.add("n", v)
    out = [f.add("n", 400) for _ in range(3)]
    assert out[-1] == 400  # follows within three readings


def test_short_dropouts_are_bridged_long_ones_are_not():
    f = MedianFilter(window=3)
    f.add("d", 20.0)
    f.add("d", 22.0)
    assert f.add("d", None) == 21.0
    assert f.add("d", None) == 21.0
    assert f.add("d", None) is None
    assert f.add("d", 30.0) == 30.0


def test_keys_are_independent():
    f = MedianFilter()
    f.add("a", 1)
    f.add("b", 100)
    assert f.current("a") == 1
    assert f.current("b") == 100
    assert f.current("c") is None


def test_default_window_follows_a_step_after_two_readings():
    f = MedianFilter()
    for _ in range(3):
        f.add("s", 1000)
    assert f.add("s", 400) == 1000  # one new reading could still be a spike
    assert f.add("s", 400) == 400   # two in a row is a real change
