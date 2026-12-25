from rag.orchestration.plots import attach_solver_figures


def test_synthetic_does_not_invent_fields(tmp_path):
    text=attach_solver_figures({'run_metadata':{'simulator':'synthetic'},'history':[]},tmp_path)
    assert 'không giải trường Maxwell' in text and not (tmp_path/'solver_figures').exists()


def test_meep_actual_images_copied_and_report_best_first(tmp_path):
    source=tmp_path/'source';source.mkdir()
    image=source/'mmi_2x2_results.png';image.write_bytes(b'original solver artifact')
    rows=[{'iteration':i,'status':'ok','meta':{'job_id':f'job{i}','local_artifacts':[str(image)]}} for i in range(2)]
    state={'run_metadata':{'simulator':'meep'},'history':rows,'best':{'iteration':1}}
    out=tmp_path/'campaign';out.mkdir()
    text=attach_solver_figures(state,out)
    assert text.index('Lượt 2')<text.index('Lượt 1')
    assert len(list((out/'solver_figures').glob('*.png')))==2
    assert all(p.read_bytes()==image.read_bytes() for p in (out/'solver_figures').glob('*.png'))
    assert 'solver_figures/' in text


def test_missing_artifact_is_reported_without_fabrication(tmp_path):
    state={'run_metadata':{'simulator':'meep'},'history':[{'iteration':0,'status':'ok','meta':{'local_artifacts':['/missing/figure.png']}}]}
    assert 'Chưa có ảnh trường Meep' in attach_solver_figures(state,tmp_path)
