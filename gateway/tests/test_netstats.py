from neermithran.netstats import LinkStats


def feed(stats, seqs, start=1000.0, node="N01"):
    for i, seq in enumerate(seqs):
        stats.on_frame(node, seq, 50, "serial:COM7", start + i)


def view(stats, now=2000.0):
    return {v["node_id"]: v for v in stats.view(now)}["N01"]


def test_counts_gaps_as_missed_frames():
    stats = LinkStats()
    feed(stats, [10, 11, 12, 15, 16])  # 13 and 14 never arrived
    v = view(stats)
    assert (v["received"], v["missed"]) == (5, 2)
    assert v["delivery_pct"] == round(5 / 7 * 100, 2)
    assert v["avg_frame_bytes"] == 50


def test_duplicates_are_not_counted_twice():
    stats = LinkStats()
    feed(stats, [1, 2, 2, 3])
    v = view(stats)
    assert (v["received"], v["missed"], v["duplicates"]) == (3, 0, 1)


def test_counter_wrap_is_not_loss():
    stats = LinkStats()
    feed(stats, [65534, 65535, 0, 1])
    assert view(stats)["missed"] == 0


def test_restart_is_not_loss():
    stats = LinkStats()
    feed(stats, [500, 501, 0, 1])  # node rebooted: counter starts again
    v = view(stats)
    assert (v["missed"], v["restarts"], v["delivery_pct"]) == (0, 1, 100.0)


def test_late_frame_is_not_loss():
    stats = LinkStats()
    feed(stats, [1, 3, 2, 4])  # 2 arrives after 3
    v = view(stats)
    assert (v["received"], v["missed"], v["restarts"], v["hour_missed"]) == (4, 0, 0, 0)


def test_last_hour_window():
    stats = LinkStats()
    feed(stats, [1, 5], start=0.0)            # 3 missed, long ago
    feed(stats, [6, 7, 8], start=5000.0)      # perfect, recently
    v = view(stats, now=5010.0)
    assert v["missed"] == 3
    assert (v["hour_received"], v["hour_missed"], v["hour_delivery_pct"]) == (3, 0, 100.0)


def test_command_outcomes_and_confirm_time():
    stats = LinkStats()
    stats.on_command("N01", 1, "confirmed", 0.12)
    stats.on_command("N01", 2, "confirmed", 1.7)
    stats.on_command("N01", 1, "rejected", 0.10)
    stats.on_command("N01", 3, "failed", 4.5)
    v = view(stats)
    assert (v["commands"], v["confirmed"], v["rejected"], v["failed"], v["retries"]) == (4, 2, 1, 1, 3)
    assert v["confirm_ms_median"] == 120.0
    assert v["confirm_ms_max"] == 1700.0


def test_reset():
    stats = LinkStats()
    feed(stats, [1, 2])
    stats.reset()
    assert stats.view(2000.0) == [] and stats.since is None
