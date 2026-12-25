"""Manual MMI form contract; defaults match the public Meep helper/CLI."""
from inspect import signature

from rag.integrations.meep_tools import run_meep_mmi_2x2
from rag.orchestration.eda.parameters import MMIParameters

MANUAL = 'MMI — mô phỏng thủ công'
LABELS = {
    'mmi_length_um': 'Chiều dài MMI L (µm)',
    'mmi_width_um': 'Chiều rộng MMI W (µm)',
    'wg_width_nm': 'Chiều rộng waveguide (nm)',
    'input_offset_um': 'Offset đầu vào (µm)',
    'output_offset_um': 'Offset đầu ra (µm)',
    'port_length_um': 'Chiều dài port (µm)',
    'wavelength_min_um': 'Bước sóng nhỏ nhất (µm)',
    'wavelength_max_um': 'Bước sóng lớn nhất (µm)',
    'num_wavelengths': 'Số điểm bước sóng',
    'core_index': 'Chiết suất lõi hiệu dụng 2D',
    'cladding_index': 'Chiết suất cladding',
    'resolution': 'Độ phân giải (pixel/µm)',
    'pml_um': 'Độ dày PML (µm)',
    'compute_transmission_matrix': 'Tính ma trận truyền phức',
    'save_plot': 'Lưu hình kết quả',
}


def defaults():
    parameters = signature(run_meep_mmi_2x2).parameters
    return {name: parameters[name].default if name in parameters else True for name in LABELS}


def parse_form(values):
    """Require every displayed field; reject unknown fields and non-finite numbers."""
    if set(values) != set(LABELS):
        raise ValueError('Cần nhập đầy đủ và đúng danh sách thông số MMI 2×2.')
    parsed = {}
    for name, value in values.items():
        if name in ('compute_transmission_matrix', 'save_plot'):
            if not isinstance(value, bool):
                raise ValueError(f'{name} phải là true/false')
            parsed[name] = value
        elif name in ('num_wavelengths', 'resolution'):
            parsed[name] = int(str(value))
        else:
            if isinstance(value, bool):
                raise ValueError(f'{name} phải là số')
            parsed[name] = float(value)
    return MMIParameters.model_validate(parsed).model_dump()


def form_rows():
    schema = MMIParameters.model_json_schema()['properties']
    rows = []
    for name, value in defaults().items():
        rules = schema[name]
        unit = 'µm' if name.endswith('_um') else ('nm' if name.endswith('_nm') else '—')
        if name == 'resolution':
            unit = 'pixel/µm'
        rows.append({'name': name, 'label': LABELS[name], 'unit': unit,
                     'value': value, 'kind': rules['type'],
                     'min': rules.get('minimum'), 'max': rules.get('maximum'),
                     'exclusiveMin': rules.get('exclusiveMinimum')})
    return rows
