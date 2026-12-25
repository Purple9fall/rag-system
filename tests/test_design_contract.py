import pytest
from rag.orchestration.design_contract import DesignContract, Hypothesis
from rag.orchestration.eda.spec import DesignSpec


def test_assumed_width_is_free_but_user_width_is_locked():
    spec = DesignSpec()
    c = DesignContract.from_spec(spec, {'sources': {'wg_width_nm': {'kind': 'accepted_engineering_assumption'}}})
    assert c.validate_candidate({'wg_width_nm': 1200, 'input_offset_um': .75, 'output_offset_um': .75})['wg_width_nm'] == 1200
    locked = DesignContract.from_spec(spec, {'sources': {'wg_width_nm': {'kind': 'user'}}})
    with pytest.raises(ValueError, match='User-locked'): locked.validate_candidate({'wg_width_nm': 1200})


def test_legacy_geometry_conservative_and_contract_immutable():
    c = DesignContract.from_spec(DesignSpec())
    with pytest.raises(ValueError, match='User-locked'): c.validate_candidate({'wg_width_nm': 1200})
    c.requirements['max_excess_loss_db'] = 99
    c.materials['core_index'] = 9
    assert c.requirements['max_excess_loss_db'] == 1
    assert c.materials['core_index'] == 2.85
    with pytest.raises(ValueError): c.requirements_json = '{}'


def test_material_and_measurement_change_rejected_but_verification_allowed():
    c = DesignContract.from_spec(DesignSpec(), {'sources': {}})
    with pytest.raises(ValueError, match='Material'): c.validate_candidate({'core_index': 3})
    with pytest.raises(ValueError, match='configuration'): c.validate_candidate({'resolution': 40})
    assert c.validate_candidate({'resolution': 40}, verification=True)['resolution'] == 40
    with pytest.raises(ValueError): c.validate_candidate({'wg_width_nm': 4000})
    with pytest.raises(ValueError): c.validate_candidate({'max_excess_loss_db': 9})


def test_unreferenced_hypothesis_requires_measurable_experiment():
    h = Hypothesis(statement='Wider aperture may reduce mismatch', experiment='Vary only access width',
                   expected_metric='modal_excess_loss_db', expected_direction='decrease', success_threshold=.1)
    assert h.evidence_refs == () and h.status == 'untested'
    with pytest.raises(ValueError): Hypothesis(statement='Try wider')
