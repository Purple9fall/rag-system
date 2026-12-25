import importlib.util
from pathlib import Path
from types import SimpleNamespace
import httpx


def test_failed_stage_identified_and_wrappers_restored():
    spec=importlib.util.spec_from_file_location('diag_rag',Path('scripts/diagnose_rag.py'))
    app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)
    encoder=SimpleNamespace(encode_query=lambda q:'vectors')
    vectors=SimpleNamespace(hybrid_search=lambda q,d,n:[])
    metadata=SimpleNamespace(get_chunks=lambda ids:{})
    def timeout(*a):raise httpx.ReadTimeout('timeout')
    reranker=SimpleNamespace(rerank=timeout)
    original=encoder.encode_query
    def search(query):
        encoder.encode_query(query);vectors.hybrid_search(None,None,5);metadata.get_chunks([]);reranker.rerank(None,None,None)
    funnel=SimpleNamespace(encoder=encoder,vectors=vectors,metadata=metadata,reranker=reranker,search=search)
    result=app.diagnose(funnel,'test',emit=lambda _:None)
    assert result['status']=='failed'
    assert [(s['stage'],s['status']) for s in result['stages']]==[('embedding_dense_sparse','ok'),('qdrant_hybrid','ok'),('postgres_chunks','ok'),('rerank','failed')]
    assert encoder.encode_query is original and reranker.rerank is timeout
