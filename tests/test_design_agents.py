import json
from types import SimpleNamespace
import pytest
from rag.orchestration.design_agents import AgentTeam, AgentAction

class Model:
    def __init__(self, *responses): self.responses=iter(responses); self.calls=0
    def invoke(self, prompt):
        self.calls+=1
        return SimpleNamespace(content=next(self.responses))

def proposal(**updates):
    data=dict(action='propose', justification='Test access coupling', params={'wg_width_nm':1200},
              hypothesis=dict(statement='Wider access may reduce mismatch',experiment='Change only width; compare mode powers',expected_metric='modal_excess_loss_db',expected_direction='at_most',success_threshold=0.5))
    data.update(updates)
    return json.dumps(data)

def test_unreferenced_hypothesis_is_valid():
    team=AgentTeam(Model(proposal()))
    action=team.decide('design', {'evidence':[]})
    assert action.hypothesis.evidence_refs==()
    assert team.events[0]['decision']['action']=='propose'

def test_repair_once_and_no_raw_thinking_saved():
    model=Model('bad JSON', '<think>hidden</think>'+proposal())
    team=AgentTeam(model)
    team.decide('design', {})
    assert model.calls==2 and 'hidden' not in json.dumps(team.events)

def test_bad_output_exhausts_bounded_repair():
    model=Model('{}','{}')
    with pytest.raises(ValueError,match='after one repair'): AgentTeam(model).decide('design',{})
    assert model.calls==2

@pytest.mark.parametrize('role',['requirements','research','review'])
def test_roles_cannot_propose(role):
    with pytest.raises(ValueError): AgentTeam(Model(proposal(),proposal())).decide(role,{})

def test_fabricated_citation_rejected():
    text=proposal(evidence_refs=['invented'])
    with pytest.raises(ValueError): AgentTeam(Model(text,text)).decide('design',{'evidence':[{'ref':'E1'}]})

def test_verification_is_request_not_certification():
    with pytest.raises(ValueError): AgentAction.model_validate(dict(action='finish',justification='done',passed=True))
    action=AgentTeam(Model('{"action":"verify","trial_id":0,"justification":"Need grid check"}')).decide('review',{})
    assert action.trial_id==0

def test_role_model_routing():
    model=Model('{"action":"finish","justification":"No further evidence"}')
    AgentTeam({'research':model}).decide('research',{})
    assert model.calls==1

def test_bounded_bo_steps():
    with pytest.raises(ValueError): AgentAction(action='optimize',justification='refine',bounds={'length':(1,2)},steps=4)
