"""Grounded metric intake and nominal 3D verification; no implicit 2D indices."""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from .requirements import Fact, normalize
from .eda.sin_baseline import SiNBaselineContract
from .eda.spec import evaluate_spec

METRIC_FIELDS = {"max_excess_loss_db", "max_imbalance_db", "min_bandwidth_nm",
                 "max_insertion_loss_db", "max_phase_error_deg", "min_return_loss_db"}
LABEL_PATTERNS = {
    "max_excess_loss_db": r"\bEL\b|excess loss",
    "max_imbalance_db": r"imbalance|mất cân bằng|lệch công suất",
    "min_bandwidth_nm": r"bandwidth|băng thông|\bBW\b|dải hoạt động",
    "max_insertion_loss_db": r"\bIL\b|insertion loss|suy hao chèn",
    "max_phase_error_deg": r"phase|pha",
    "min_return_loss_db": r"return loss|\bRL\b|phản xạ",
}


class RequirementBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    facts: list[Fact] = Field(default_factory=list, max_length=20)
    unsupported: list[str] = Field(default_factory=list, max_length=10)
    questions: list[str] = Field(default_factory=list, max_length=10)


def apply_requirements(contract: SiNBaselineContract, batch: RequirementBatch, request: str):
    """Apply only quoted user facts; profile assumptions fill unspecified metrics."""
    if batch.unsupported or batch.questions:
        raise ValueError("CTKT cần làm rõ: " + "; ".join(batch.unsupported + batch.questions))
    profile = copy.deepcopy(contract.profile)
    sources = {}
    for fact in batch.facts:
        field = fact.field
        # Accept a model's common "0.2 dB" scalar spelling without relaxing
        # the original quote, unit, label or finite-number checks below.
        if not fact.disabled and fact.value is not None and field not in ('device_type','split_ratio'):
            match=re.fullmatch(r'\s*([+-]?\d+(?:[.,]\d+)?)\s*(dB|nm|[uµμ]m|mm|m|deg|độ|rad|radian|°)\s*',fact.value,re.I)
            if match:
                number,unit=match.groups()
                canonical=lambda text:text.strip().lower().replace('µ','u').replace('μ','u').replace('°','deg')
                if fact.unit.strip() and canonical(fact.unit)!=canonical(unit):
                    raise ValueError('Đơn vị value/unit mâu thuẫn: '+field)
                fact=fact.model_copy(update={'value':number,'unit':unit})
        value = normalize(fact, request)
        if field in ("device_type", "split_ratio"):
            continue  # normalize already verifies MMI 2x2 and 50:50.
        if field == "center_wavelength_um":
            if value is None or abs(value - 1.55) > 1e-9:
                raise ValueError("Baseline này cố định 1550 nm; cần profile khác cho bước sóng khác")
        elif field == "wavelength_span_um":
            if value is None or value <= 0:raise ValueError("Dải khảo sát phải dương")
            lo, hi = 1.55 - value / 2, 1.55 + value / 2
            if lo < 1.36 or hi > 5.504:raise ValueError("Dải khảo sát ngoài miền vật liệu baseline")
            profile["fixed_parameters"].update(wavelength_min_um=lo, wavelength_max_um=hi)
        elif field in METRIC_FIELDS:
            if not re.search(LABEL_PATTERNS[field], fact.quote, re.I):
                raise ValueError("Trích dẫn chưa xác định đúng metric: " + field)
            if value is not None and (not math.isfinite(value) or value < 0):
                raise ValueError("Ngưỡng metric phải hữu hạn và không âm")
            if field == "max_insertion_loss_db" and value is not None and value < 10*math.log10(2):
                raise ValueError("IL từng nhánh dưới 3.01 dB mâu thuẫn chia đều thụ động; cần làm rõ IL hay EL")
            target = "target_metrics" if field in profile["target_metrics"] else "optional_metric_limits"
            profile[target][field] = value
        else:
            raise ValueError("Cấu hình vật lý lấy từ profile, không tự sửa qua CTKT: " + field)
        previous = sources.get(field)
        if previous and previous["value"] != value:raise ValueError("CTKT mâu thuẫn: " + field)
        sources[field] = {"kind": "user", "value": value, "quote": fact.quote}
    fixed = profile["fixed_parameters"]
    requested_bw = profile["target_metrics"].get("min_bandwidth_nm")
    if requested_bw is not None and requested_bw > (fixed["wavelength_max_um"]-fixed["wavelength_min_um"])*1000+1e-6:
        raise ValueError("Bandwidth yêu cầu lớn hơn dải khảo sát")
    if fixed["pulse_fwidth"] < 1/fixed["wavelength_min_um"]-1/fixed["wavelength_max_um"]:
        raise ValueError("Dải mới cần cấu hình nguồn rộng hơn trong profile")
    for key, value in {**profile["target_metrics"], **profile["optional_metric_limits"]}.items():
        sources.setdefault(key, {"kind": "authorized_profile_assumption", "value": value})
    digest = hashlib.sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()
    return SiNBaselineContract(profile, digest), sources


def verification_plan(params):
    """Five bounded numerical checks. Fixed materials/W/L are never modified."""
    variants = {
        "finer_grid": {"resolution": min(64, math.ceil(params["resolution"]*1.15))},
        "longer_time": {"dft_time": min(5000., params["dft_time"]*1.5)},
        "thicker_pml": {"pml_um": min(3., params["pml_um"]*1.5)},
        "denser_spectrum": {"num_wavelengths": min(101, 2*params["num_wavelengths"]-1)},
        "larger_mode_window": {"mode_height_um": min(4., params["mode_height_um"]*1.15),
                               "mode_resolution": min(96, math.ceil(params["mode_resolution"]*1.5))},
    }
    result = []
    for name, updates in variants.items():
        if all(params[k] == v for k, v in updates.items()):
            raise ValueError("Không tăng được cấu hình kiểm chứng: " + name)
        result.append({"name": name, "params": {**params, **updates}})
    return result


def compare_verification(base, records, spec):
    """Numerical diagnostics only; never certify physical/process signoff."""
    limits = {"excess_loss_db": .1, "imbalance_db": .1,
              "return_loss_db": 1., "insertion_loss_db": .1, "phase_error_deg": 2.}
    reference = base["metrics"]["spectrum"]
    wavelengths = np.asarray(reference["wavelengths_um"])
    checks = []
    for row in records:
        measured = row.get("result", {})
        item = {"name": row["name"], "ok": False}
        if measured.get("status") != "ok":
            item["error"] = measured.get("error", "No valid measurement")
        else:
            candidate = measured["metrics"]["spectrum"]
            differences = {}
            for key in limits:
                if key not in reference or key not in candidate:
                    raise ValueError("Missing numerical verification diagnostic: " + key)
                values = np.interp(wavelengths, candidate["wavelengths_um"], candidate[key])
                differences[key] = float(np.max(abs(values-np.asarray(reference[key]))))
            item.update(differences=differences,
                        ok=all(differences[k] <= limit for k,limit in limits.items()),
                        evaluation=evaluate_spec(measured["metrics"], spec))
        checks.append(item)
    return {"checks": checks, "tolerances": limits,
            "numerical_checks_passed": len(checks) == 5 and all(c["ok"] for c in checks),
            "all_nominal_feasible": evaluate_spec(base["metrics"],spec)["passed"] and all(c.get("evaluation",{}).get("passed",False) for c in checks),
            "ready_for_signoff": False,
            "limitations": ["Engineering tolerances, not mentor specifications", "Only vertical mode window/resolution varied; lateral window still unverified",
                            "Frozen material dispersion/process constants and fabrication robustness remain unverified"]}


def explicit_baseline_request(text):
    """Recognize complete, narrow CTKT statements; leave any unknown text to LLM.

    Coverage is mandatory: never ignore extra technology/constraints just because
    some numeric literals are recognizable. Repeated constraints remain separate
    so apply_requirements detects contradictory values.
    """
    from .requirements import explicit_device_context
    facts=explicit_device_context(text)
    spans=[]
    for fact in facts:
        spans.extend((m.start(),m.end()) for m in re.finditer(re.escape(fact['quote']),text))
    number=r'[+-]?[0-9]+(?:[.,][0-9]+)?'
    maximum=r'(?:tối đa|không quá|max(?:imum)?|at most|<=|≤|<)'
    minimum=r'(?:tối thiểu|ít nhất|min(?:imum)?|at least|>=|≥|>)'
    patterns={
        'center_wavelength_um':rf'(?:tại|quanh|bước sóng(?: trung tâm)?(?: là)?|center(?: wavelength)?(?: is)?)\s*({number})\s*(nm|[uµμ]m)\b',
        'max_excess_loss_db':rf'(?:\bEL\b|excess loss)\s*{maximum}\s*({number})\s*(dB)\b',
        'max_imbalance_db':rf'(?:imbalance|mất cân bằng|lệch công suất)\s*{maximum}\s*({number})\s*(dB)\b',
        'min_bandwidth_nm':rf'(?:bandwidth|băng thông|\bBW\b)\s*{minimum}\s*({number})\s*(nm|[uµμ]m)\b',
        'max_insertion_loss_db':rf'(?:\bIL\b|insertion loss)\s*{maximum}\s*({number})\s*(dB)\b',
        'max_phase_error_deg':rf'(?:phase error|sai số pha)\s*{maximum}\s*({number})\s*(deg|độ|rad)\b',
        'min_return_loss_db':rf'(?:return loss|\bRL\b)\s*{minimum}\s*({number})\s*(dB)\b',
    }
    for field,pattern in patterns.items():
        for match in re.finditer(pattern,text,re.I):
            facts.append({'field':field,'value':match.group(1),'unit':match.group(2),'quote':match.group()})
            spans.append(match.span())
    remaining=list(text)
    for start,end in spans:remaining[start:end]=' '*(end-start)
    remaining=''.join(remaining)
    remaining=re.sub(r'\b(?:thiết kế|design|a|an|the|một|bộ|coupler|splitter|và|and|với|with)\b',' ',remaining,flags=re.I)
    remainder=re.sub(r'[\s,.;:!?()]+','',remaining)
    fields={f['field'] for f in facts}
    complete=not remainder and bool(text.strip()) and {'device_type','split_ratio','center_wavelength_um'}.issubset(fields)
    return [Fact.model_validate(f) for f in facts],complete,remainder
