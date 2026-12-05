"""Ingest and audit the original 132-strip spreadsheet ("Color Data [FINAL].xlsx").

The spreadsheet is read locally (never from the original Google Sheets URL).
Outputs:
  data/processed/original_strips.csv   tidy table, one row per strip
  data/processed/original_swatches/    the embedded swatch PNGs, renamed by row
  data/processed/audit_original.json   machine-readable audit findings

Data category: ORIGINAL EXPERIMENTAL DATA (Hasan & Song, 2026).
"""
from __future__ import annotations

import hashlib
import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl import load_workbook
from PIL import Image

from vision.color_correction.colorspace import (
    delta_e2000,
    lab_to_lch,
    parse_hex,
    parse_rgb_string,
    rgb8_to_hex,
    rgb8_to_lab,
)

REPO = Path(__file__).resolve().parents[2]
DEFAULT_XLSX = REPO / "data" / "original" / "Color Data [FINAL].xlsx"
PROCESSED = REPO / "data" / "processed"


@dataclass
class AuditFinding:
    code: str
    severity: str  # info | warning | error
    message: str
    rows: list[int] = field(default_factory=list)  # 1-based spreadsheet rows


def _swatch_map(xlsx: Path) -> dict[int, tuple[str, bytes]]:
    """Map 1-based spreadsheet row -> (media filename, PNG bytes) using drawing anchors."""
    out: dict[int, tuple[str, bytes]] = {}
    with zipfile.ZipFile(xlsx) as z:
        names = z.namelist()
        drawing = next((n for n in names if re.match(r"xl/drawings/drawing\d+\.xml$", n)), None)
        if drawing is None:
            return out
        rels_name = drawing.replace("drawings/", "drawings/_rels/") + ".rels"
        rels = z.read(rels_name).decode()
        rmap: dict[str, str] = {}
        for m in re.finditer(r"<Relationship\b[^>]*>", rels):
            tag = m.group(0)
            rid = re.search(r'Id="([^"]+)"', tag)
            tgt = re.search(r'Target="([^"]+)"', tag)
            if rid and tgt:
                rmap[rid.group(1)] = tgt.group(1)
        xml = z.read(drawing).decode()
        for block in re.findall(r"<xdr:oneCellAnchor>(.*?)</xdr:oneCellAnchor>", xml, re.DOTALL):
            emb = re.search(r'r:embed="(rId\d+)"', block)
            if not emb:
                continue
            col = int(re.search(r"<xdr:col>(\d+)</xdr:col>", block).group(1))
            row0 = int(re.search(r"<xdr:row>(\d+)</xdr:row>", block).group(1))
            if col != 3:  # images live in column D
                continue
            target = rmap[emb.group(1)]
            path = "xl/" + target.replace("../", "")
            out[row0 + 1] = (Path(path).name, z.read(path))
    return out


def load_original(xlsx: Path = DEFAULT_XLSX) -> tuple[pd.DataFrame, list[AuditFinding], dict[int, tuple[str, bytes]]]:
    if not xlsx.exists():
        raise FileNotFoundError(
            f"{xlsx} not found. Copy 'Color Data [FINAL].xlsx' into data/original/ (it is gitignored)."
        )
    ws = load_workbook(xlsx, data_only=False).worksheets[0]
    header = [c.value for c in ws[1]]
    expected = ["glucose_mgdl", "RGB", "Hex", None, "L*", "a*", "b*"]
    findings: list[AuditFinding] = []
    if header[:7] != expected:
        findings.append(AuditFinding("header", "error", f"Unexpected header {header[:7]}"))

    records = []
    stray = []
    for r in range(2, ws.max_row + 1):
        conc = ws.cell(r, 1).value
        if conc is None:
            continue
        for c in range(8, ws.max_column + 1):
            v = ws.cell(r, c).value
            if v is not None:
                stray.append((r, c, v))
        records.append(
            dict(
                sheet_row=r,
                glucose_mgdl=float(conc),
                rgb_str=str(ws.cell(r, 2).value),
                hex_stored=str(ws.cell(r, 3).value).strip().lower(),
                L_stored=float(ws.cell(r, 5).value),
                a_stored=float(ws.cell(r, 6).value),
                b_stored=float(ws.cell(r, 7).value),
            )
        )
    if stray:
        findings.append(
            AuditFinding(
                "stray_cells",
                "info",
                "Non-empty cells outside the data columns: " + ", ".join(f"R{r}C{c}={v!r}" for r, c, v in stray),
                [r for r, _, _ in stray],
            )
        )
    df = pd.DataFrame.from_records(records)

    rgb = np.stack([parse_rgb_string(s) for s in df.rgb_str])
    df["R"], df["G"], df["B"] = rgb[:, 0], rgb[:, 1], rgb[:, 2]
    df["rgb_str_has_whitespace_artifact"] = df.rgb_str.str.contains(r"[\r\n]")

    # RGB <-> HEX consistency
    hex_from_rgb = [rgb8_to_hex(v) for v in rgb]
    df["hex_from_rgb"] = hex_from_rgb
    mism = df.index[df.hex_from_rgb != df.hex_stored].tolist()
    findings.append(
        AuditFinding(
            "rgb_hex_consistency",
            "warning" if mism else "info",
            f"{len(mism)} rows where stored HEX != HEX recomputed from stored RGB",
            df.loc[mism, "sheet_row"].tolist(),
        )
    )
    for h in df.hex_stored:
        parse_hex(h)  # raises on malformed HEX

    # Recompute CIELAB (sRGB, D65) and compare with stored values
    lab = rgb8_to_lab(rgb)
    df["L"], df["a"], df["b"] = lab[:, 0], lab[:, 1], lab[:, 2]
    stored = df[["L_stored", "a_stored", "b_stored"]].to_numpy()
    de = delta_e2000(stored, lab)
    df["dE00_stored_vs_recomputed"] = de
    bad = df.index[de > 0.05].tolist()
    findings.append(
        AuditFinding(
            "lab_recompute",
            "warning" if bad else "info",
            f"Recomputed sRGB(D65)->CIELAB matches stored L*a*b* to dE00<=0.05 for {len(df) - len(bad)}/{len(df)} rows."
            + (
                " Mismatching rows: "
                + "; ".join(
                    f"row {int(df.sheet_row[i])} stored=({stored[i, 0]:.3f},{stored[i, 1]:.3f},{stored[i, 2]:.3f}) "
                    f"recomputed=({lab[i, 0]:.3f},{lab[i, 1]:.3f},{lab[i, 2]:.3f}) dE00={de[i]:.2f}"
                    for i in bad
                )
                if bad
                else ""
            ),
            df.loc[bad, "sheet_row"].tolist(),
        )
    )

    lch = lab_to_lch(lab)
    df["chroma"], df["hue_deg"] = lch[:, 1], lch[:, 2]

    # Duplicates
    dup_conc = df[df.duplicated("glucose_mgdl", keep=False)]
    findings.append(
        AuditFinding(
            "repeated_concentrations",
            "info",
            f"{dup_conc.glucose_mgdl.nunique()} nominal concentrations appear more than once "
            f"({len(dup_conc)} rows). Replicates are useful, but they must not be treated as "
            "independent preparation batches when estimating generalisation.",
            dup_conc.sheet_row.tolist(),
        )
    )
    dup_rgb = df[df.duplicated(["R", "G", "B"], keep=False)]
    if len(dup_rgb):
        findings.append(
            AuditFinding("duplicate_rgb", "warning", "Identical RGB on different rows", dup_rgb.sheet_row.tolist())
        )

    # Missing values
    n_missing = int(df[["glucose_mgdl", "R", "G", "B", "L_stored", "a_stored", "b_stored"]].isna().sum().sum())
    findings.append(AuditFinding("missing_values", "info" if n_missing == 0 else "error", f"{n_missing} missing values"))

    # Embedded swatches
    swatches = _swatch_map(xlsx)
    df["swatch_file"] = df.sheet_row.map(lambda r: swatches.get(r, (None, b""))[0])
    df["swatch_sha1"] = df.sheet_row.map(
        lambda r: hashlib.sha1(swatches[r][1]).hexdigest() if r in swatches else None
    )
    uniform = []
    sw_rgb = []
    for r in df.sheet_row:
        if r not in swatches:
            sw_rgb.append([np.nan] * 3)
            continue
        from io import BytesIO

        im = np.asarray(Image.open(BytesIO(swatches[r][1])).convert("RGB")).astype(float)
        uniform.append(float(im.reshape(-1, 3).std(0).max()))
        sw_rgb.append(np.median(im.reshape(-1, 3), 0).tolist())
    sw_rgb = np.array(sw_rgb)
    df["swatch_R"], df["swatch_G"], df["swatch_B"] = sw_rgb[:, 0], sw_rgb[:, 1], sw_rgb[:, 2]
    swatch_mismatch = df.index[(np.abs(sw_rgb - rgb) > 0.5).any(axis=1)].tolist()
    findings.append(
        AuditFinding(
            "swatch_association",
            "info",
            f"{len(swatches)} embedded images anchored in column D, one per data row "
            f"({df.swatch_file.nunique()} distinct media files). Max per-image pixel std = "
            f"{max(uniform) if uniform else float('nan'):.2f}: every image is a single flat colour swatch "
            "generated from the averaged RGB, NOT a photograph of the strip. They can be reliably associated "
            "with rows via their cell anchors, but they contain no spatial, texture or lighting information "
            "and cannot be used to train or validate image-based detection.",
        )
    )
    reused = df[df.duplicated("swatch_sha1", keep=False) & df.swatch_sha1.notna()]
    if len(reused):
        findings.append(
            AuditFinding(
                "swatch_reused",
                "warning",
                "The same swatch image is attached to several rows; at least one row shows a swatch that "
                "does not match its own RGB value: "
                + "; ".join(
                    f"row {int(r.sheet_row)} ({r.glucose_mgdl} mg/dL) -> {r.swatch_file}" for r in reused.itertuples()
                ),
                reused.sheet_row.tolist(),
            )
        )
    if swatch_mismatch:
        findings.append(
            AuditFinding(
                "swatch_rgb_mismatch",
                "warning",
                "Swatch colour differs from the row's stored RGB",
                df.loc[swatch_mismatch, "sheet_row"].tolist(),
            )
        )

    # Concentration coverage
    findings.append(
        AuditFinding(
            "concentration_range",
            "warning",
            f"Concentrations span {df.glucose_mgdl.min()}-{df.glucose_mgdl.max()} mg/dL; only "
            f"{int((df.glucose_mgdl < 100).sum())} strips are below 100 mg/dL and none below 62.5 mg/dL. "
            "Physiological tear and sweat glucose is typically well below 62.5 mg/dL, so the dataset cannot "
            "support quantification in those matrices.",
        )
    )
    # Ordering: rows are sorted by concentration, the original preparation group is lost.
    findings.append(
        AuditFinding(
            "lost_batch_structure",
            "warning",
            "Rows are sorted by concentration and carry no strip number, preparation group, stock solution "
            "or photo timestamp. Grouped (batch-held-out) validation is therefore impossible; random splits "
            "may place strips from the same dilution series in train and test.",
        )
    )
    df.insert(0, "sample_id", [f"orig-{int(r):03d}" for r in df.sheet_row])
    df["data_category"] = "original_experimental"
    df["sensor_profile"] = "gox-dipstick-yellow-green-v1"
    df["matrix"] = "aqueous_dextrose"
    df["device"] = "canon-eos-fixed-rig"
    return df, findings, swatches


def write_outputs(df: pd.DataFrame, findings: list[AuditFinding], swatches: dict, out_dir: Path = PROCESSED) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_dir / "original_strips.csv", index=False)
    sw_dir = out_dir / "original_swatches"
    sw_dir.mkdir(exist_ok=True)
    for row, (_, data) in swatches.items():
        (sw_dir / f"row{row:03d}.png").write_bytes(data)
    (out_dir / "audit_original.json").write_text(
        json.dumps([f.__dict__ for f in findings], indent=2, default=str)
    )


def main() -> None:
    df, findings, swatches = load_original()
    write_outputs(df, findings, swatches)
    for f in findings:
        print(f"[{f.severity.upper():7}] {f.code}: {f.message[:400]}")
    print(f"Wrote {len(df)} rows to {PROCESSED / 'original_strips.csv'}")


if __name__ == "__main__":
    main()
