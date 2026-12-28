"""Independent numerical verification; an agent opinion cannot certify a design.

Caller executes plan entries through simulator.simulate and supplies records with
{name, params, result}. All jobs count against the caller's solver budget.
"""
from copy import deepcopy
from dataclasses import asdict
import json
import math
from pathlib import Path

from .eda.spec import evaluate_spec
from .eda.extended_metrics import extended_metrics


def plan(params, *, extended=False):
    """Three fixed-geometry runs; no solver execution or hidden budget allocation."""
    base = deepcopy(params)
    resolution = int(base.get('resolution', 20))
    pml = float(base.get('pml_um', 1.0))
    if resolution >= 60 or pml >= 4:
        raise ValueError('Verification needs room for a finer grid and thicker PML')
    base.update(resolution=resolution, pml_um=pml, compute_transmission_matrix=True)
    jobs = [dict(name='base', params=base),
            dict(name='fine', params={**base, 'resolution': min(60, resolution * 2)}),
            dict(name='pml', params={**base, 'pml_um': min(4., pml + .5)})]
    if extended:
        base.setdefault('dft_time',400.)
        jobs += [dict(name='time',params={**base,'dft_time':base['dft_time']*2}),
                 dict(name='spectral',params={**base,'num_wavelengths':101})]
        for job in jobs:job['params'].setdefault('dft_time',base['dft_time'])
    return jobs


# Keys persisted by the current Meep engine. Plot toggles are not physics.
ARTIFACT_PARAMETERS = ('mmi_length_um', 'mmi_width_um', 'wg_width_nm',
    'input_offset_um', 'output_offset_um', 'port_length_um', 'wavelength_min_um',
    'wavelength_max_um', 'num_wavelengths', 'core_index', 'cladding_index',
    'resolution', 'pml_um', 'compute_transmission_matrix','dft_time','technology')


def validate_provenance(result, params):
    paths = (result.get('meta') or {}).get('local_artifacts', [])
    path = next((Path(p) for p in paths if Path(p).name == 'mmi_2x2_results.json'), None)
    if path is None:
        raise ValueError('Verification requires the raw Meep artifact')
    raw = json.loads(path.read_text())
    if raw.get('solver') != 'meep_fdtd' or raw.get('solver_version') != result['meta'].get('solver_version'):
        raise ValueError('Raw artifact solver provenance mismatch')
    actual = raw['parameters']
    for key in ARTIFACT_PARAMETERS:
        if key not in params:
            continue
        if key not in actual:
            raise ValueError('Raw artifact parameter missing: ' + key)
        value, expected = actual[key], params[key]
        same = value == expected if isinstance(expected, (bool,dict)) or expected is None else (
            isinstance(value, (float,int)) and math.isfinite(value)
            and math.isclose(value, expected, rel_tol=1e-9, abs_tol=1e-9))
        if not same:
            raise ValueError('Raw artifact parameter mismatch: ' + key)
    return raw


def measured_metrics(result, spec, power_scope='flux'):
    """Use existing flux metrics or recompute fundamental-mode power from raw S."""
    if power_scope not in ('flux', 'modal'):
        raise ValueError('power_scope must be flux or modal')
    if power_scope == 'flux':
        return deepcopy(result['metrics'])
    paths = (result.get('meta') or {}).get('local_artifacts', [])
    path = next((Path(p) for p in paths if Path(p).name == 'mmi_2x2_results.json'), None)
    if path is None:
        raise ValueError('Modal verification requires raw Meep coefficients')
    raw = json.loads(path.read_text())
    sp = deepcopy(raw['spectra'])
    coefficients = raw['transmission_matrix_2x2']['spectra']
    n = len(sp['wavelengths_um'])
    for key in ('S31', 'S41', 'S32', 'S42'):
        values = coefficients[key]
        if len(values) != n:
            raise ValueError('Modal spectrum length mismatch')
        power = [abs(complex(v['real'], v['imag']))**2 for v in values]
        if any(not math.isfinite(v) or v < 0 for v in power):
            raise ValueError('Invalid modal power')
        sp[key.replace('S', 'T')] = power
    s = spec if isinstance(spec, dict) else asdict(spec)
    return extended_metrics(sp, center_um=s['center_wavelength_um'], coefficients=coefficients)


def assess(records, spec, *, power_scope='flux', tolerance_db=.05):
    """Certify only the declared grid/PML protocol, never fabrication or 3D accuracy."""
    if not math.isfinite(tolerance_db) or tolerance_db <= 0:
        raise ValueError('Convergence tolerance must be finite and positive')
    reasons, evaluations, deltas = [], {}, {}
    rows = {r['name']: r for r in records}
    if len(rows) != len(records) or set(rows) not in ({'base', 'fine', 'pml'},{'base','fine','pml','time','spectral'}):
        return dict(status='unverified', verified=False, reasons=['Incomplete or duplicate verification runs'], evaluations={}, deltas={})
    try:
        expected = {r['name']: r['params'] for r in plan(rows['base']['params'],extended='time' in rows)}
        metrics = {}
        for name, row in rows.items():
            if row['params'] != expected[name]:
                raise ValueError('Verification geometry or protocol changed')
            result = row['result']
            meta = result.get('meta') or {}
            if result.get('status') != 'ok':
                raise ValueError('Solver run failed: ' + name)
            if meta.get('synthetic') or not str(meta.get('solver_version', '')).startswith('meep-'):
                raise ValueError('Physical verification requires Meep evidence')
            validate_provenance(result, row['params'])
            metrics[name] = measured_metrics(result, spec, power_scope)
            spectrum=metrics[name]['spectrum']
            if any(v < -0.05 for v in spectrum['excess_loss_db']):
                raise ValueError('Apparent optical gain in passive model')
            evaluations[name] = evaluate_spec(metrics[name], spec)
            if not evaluations[name]['passed']:
                reasons.append(name + ': requirements failed')
        base = metrics['base']['spectrum']
        wls = base['wavelengths_um']
        if len(wls) < 3 or any(not math.isfinite(w) for w in wls) or any(a >= b for a,b in zip(wls,wls[1:])):
            raise ValueError('Invalid verification wavelength samples')
        for name in (n for n in rows if n != 'base'):
            other = metrics[name]['spectrum']
            if name != 'spectral' and other['wavelengths_um'] != wls:
                raise ValueError('Verification requires matched wavelength samples')
            if name == 'spectral':
                # Dense grid requirements checked above; compare at base points by interpolation.
                import numpy as np
                other={**other,**{k:np.interp(wls,other['wavelengths_um'],other[k]).tolist() for k in ('excess_loss_db','imbalance_db')}}
            deltas[name] = {}
            for key in ('excess_loss_db', 'imbalance_db'):
                a, b = base[key], other[key]
                if len(a) != len(wls) or len(b) != len(wls) or any(not math.isfinite(v) for v in a+b):
                    raise ValueError('Invalid convergence spectra')
                delta = max(abs(x-y) for x,y in zip(a,b))
                deltas[name][key] = delta
                if delta > tolerance_db:
                    reasons.append(f'{name}: {key} delta {delta:.6g} exceeds {tolerance_db} dB')
    except (ValueError, KeyError, TypeError, OSError) as exc:
        reasons.append(str(exc))
    return dict(status='verified' if not reasons else 'unverified', verified=not reasons,
                scope=('sampled reduced-2D grid/PML/time/spectral protocol; full-stack and fabrication unverified' if 'time' in rows else 'legacy sampled 2D grid/PML only; time/full-stack/fabrication unverified'),
                power_scope=power_scope, tolerance_db=tolerance_db,
                reasons=reasons, evaluations=evaluations, deltas=deltas)
