"""Run the same retrieval funnel as chat.py, recording each stage without generation."""
import argparse
import json
import time
from pathlib import Path
from rag.config import load_settings
from rag.factory import build_funnel
from rag.orchestration.errors import redact


def diagnose(funnel, query, emit=print):
    stages=[]
    def wrap(obj,name,label):
        original=getattr(obj,name)
        def measured(*args,**kwargs):
            start=time.monotonic();entry={'stage':label,'status':'running'};stages.append(entry)
            emit('Đang chạy: '+label)
            try:
                value=original(*args,**kwargs);entry['status']='ok';return value
            except Exception as exc:
                entry.update(status='failed',error_type=type(exc).__name__,error=redact(exc));raise
            finally:
                entry['elapsed_s']=round(time.monotonic()-start,3)
                emit(f"{label}: {entry['status']} ({entry['elapsed_s']}s)")
        setattr(obj,name,measured)
        return obj,name,original
    patched=[]
    report={'query':query,'stages':stages}
    try:
        for obj,name,label in [(funnel.encoder,'encode_query','embedding_dense_sparse'),
                                (funnel.vectors,'hybrid_search','qdrant_hybrid'),
                                (funnel.metadata,'get_chunks','postgres_chunks')]:
            patched.append(wrap(obj,name,label))
        if funnel.reranker:patched.append(wrap(funnel.reranker,'rerank','rerank'))
        result=funnel.search(query)
        report.update(status='ok',returned=len(result.candidates),sources=[{'file_name':c.file_name,'chunk_index':c.chunk_index} for c in result.candidates])
    except Exception as exc:report.update(status='failed',error_type=type(exc).__name__,error=redact(exc))
    finally:
        for obj,name,original in patched:setattr(obj,name,original)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--query',default='MMI 2x2 50:50 excess loss imbalance insertion loss phase error return loss bandwidth')
    parser.add_argument('--output',default='data/processed/rag-diagnostic.json')
    args=parser.parse_args()
    try:
        print('Khởi tạo cùng build_funnel như chat.py...',flush=True)
        funnel=build_funnel(load_settings())
        report=diagnose(funnel,args.query,emit=lambda s:print(s,flush=True))
    except Exception as exc:report={'status':'failed','stage':'initialization','error_type':type(exc).__name__,'error':redact(exc)}
    path=Path(args.output);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps(report,ensure_ascii=False,indent=2));print('Saved:',path)
    if report['status']!='ok':raise SystemExit(1)


if __name__=='__main__':main()
