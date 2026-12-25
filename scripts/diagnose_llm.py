"""Measure API/model latency without printing keys, prompts or model reasoning."""
import argparse
import json
import math
import time
from pathlib import Path

import httpx
from rag.orchestration.config import load_lc_settings
from rag.orchestration.errors import redact


def probe(client, settings, prompt, *, stream=True, read_timeout=60, emit=print):
    start=time.monotonic()
    last_progress=start
    tag_tail=""
    result={'workspace':settings.anythingllm_workspace,'stream':stream,'prompt_chars':len(prompt),
            'stage':'starting','events':0,'content_chars':0,'reasoning_chars':0}
    def elapsed():return round(time.monotonic()-start,3)
    def trace(name,info):
        # Keep event names/timing only; info may include authentication headers.
        if name.endswith('connect_tcp.complete'):
            result['tcp_connected_s']=elapsed()
        elif name.endswith('start_tls.complete'):
            result['tls_ready_s']=elapsed()
        elif name.endswith('send_request_body.complete'):
            result['request_sent_s']=elapsed();result['stage']='awaiting_headers'
    try:
        timeout=httpx.Timeout(read_timeout,connect=10)
        with client.stream('POST',settings.llm_api_base.rstrip('/')+'/chat/completions',
                headers={'Authorization':'Bearer '+settings.llm_api_key},
                json={'model':settings.anythingllm_workspace or settings.llm_model,
                      'messages':[{'role':'user','content':prompt}],'stream':stream},
                timeout=timeout,extensions={'trace':trace}) as response:
            result.update(http_status=response.status_code,headers_s=elapsed(),stage='awaiting_body',
                          content_type=response.headers.get('content-type',''))
            emit(f"HTTP {response.status_code}: headers sau {result['headers_s']}s, {result['content_type']}")
            if response.status_code!=200:
                result['status']='http_error'
                return result
            if not stream or 'text/event-stream' not in result['content_type']:
                response.read()
                result['body_complete_s']=elapsed()
                result['status']='non_stream_response' if stream else 'completed'
                # Never print the raw body: it may contain reasoning or an upstream error.
                return result
            result['stage']='awaiting_first_event'
            for line in response.iter_lines():
                if elapsed()>600:raise TimeoutError('Diagnostic deadline exceeded')
                if not line.startswith('data:'):continue
                data=line[5:].strip()
                result['events']+=1
                if 'first_event_s' not in result:
                    result['first_event_s']=elapsed();emit(f"SSE event đầu: {elapsed()}s")
                if data=='[DONE]':result['done']=True;break
                try:payload=json.loads(data)
                except ValueError:
                    result['malformed_events']=result.get('malformed_events',0)+1;continue
                if payload.get('error'):
                    result['status']='sse_error';break
                for choice in payload.get('choices',[]):
                    delta=choice.get('delta') or {}
                    content=delta.get('content') or ''
                    reasoning=delta.get('reasoning_content') or delta.get('reasoning') or ''
                    # <think> embedded in content cannot be reliably separated here.
                    tags=tag_tail+content
                    if '<think>' in tags:result['thinking_tag_seen']=True
                    if '</think>' in tags:result['thinking_close_tag_seen']=True
                    tag_tail=tags[-16:]
                    result['content_chars']+=len(content)
                    result['reasoning_chars']+=len(reasoning)
                    if (content or reasoning) and 'first_token_s' not in result:
                        result['first_token_s']=elapsed();emit(f"Token đầu: {elapsed()}s (ẩn nội dung)")
                    if choice.get('finish_reason'):result['finish_reason']=choice['finish_reason']
                result['stage']='receiving_events'
                if time.monotonic()-last_progress>=15:
                    emit(f"Đang nhận stream: {elapsed()}s, {result['events']} events, {result['content_chars']} ký tự content (ẩn nội dung)")
                    last_progress=time.monotonic()
            if 'status' not in result:
                result['status']='completed' if result.get('done') or result.get('finish_reason') else 'incomplete_stream'
            result['stage']='finished'
    except Exception as exc:
        result.update(status='failed',error_type=type(exc).__name__,error=redact(exc))
    finally:
        result['elapsed_s']=elapsed()
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chat',action='store_true',help='Gửi đúng một request chat kiểm tra')
    parser.add_argument('--no-stream',action='store_true')
    parser.add_argument('--read-timeout',type=float,default=60)
    parser.add_argument('--prompt',default='Reply with exactly one word: OK')
    parser.add_argument('--output',default='data/processed/llm-diagnostic.json')
    args=parser.parse_args()
    if not math.isfinite(args.read_timeout) or args.read_timeout<=0:parser.error('read-timeout must be finite and positive')
    settings=load_lc_settings()
    if not settings.llm_api_key or not settings.llm_api_base:parser.error('Thiếu API base/key trong .env')
    report={}
    with httpx.Client(timeout=15) as client:
        start=time.monotonic()
        try:
            response=client.get(settings.llm_api_base.rstrip('/')+'/models',
                                headers={'Authorization':'Bearer '+settings.llm_api_key})
            report['models']={'http_status':response.status_code,'elapsed_s':round(time.monotonic()-start,3)}
            if response.status_code==200:
                report['models']['ids']=[m['id'] for m in response.json().get('data',[])]
        except Exception as exc:report['models']={'error_type':type(exc).__name__,'error':redact(exc),'elapsed_s':round(time.monotonic()-start,3)}
        print(json.dumps(report['models'],ensure_ascii=False),flush=True)
        if args.chat:
            if 'ids' not in report['models']:
                report['chat']={'status':'skipped','reason':'models_unavailable'}
                print('Chưa lấy được /models; chưa thể kiểm tra workspace. Chưa gửi chat.',flush=True)
                if report['models'].get('error_type') in ('ConnectTimeout','ConnectError'):
                    print('Chưa kết nối được API: kiểm tra HTTPS 443, Tailscale Serve/proxy và firewall trên host.',flush=True)
            elif settings.anythingllm_workspace not in report['models']['ids']:
                report['chat']={'status':'skipped','reason':'workspace_not_in_models'}
                print('API đã trả danh sách nhưng workspace đang chọn không có trong danh sách; kiểm tra LC_ANYTHINGLLM_WORKSPACE và quyền key.',flush=True)
            else:
                print('Đang đo chat; không tự retry...',flush=True)
                report['chat']=probe(client,settings,args.prompt,stream=not args.no_stream,read_timeout=args.read_timeout,
                                     emit=lambda text:print(text,flush=True))
    path=Path(args.output);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps(report,ensure_ascii=False,indent=2));print('Saved:',path)
    if 'ids' not in report['models'] or report.get('chat',{}).get('status') in ('failed','http_error','sse_error','incomplete_stream','skipped'):raise SystemExit(1)


if __name__=='__main__':main()
