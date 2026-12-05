import pytest

from backend.telemetry.simulator import LensSimulator, PacketValidator, SimConfig


def stream(cfg, n):
    sim = LensSimulator(cfg)
    return [p.to_json() for p in (sim.step() for _ in range(n)) if p is not None]


def test_reproducible_with_seed():
    a = stream(SimConfig(seed=7), 50)
    b = stream(SimConfig(seed=7), 50)
    c = stream(SimConfig(seed=8), 50)
    assert a == b and a != c


def test_packets_marked_simulated_and_valid():
    v = PacketValidator()
    for p in stream(SimConfig(), 30):
        assert p["simulated"] is True and p["provenance"] == "simulator"
        ok, msg = v.check(p)
        assert ok, msg


def test_duplicate_and_tamper_detection():
    v = PacketValidator()
    p = stream(SimConfig(dropout_prob=0), 2)[0]
    assert v.check(p)[0]
    assert v.check(p) == (False, "duplicate")
    q = dict(stream(SimConfig(dropout_prob=0, seed=3), 2)[1])
    q["raw_signal_na"] += 1
    assert v.check(q) == (False, "checksum_mismatch")


def test_dropouts_and_outages_create_gaps():
    pk = stream(SimConfig(dropout_prob=0.2, seed=1), 200)
    assert 120 < len(pk) < 190
    pk2 = stream(SimConfig(dropout_prob=0, outage_every_min=30, outage_duration_min=5), 120)
    assert len(pk2) < 110
    v = PacketValidator()
    msgs = [v.check(p)[1] for p in pk]
    assert any(m.startswith("ok(gap=") for m in msgs)


def test_sensor_tracks_truth_without_errors():
    cfg = SimConfig(sensor_noise_na=0.0, drift_per_hour=0, dropout_prob=0, temp_wobble_c=0, seed=2)
    pk = stream(cfg, 300)
    err = [abs(p["sample_glucose_mmol"] - p["truth"]["sample_mmol"]) / p["truth"]["sample_mmol"] for p in pk[50:]]
    assert sum(err) / len(err) < 0.1


def test_drift_biases_estimates_low():
    pk = stream(SimConfig(drift_per_hour=0.05, sensor_noise_na=0, dropout_prob=0, seed=2), 600)
    late = pk[-50:]
    assert sum(p["sample_glucose_mmol"] / p["truth"]["sample_mmol"] for p in late) / 50 < 0.8


def test_invalid_config():
    with pytest.raises(ValueError):
        LensSimulator(SimConfig(sample_interval_s=0))
    with pytest.raises(ValueError):
        LensSimulator(SimConfig(sensor_type="smartwatch"))


def _pkts(seed=5, n=3000):
    sim = LensSimulator(SimConfig(seed=seed, dropout_prob=0.0))
    out = []
    while len(out) < n:
        p = sim.step()
        if p is not None:
            out.append(p.to_json())
    return out


def test_device_restart_is_not_a_duplicate_flood():
    v = PacketValidator()
    first = _pkts(seed=1, n=1500)
    for d in first:
        assert v.check(d)[0]
    restarted = _pkts(seed=2, n=50)  # new boot: seq starts again from 1
    results = [v.check(d) for d in restarted]
    assert all(ok for ok, _ in results)
    assert results[0][1] == "ok(device_restart)" and v.resets[first[0]["device_id"]] == 1


def test_validator_memory_is_bounded():
    v = PacketValidator()
    for d in _pkts(n=7000):
        v.check(d)
    dev = next(iter(v.seen))
    assert len(v.seen[dev]) <= PacketValidator.WINDOW * 1.2 + 1


def test_malformed_packets_rejected_without_exceptions():
    v = PacketValidator()
    good = _pkts(n=1)[0]
    assert v.check({}) == (False, "missing_fields")
    assert v.check({**good, "seq": "x"})[1] == "bad_seq"
    assert v.check({**good, "seq": -3})[1] == "bad_seq"
    assert v.check({**good, "schema": "other"})[1] == "schema_mismatch"
