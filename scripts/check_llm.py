"""Check AnythingLLM workspace routing and Qwen chat without exposing the API key."""
import argparse
import json
import time
import httpx
from rag.orchestration.config import load_lc_settings
from rag.orchestration.errors import redact, connection_hint
from rag.orchestration.llm import build_chat_model


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chat',action='store_true')
    parser.add_argument('--workspace-info',action='store_true',help='Đọc model/provider của workspace (cần quyền workspace)')
    parser.add_argument('--timeout',type=float,default=120,help='Thời gian chờ chat tối đa (giây)')
    args=parser.parse_args()
    if args.timeout <= 0: parser.error('--timeout must be positive')
    settings=load_lc_settings()
    if not settings.llm_api_base or '/api/docs' in settings.llm_api_base:
        raise SystemExit('LC_LLM_API_BASE phải là API base, ví dụ https://HOST/api/v1/openai; không dùng /api/docs/.')
    if not settings.llm_api_key:
        raise SystemExit('Thêm LC_LLM_API_KEY vào .env trước khi kiểm tra.')
    try:
        with httpx.Client(timeout=30) as client:
            res=client.get(settings.llm_api_base.rstrip('/')+'/models',
                           headers={'Authorization':'Bearer '+settings.llm_api_key})
            res.raise_for_status()
            models=[m['id'] for m in res.json().get('data',[])]
        print('Workspace/model IDs:',json.dumps(models,ensure_ascii=False))
        if settings.anythingllm_workspace not in models:
            raise SystemExit('Đặt LC_ANYTHINGLLM_WORKSPACE bằng một ID phía trên; workspace đó phải dùng Qwen3.5-4B ở server.')
        print('Workspace đang chọn:',settings.anythingllm_workspace,flush=True)
        if args.workspace_info:
            base=settings.llm_api_base.rstrip('/').removesuffix('/openai')
            with httpx.Client(timeout=30) as client:
                res=client.get(base+'/workspace/'+settings.anythingllm_workspace,
                               headers={'Authorization':'Bearer '+settings.llm_api_key})
                res.raise_for_status()
                workspaces=res.json().get('workspace',[])
                if isinstance(workspaces,dict):workspaces=[workspaces]
                for workspace in workspaces:
                    print('Workspace routing:', {k:workspace.get(k) for k in ('slug','chatProvider','chatModel')})
                    if not workspace.get('chatModel'):
                        print('Workspace dùng cấu hình model global; /models không xác nhận model nền là Qwen.')
        if args.chat:
            print(f'Đang gọi chat workspace {settings.anythingllm_workspace!r}; chờ tối đa {args.timeout:g} giây...',flush=True)
            started=time.monotonic()
            response=build_chat_model(settings,timeout=args.timeout).invoke([('human','Trả lời đúng một từ: OK')])
            print(f'Chat response ({time.monotonic()-started:.1f}s):',response.content)
    except httpx.HTTPStatusError as exc:
        status=exc.response.status_code
        if status==404:
            raise SystemExit(f'LLM API HTTP 404 tại {exc.request.url.path}; kiểm tra LC_LLM_API_BASE (AnythingLLM: /api/v1/openai), không phải URL Swagger /api/docs/.')
        if status in (401,403):
            raise SystemExit(f'LLM API HTTP {status}; kiểm tra API key, scope openai và quyền workspace.')
        raise SystemExit(f'LLM API HTTP {status}; kiểm tra trạng thái server và endpoint.')
    except Exception as exc:
        hint=connection_hint(exc)
        if hint: raise SystemExit(hint)
        if 'timeout' in type(exc).__name__.lower():
            raise SystemExit('Chat quá thời gian chờ. /models hoạt động nhưng inference chưa trả lời; kiểm tra model/provider và log AnythingLLM trên máy host. Không tự retry.')
        raise SystemExit(f'{type(exc).__name__}: {redact(exc)}')

if __name__=='__main__':main()
