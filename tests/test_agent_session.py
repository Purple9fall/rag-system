from types import SimpleNamespace
import json
import pytest
from rag.orchestration.agent_session import AgentDesignSession
from rag.orchestration.eda.spec import DesignSpec
from rag.orchestration.eda.simulators import SyntheticMMISimulator

class Model:
    def __init__(self,actions): self.actions=iter(actions); self.calls=0
    def invoke(self,prompt):
        self.calls+=1
        return SimpleNamespace(content=json.dumps(next(self.actions)))

class Retrieval:
    def invoke(self,q): return [SimpleNamespace(page_content='Experimental context',metadata={})]

def action(a,**kw):return {'action':a,'justification':'Public decision',**kw}
def proposal():
    return action('propose',params={'mmi_length_um':21,'input_offset_um':.75,'output_offset_um':.75,'wg_width_nm':1200},
        hypothesis={'statement':'Wider port reduces loss','experiment':'Change port width and run solver',
                    'expected_metric':'excess_loss_db','expected_direction':'at_most','success_threshold':.5})

def test_direct_agent_handoff_and_no_false_verification(tmp_path):
    model=Model([action('research',query='MMI'),action('finish'),proposal(),action('verify',trial_id=0),action('finish')])
    session=AgentDesignSession(DesignSpec(),requirements={},llm=model,retriever=Retrieval(),
        simulator=SyntheticMMISimulator(),root=tmp_path,max_iterations=4,power_scope='flux')
    result=session.advance()
    assert result['solver_calls']==4
    assert result['status']=='budget_exhausted_unverified'
    assert not result['verification'][0]['verified']
    assert [e['role'] for e in session.team.events]==['requirements','research','design','review']
    assert result['history'][0]['params']['wg_width_nm']==1200
    assert (session.folder/'history.json').exists()

def test_unknown_remote_stops_without_retry(tmp_path):
    class Lost:
        def simulate(self,p):raise TimeoutError('lost response')
    model=Model([action('finish'),proposal()])
    s=AgentDesignSession(DesignSpec(),requirements={},llm=model,retriever=Retrieval(),simulator=Lost(),root=tmp_path)
    result=s.advance()
    assert result['solver_calls']==1
    assert result['status']=='solver_state_unknown'
    assert len(result['history'])==1

def test_cancel_before_solver(tmp_path):
    model=Model([action('finish'),proposal()])
    s=AgentDesignSession(DesignSpec(),requirements={},llm=model,retriever=Retrieval(),simulator=SyntheticMMISimulator(),root=tmp_path,approve=lambda p:False)
    assert s.advance()['status']=='aborted'
    assert s.state['solver_calls']==0
