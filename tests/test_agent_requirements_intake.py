import hashlib
import json
from dataclasses import asdict

import pytest
from rag.orchestration.requirements import RequirementsIntake, EXAMPLE_SPEC
from rag.orchestration.design_contract import DesignContract


def intake(agent_mode=True):
    result = RequirementsIntake(None, agent_mode=agent_mode)
    result.values = {k:v for k,v in EXAMPLE_SPEC.items() if k not in ('mmi_width_um','wg_width_nm')}
    return result


def test_agent_geometry_missing_is_starting_point_not_confirmed_requirement():
    r = intake()
    r.field_questions = {'wg_width_nm':'What width?', 'mmi_width_um':'What MMI width?'}
    assert not r.missing
    spec, receipt = r.confirm()
    assert spec.device['wg_width_nm'] == 500
    assert 'wg_width_nm' not in receipt['values']
    assert 'wg_width_nm' not in receipt['sources']
    assert receipt['spec_sha256'] == hashlib.sha256(json.dumps(asdict(spec),sort_keys=True).encode()).hexdigest()
    contract=DesignContract.from_spec(spec, receipt)
    assert 'wg_width_nm' not in contract.locked_geometry
    assert contract.validate_candidate({'wg_width_nm':1200,'input_offset_um':.75,'output_offset_um':.75})


def test_explicit_geometry_is_locked_in_agent_contract():
    r=intake()
    r.values['wg_width_nm']=500.
    r.sources['wg_width_nm']={'kind':'user','quote':'waveguide 500 nm'}
    spec,receipt=r.confirm()
    with pytest.raises(ValueError,match='User-locked'):
        DesignContract.from_spec(spec,receipt).validate_candidate({'wg_width_nm':1200})


def test_legacy_intake_still_requires_geometry_and_agent_materials_required():
    assert set(intake(False).missing)=={'wg_width_nm','mmi_width_um'}
    r=intake(); del r.values['core_index']
    with pytest.raises(ValueError,match='CTKT'): r.confirm()


def test_semantic_conflict_still_blocks_agent_confirmation():
    r=intake();r.questions=['Which material is actually intended?']
    with pytest.raises(ValueError):r.confirm()
