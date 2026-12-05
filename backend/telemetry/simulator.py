"""Seeded telemetry simulator for the smart-contact-lens and sweat-patch digital twins.

SIMULATED DATA ONLY. Every packet carries `simulated: true` and
`provenance: "simulator"`.

Signal pathway modelled per sample:
  blood glucose (synthetic profile)
   -> physiological lag + biofluid partition (tear ~1/50 of blood, person offset)
   -> enzymatic amperometric sensor current: i = S * C * (1 + tc*(T-35)) * (1 - drift*t) + noise
   -> on-lens ADC quantisation (12-bit) -> packet (with dropouts / link outages)
   -> receiver: calibration inversion (C_hat = i / S_cal), smoothing
   -> research-only blood estimate (individual calibration factor + lag compensation)

Electrochemical defaults are order-of-magnitude values from the Nat Commun 2024
smart-lens paper (1 % current change per 0.047 mM; LOD 0.02 mM) expressed as an
assumed absolute sensitivity; they are configurable, not measured.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from dataclasses import asdict, dataclass, field

TELEMETRY_SCHEMA_VERSION = "bst-telemetry-1.0"


@dataclass
class SimConfig:
    device_id: str = "lens-sim-001"
    sensor_type: str = "contact_lens_tear_glucose"  # or sweat_patch_glucose
    seed: int = 42
    sample_interval_s: float = 60.0
    baseline_blood_mgdl: float = 95.0
    meal_amplitude_mgdl: float = 45.0
    partition_ratio: float = 1 / 50  # tear / blood (sweat ~1/100, configurable)
    lag_min: float = 10.0
    sensitivity_na_per_mm: float = 25.0  # assumed absolute sensitivity (nA per mmol/L)
    sensor_noise_na: float = 0.25
    drift_per_hour: float = 0.004  # fractional sensitivity loss per hour
    temperature_c: float = 34.5
    temp_coeff_per_c: float = 0.03
    temp_wobble_c: float = 0.6
    dropout_prob: float = 0.03
    outage_every_min: float = 0.0  # 0 = no scheduled outages
    outage_duration_min: float = 3.0
    calibration_error: float = 0.0  # receiver's sensitivity estimate error (fraction)
    calibration_version: str = "cal-sim-1"
    personal_bg_factor: float | None = None  # research-only blood estimate factor; None = use 1/partition

    def validate(self) -> None:
        if not 1 <= self.sample_interval_s <= 3600:
            raise ValueError("sample_interval_s must be 1..3600")
        if not 0 <= self.dropout_prob < 1:
            raise ValueError("dropout_prob must be in [0,1)")
        if self.partition_ratio <= 0 or self.sensitivity_na_per_mm <= 0:
            raise ValueError("partition_ratio and sensitivity must be positive")
        if self.sensor_type not in ("contact_lens_tear_glucose", "sweat_patch_glucose"):
            raise ValueError("unknown sensor_type")


@dataclass
class Packet:
    schema: str
    device_id: str
    sensor_type: str
    seq: int
    timestamp_s: float
    unit: str
    raw_signal_na: float
    adc_counts: int
    calibration_version: str
    signal_quality: float
    temperature_c: float
    sample_glucose_mmol: float
    sample_glucose_uncertainty_mmol: float
    simulated: bool = True
    provenance: str = "simulator"
    truth: dict = field(default_factory=dict)  # ground truth, only because this is a simulation
    research_blood_estimate_mgdl: float | None = None
    checksum: str = ""

    def to_json(self) -> dict:
        d = asdict(self)
        d["checksum"] = packet_checksum(d)
        return d


def packet_checksum(d: dict) -> str:
    body = {k: v for k, v in d.items() if k != "checksum"}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]


class LensSimulator:
    """Deterministic for a given config: same seed -> same packet stream."""

    def __init__(self, cfg: SimConfig):
        cfg.validate()
        self.cfg = cfg
        self.rng = random.Random(cfg.seed)
        self.t = 0.0
        self.seq = 0
        self.history: list[tuple[float, float]] = []  # (t, blood) for lag lookup
        self.meals = self._schedule_meals()
        self.smoothed: float | None = None

    def _schedule_meals(self) -> list[tuple[float, float]]:
        r = random.Random(self.cfg.seed + 1)
        meals = []
        for day in range(30):
            for h in (7.5, 12.5, 18.5):
                meals.append((day * 86400 + (h * 3600) + r.gauss(0, 900), self.cfg.meal_amplitude_mgdl * r.uniform(0.7, 1.3)))
        return meals

    def blood_at(self, t: float) -> float:
        bg = self.cfg.baseline_blood_mgdl + 6 * math.sin(2 * math.pi * t / 86400)
        for t0, a in self.meals:
            dt = (t - t0) / 60
            if 0 < dt < 400:
                bg += a * (dt / 45) * math.exp(1 - dt / 45)
        return bg

    def in_outage(self, t: float) -> bool:
        c = self.cfg
        if c.outage_every_min <= 0:
            return False
        period = c.outage_every_min * 60
        return (t % period) < c.outage_duration_min * 60

    def step(self) -> Packet | None:
        """Advance one sample interval. Returns None when the packet is lost."""
        c = self.cfg
        self.t += c.sample_interval_s
        t = self.t
        blood = self.blood_at(t)
        blood_lag = self.blood_at(max(0.0, t - c.lag_min * 60))
        sample_mgdl = blood_lag * c.partition_ratio
        sample_mmol = sample_mgdl / 18.0156
        temp = c.temperature_c + c.temp_wobble_c * math.sin(2 * math.pi * t / 5400) + self.rng.gauss(0, 0.05)
        sens = c.sensitivity_na_per_mm * (1 + c.temp_coeff_per_c * (temp - 35.0)) * max(0.0, 1 - c.drift_per_hour * t / 3600)
        current = sens * sample_mmol + self.rng.gauss(0, c.sensor_noise_na)
        adc = max(0, min(4095, int(round(current / 20.0 * 4095))))  # 0-20 nA full scale
        self.seq += 1
        if self.in_outage(t) or self.rng.random() < c.dropout_prob:
            return None
        # Receiver side: invert with its own calibration estimate (temperature-compensated, no drift model)
        sens_cal = c.sensitivity_na_per_mm * (1 + c.calibration_error) * (1 + c.temp_coeff_per_c * (temp - 35.0))
        current_q = adc / 4095 * 20.0
        est_mmol = max(0.0, current_q / sens_cal)
        self.smoothed = est_mmol if self.smoothed is None else 0.7 * self.smoothed + 0.3 * est_mmol
        unc = math.hypot(c.sensor_noise_na / sens_cal, abs(c.calibration_error) * est_mmol + 0.02)
        quality = max(0.0, min(1.0, 1 - (c.sensor_noise_na / max(current_q, 1e-3)) - c.drift_per_hour * t / 3600))
        factor = c.personal_bg_factor or (1 / c.partition_ratio)
        research_bg = self.smoothed * 18.0156 * factor
        return Packet(
            schema=TELEMETRY_SCHEMA_VERSION, device_id=c.device_id, sensor_type=c.sensor_type, seq=self.seq,
            timestamp_s=round(t, 3), unit="mmol/L", raw_signal_na=round(current_q, 4), adc_counts=adc,
            calibration_version=c.calibration_version, signal_quality=round(quality, 3),
            temperature_c=round(temp, 2), sample_glucose_mmol=round(self.smoothed, 4),
            sample_glucose_uncertainty_mmol=round(unc, 4),
            truth={"blood_mgdl": round(blood, 2), "sample_mmol": round(sample_mmol, 4)},
            research_blood_estimate_mgdl=round(research_bg, 1),
        )


class PacketValidator:
    """Receiver-side validation: schema, checksum, duplicates, gaps, device restarts.

    A sequence number far below the last one seen is treated as a device restart (sequence reset),
    not as a flood of duplicates. Memory is bounded: only a window of recent sequence numbers is
    remembered per device.
    """

    RESET_BACKSTEP = 1000  # seq this far below the last one => device restarted
    WINDOW = 5000  # remembered sequence numbers per device

    def __init__(self, stale_after_s: float = 300):
        self.seen: dict[str, set[int]] = {}
        self.last_seq: dict[str, int] = {}
        self.resets: dict[str, int] = {}
        self.stale_after_s = stale_after_s

    def check(self, d: dict) -> tuple[bool, str]:
        required = {"schema", "device_id", "seq", "timestamp_s", "unit", "raw_signal_na", "simulated", "checksum"}
        if not isinstance(d, dict) or not required <= d.keys():
            return False, "missing_fields"
        if d["schema"] != TELEMETRY_SCHEMA_VERSION:
            return False, "schema_mismatch"
        try:
            seq = int(d["seq"])
        except (TypeError, ValueError):
            return False, "bad_seq"
        if seq < 0:
            return False, "bad_seq"
        if d["checksum"] != packet_checksum(d):
            return False, "checksum_mismatch"
        dev = str(d["device_id"])
        last = self.last_seq.get(dev)
        status = "ok"
        if last is not None and seq + self.RESET_BACKSTEP < last:
            self.seen[dev] = set()
            self.resets[dev] = self.resets.get(dev, 0) + 1
            last = None
            status = "ok(device_restart)"
        seen = self.seen.setdefault(dev, set())
        if seq in seen:
            return False, "duplicate"
        seen.add(seq)
        gap = seq - last - 1 if last is not None else 0
        self.last_seq[dev] = seq if last is None else max(last, seq)
        if len(seen) > self.WINDOW * 1.2:  # prune old sequence numbers
            floor = self.last_seq[dev] - self.WINDOW
            self.seen[dev] = {x for x in seen if x > floor}
        if status == "ok" and gap > 0:
            status = f"ok(gap={gap})"
        return True, status
