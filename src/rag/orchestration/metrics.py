"""Compute MMI metrics from actual spectra; the LLM never supplies these numbers."""
from __future__ import annotations

import math

from .schemas import Requirements


def evaluate_mmi(result: dict, req: Requirements) -> dict:
    output = {"simulation_validity": "exploratory_2d", "design_verdict": "not_evaluated",
              "checks": [], "metrics": {}, "warnings": [
                  "2D effective-index result; convergence and 3D equivalence are not certified.",
                  "Flux power and fundamental-mode |S|² are different quantities."]}
    try:
        s = result["spectra"]
        wls = [float(x) for x in s["wavelengths_um"]]
        spectra = {k: [float(x) for x in s[k]] for k in ("T31", "T41", "T32", "T42")}
        if len(wls) < 3 or any(len(v) != len(wls) for v in spectra.values()):
            raise ValueError("Missing or inconsistent wavelength samples")
        if any(not math.isfinite(x) for x in wls) or any(b <= a for a, b in zip(wls, wls[1:])):
            raise ValueError("Invalid wavelength axis")
        if any(not math.isfinite(x) or x < 0 for v in spectra.values() for x in v):
            raise ValueError("Non-finite or negative power")
        if any(a + b > 1.01 for ka, kb in (("T31", "T41"), ("T42", "T32"))
               for a, b in zip(spectra[ka], spectra[kb])):
            raise ValueError("Normalized output total exceeds 1.01; check calibration")
        lo, hi = req.wavelength_min_um, req.wavelength_max_um
        if lo is None or hi is None:
            raise ValueError("Required wavelength band is missing")
        within = [i for i, w in enumerate(wls) if lo - 1e-6 <= w <= hi + 1e-6]
        if not within:
            raise ValueError("No samples in requested band")
        step = max(b - a for a, b in zip(wls, wls[1:]))
        covered = wls[0] <= lo + 1e-5 and wls[-1] >= hi - 1e-5
        center = (lo + hi) / 2
        if req.scope == "center":
            indices = [min(within, key=lambda i: abs(wls[i] - center))]
            covered = abs(wls[indices[0]] - center) <= step / 2 + 1e-5
        else:
            indices = within
        output["sample_count"] = len(indices)
        output["actual_band_um"] = [wls[0], wls[-1]]
        output["requested_band_um"] = [lo, hi]
        expected = result.get("parameters", {}).get("num_wavelengths", len(wls))
        density_ok = req.scope == "center" or step <= (hi - lo) / (max(int(expected), 3) - 1) * 1.1 + 1e-5
        if not density_ok or not covered:
            output["warnings"].append("Requested band coverage/sample density is insufficient; no band pass claim.")
        if abs(wls[0] - lo) > 1e-5 or abs(wls[-1] - hi) > 1e-5:
            output["warnings"].append("Actual monitor spectrum differs from requested band.")
        for label, ka, kb in (("input_1", "T31", "T41"), ("input_2", "T42", "T32")):
            values = []
            for i in indices:
                bar, cross = spectra[ka][i], spectra[kb][i]
                total = bar + cross
                if min(bar, cross, total) <= 0:
                    raise ValueError("Zero output power: finite loss/imbalance cannot be evaluated")
                values.append({"wavelength_um": wls[i], "bar": bar, "cross": cross,
                               "total": total, "imbalance_db": abs(10 * math.log10(bar / cross)),
                               "excess_loss_db": -10 * math.log10(total), "bar_fraction": bar / total})
            output["metrics"][label] = values
            checks = [
                ("imbalance_db", req.max_imbalance_db, max(v["imbalance_db"] for v in values)),
                ("excess_loss_db", req.max_excess_loss_db, max(v["excess_loss_db"] for v in values)),
            ]
            if req.target_bar_fraction is not None:
                deviation = max(abs(v["bar_fraction"] - req.target_bar_fraction) for v in values)
                checks.append(("split_deviation", req.split_tolerance, deviation))
            for metric, target, measured in checks:
                status = "not_evaluated" if target is None else ("pass" if measured <= target else "fail")
                # A sampled violation proves failure; inadequate sampling cannot prove a band pass.
                if status == "pass" and (not covered or not density_ok):
                    status = "not_evaluated"
                output["checks"].append({"input": label, "metric": metric, "limit": target,
                                         "measured": measured, "status": status})
        statuses = [c["status"] for c in output["checks"] if c["limit"] is not None]
        if "fail" in statuses:
            output["design_verdict"] = "fail_on_sampled_points"
        elif statuses and all(s == "pass" for s in statuses):
            output["design_verdict"] = "sampled_pass_exploratory_only"
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        output["simulation_validity"] = "invalid_or_incomplete"
        output["design_verdict"] = "not_evaluated"
        output["checks"] = []
        output["warnings"].append(str(exc))
    return output

