from neermithran.calibration import dry_cutoff_distance, soil_percent, tank_percent


def test_soil_percent_inverse_sensor():
    assert soil_percent(1023, dry_raw=1023, wet_raw=300) == 0
    assert soil_percent(300, dry_raw=1023, wet_raw=300) == 100
    assert soil_percent(661, dry_raw=1023, wet_raw=300) == 50.1


def test_soil_percent_clamps_and_handles_missing():
    assert soil_percent(200, 1023, 300) == 100
    assert soil_percent(None, 1023, 300) is None
    assert soil_percent(500, 500, 500) is None


def test_tank_percent():
    assert tank_percent(30, height_cm=30) == 0
    assert tank_percent(5, height_cm=30, offset_cm=5) == 100
    assert tank_percent(17.5, height_cm=30, offset_cm=5) == 50
    assert tank_percent(10, height_cm=None) is None


def test_dry_cutoff_distance():
    assert dry_cutoff_distance(30, 5, 10) == 27
    assert dry_cutoff_distance(None, 0, 10) == 0
    assert dry_cutoff_distance(30, 0, 0) == 0
