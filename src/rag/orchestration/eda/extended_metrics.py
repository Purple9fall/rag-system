"""Metrics from independent input spectra; phase uses fixed cross/bar convention."""
import cmath
import math

from .metrics import metrics_from_mmi_spectra


def extended_metrics(sp, *, center_um, coefficients=None, phase_target_deg=90.):
    result = metrics_from_mmi_spectra(sp, center_um=center_um)
    wls = sp['wavelengths_um']
    for key in ('R11','R22'):
        if key in sp and len(sp[key])!=len(wls):raise ValueError('Reflection spectrum length mismatch')
    center = min(range(len(wls)), key=lambda i: abs(wls[i]-center_um))
    spectra = result['spectrum']
    paths = {k: [-10*math.log10(max(v, 1e-12)) for v in sp[k]]
             for k in ('T31', 'T41', 'T32', 'T42')}
    spectra['insertion_loss_db'] = [max(v[i] for v in paths.values()) for i in range(len(wls))]
    result['path_insertion_loss_db'] = {k: v[center] for k, v in paths.items()}
    for input_id, bar, cross, reflection in [(1,'S31','S41','R11'),(2,'S42','S32','R22')]:
        if reflection in sp:
            r = sp[reflection]
            if any(not math.isfinite(v) or v < 0 or v > 1.01 for v in r):
                raise ValueError('Invalid reflection spectrum')
            values = [-10*math.log10(max(v,1e-12)) for v in r]
            spectra[f'return_loss_input_{input_id}_db'] = values
        if coefficients:
            def z(v): return complex(v['real'],v['imag']) if isinstance(v,dict) else complex(v)
            values=[]
            for b,c in zip(coefficients[bar], coefficients[cross]):
                b,c=z(b),z(c)
                if min(abs(b),abs(c)) < 1e-8:
                    raise ValueError('Phase undefined at vanishing transmitted amplitude')
                angle=cmath.phase(c*b.conjugate())-math.radians(phase_target_deg)
                values.append(abs(math.degrees(math.atan2(math.sin(angle),math.cos(angle)))))
            if len(values)!=len(wls): raise ValueError('Phase spectrum length mismatch')
            spectra[f'phase_error_input_{input_id}_deg']=values
    for metric, keys, worst in [
        ('return_loss_db',['return_loss_input_1_db','return_loss_input_2_db'],min),
        ('phase_error_deg',['phase_error_input_1_deg','phase_error_input_2_deg'],max)]:
        if all(k in spectra for k in keys):
            spectra[metric]=[worst(spectra[k][i] for k in keys) for i in range(len(wls))]
    for metric in ('insertion_loss_db','return_loss_db','phase_error_deg'):
        if metric in spectra:
            values=spectra[metric]
            if any(not math.isfinite(v) for v in values): raise ValueError('Nonfinite metrics')
            result[metric]=values[center]
            result[metric+'_worst']=(min if metric=='return_loss_db' else max)(values)
    result['metric_definitions']={'insertion_loss_db':'worst individual branch -10log10(T)',
        'excess_loss_db':'-10log10(sum two output transmissions)',
        'imbalance_db':'absolute output power ratio in dB',
        'port_mapping':{'input1':['T31','T41'],'input2':['T42','T32']}}
    return result
