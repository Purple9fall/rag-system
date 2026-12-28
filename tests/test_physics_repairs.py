from types import SimpleNamespace
import pytest
from rag.orchestration.eda.technology import TechnologyStack
from rag.orchestration.eda.experiments import sweep,train_surrogate,tolerance_cases,compare_candidates
from rag.orchestration.eda.spec import DesignSpec
from rag.orchestration.design_contract import DesignContract
from rag.orchestration.eda.simulators import SyntheticMMISimulator
from rag.orchestration.usage import TrackedModel
from rag.orchestration.design_verification import plan

def test_unconfirmed_stack_cannot_run():
    t=TechnologyStack()
    assert t.core_material=='SiN' and t.core_thickness_nm==350 and t.box_thickness_um==6
    with pytest.raises(ValueError,match='unresolved'):t.validate_reduction({'core_index':2.85,'cladding_index':1.444})

def test_verification_has_independent_time_and_spectral_jobs():
    jobs=plan({'resolution':20,'pml_um':1.,'dft_time':400.,'num_wavelengths':21},extended=True)
    assert len(jobs)==5
    assert jobs[3]['params']['dft_time']==800
    assert jobs[4]['params']['num_wavelengths']==101

def test_doe_surrogate_and_explicit_tolerances(tmp_path):
    s=DesignSpec();c=DesignContract.from_spec(s,{})
    rows=sweep(c,{'mmi_width_um':[3.,3.5,4.,4.5],'mmi_length_um':[18.,20.,22.,24.]},SyntheticMMISimulator(),s,tmp_path,budget=16,power_scope='flux')
    m=train_surrogate(rows)
    assert m['RMSE']>=0 and set(m['train_ids']).isdisjoint(m['test_ids'])
    assert len(tolerance_cases(c.initial_candidate(),{'mmi_width_um':[-.01,0,.01],'wg_width_nm':[-10,10]}))==6
    with pytest.raises(ValueError,match='Thickness'):tolerance_cases(c.initial_candidate(),{'core_thickness_nm':[-1,1],'mmi_width_um':[-.01,.01]})
    assert compare_candidates({'nominal':rows})['robust_candidate']=='nominal'
    with pytest.raises(ValueError,match='leak'):train_surrogate(rows+[rows[0]])

def test_usage_provider_reporting():
    class M:
        def invoke(self,p):return SimpleNamespace(usage_metadata={'input_tokens':10,'output_tokens':5,'total_tokens':15})
    m=TrackedModel(M(),'design');m.invoke('ignored')
    assert m.usage['total_tokens']==15

def test_bo_learns_width_and_keeps_compatible_history():
    from rag.orchestration.eda.optimizer import propose,OptimizerConfig
    start={'mmi_width_um':4.,'mmi_length_um':20.,'core_index':2.85}
    bounds={'mmi_width_um':[3.,5.],'mmi_length_um':[18.,24.]}
    history=[{'params':start,'status':'ok','objective':2.},
        {'params':{**start,'mmi_width_um':3.5},'status':'ok','objective':1.}]
    params,meta=propose(history,start,bounds,2,OptimizerConfig(initial_points=2))
    assert meta['phase']=='bayes' and meta['training_points']==2
    assert 3<=params['mmi_width_um']<=5
    # Material-incompatible observations cannot train the same GP.
    history.append({'params':{**start,'core_index':1.8},'status':'ok','objective':0.})
    _,meta=propose(history,start,bounds,3,OptimizerConfig(initial_points=2))
    assert meta['training_points']==2

def test_technology_application_and_conflicting_user_constraints(tmp_path):
    import json
    from rag.orchestration.eda.technology import apply_technology
    tech=TechnologyStack(name='test_only',upper_cladding='SiO2',polarization='TE0',material_source='test-data',
        effective_index=1.9,effective_cladding_index=1.44,calibration_source='test-mode',
        polarization_mapping_source='test-mapping',loss_definition='excess_total',confirmed=True)
    path=tmp_path/'technology.json';path.write_text(tech.model_dump_json())
    s=DesignSpec();receipt={'sources':{'core_index':{'kind':'user'}}}
    with pytest.raises(ValueError,match='conflicts'):apply_technology(s,receipt,path)
    apply_technology(s,{'sources':{}},path)
    assert s.device['core_index']==1.9 and s.device['technology']['core_thickness_nm']==350
    mentor=tech.model_copy(update={'name':'mentor_sin350'})
    path.write_text(mentor.model_dump_json())
    with pytest.raises(ValueError,match='0.2'):apply_technology(DesignSpec(),{},path)
