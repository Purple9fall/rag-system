"""Chan doan LLM API: python scripts/check_llm.py

In ra cau hinh dang dung, danh sach model ma API tra ve va phan hoi tho cua
loi (neu co), de biet LLM_API_BASE hay LLM_MODEL bi sai.
"""
import json
import os
import urllib.error
import urllib.request

from rag.config import load_settings


def call(method: str, url: str, key: str, body: dict | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001
        return None, repr(exc)


def main() -> None:
    settings = load_settings()
    base = os.getenv("LLM_API_BASE", "")
    key = os.getenv("LLM_API_KEY", "") or os.getenv("OPENAI_API_KEY", "")
    model = settings.llm_model

    masked = f"{key[:4]}...{key[-4:]} (dai {len(key)})" if len(key) > 8 else repr(key)
    print("LLM_API_BASE =", repr(base))
    print("LLM_MODEL    =", repr(model))
    print("LLM_API_KEY  =", masked)

    if not base.strip():
        print("\nLLM_API_BASE dang trong, code se goi OpenAI chinh hang. Hay dien LLM_API_BASE.")
        return

    root = base.strip().rstrip("/") + "/"

    print(f"\n[1] GET {root}models")
    status, text = call("GET", root + "models", key)
    print("HTTP", status)
    if status == 200:
        try:
            ids = [m["id"].removeprefix("models/") for m in json.loads(text).get("data", [])]
        except Exception:  # noqa: BLE001
            ids = []
        print(f"Model '{model}' co trong danh sach:", model in ids)
        print("Cac model lien quan:", [i for i in ids if "flash" in i][:20])
    else:
        print(text[:600])

    print(f"\n[2] POST {root}chat/completions")
    body = {"model": model, "messages": [{"role": "user", "content": "Trả lời đúng một từ: ok"}]}
    status, text = call("POST", root + "chat/completions", key, body)
    print("HTTP", status)
    print(text[:800])


if __name__ == "__main__":
    main()
