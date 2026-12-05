"""Sensor profiles: each assay chemistry/format gets its own calibration, range and reaction window.

Profiles prevent chemically different sensors from sharing a model. Adding a
profile requires its own calibration dataset.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class SensorProfile:
    id: str
    name: str
    chemistry: str
    colour_path: str
    matrix: str
    reaction_seconds: float | None
    reaction_window_seconds: tuple[float, float] | None
    validated_range_mgdl: tuple[float, float] | None
    status: str  # calibrated | research_only | no_calibration_data
    default_model: str | None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


PROFILES: dict[str, SensorProfile] = {
    p.id: p
    for p in [
        SensorProfile(
            id="gox-dipstick-yellow-green-v1",
            name="Original GOx dipstick (Precision Laboratories)",
            chemistry="Glucose oxidase / peroxidase / chromogen (yellow -> green -> teal)",
            colour_path="hue ~97-163 deg in CIELAB",
            matrix="aqueous dextrose (filtered Dex4 Liquiblast in distilled water)",
            reaction_seconds=180,
            # The original protocol photographed at 3:00 after dabbing; +/-20 s tolerance is our
            # engineering assumption pending a kinetics study (see VALIDATION.md).
            reaction_window_seconds=(160, 200),
            validated_range_mgdl=(62.5, 3500.0),
            status="calibrated",
            default_model="gox-v1-gp-trend",
            notes=[
                "Calibrated on one camera and one fixed lighting rig.",
                "Physiological tear (~1-10 mg/dL) and sweat (<~5 mg/dL) glucose lie below the validated range.",
            ],
        ),
        SensorProfile(
            id="tmb-sweat-patch-research",
            name="High-sensitivity TMB/HRP sweat patch (literature concept)",
            chemistry="GOx + HRP + TMB (colourless -> blue)",
            colour_path="colourless -> blue (different from GOx dipstick)",
            matrix="artificial/real sweat",
            reaction_seconds=None,
            reaction_window_seconds=None,
            validated_range_mgdl=None,
            status="no_calibration_data",
            default_model=None,
            notes=["Placeholder for a future, separately calibrated chemistry. No model is served."],
        ),
    ]
}
