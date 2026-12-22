import os

from dotenv import load_dotenv
from tavily import TavilyClient
from rag.config import load_settings
from rag.generation.answer import build_llm

load_dotenv(".env")

question = "How does a 2x2 MMI coupler work?"
client = TavilyClient(api_key=os.environ["TAVILY_API_KEY"])

response = client.search(
    query=question,
    search_depth="basic",
    max_results=5,
    include_answer=False,
)

for index, item in enumerate(response["results"], start=1):
    print(f"[{index}] {item['title']}")
    print(item["url"])
    print(item["content"][:500], "\n")

context = "\n\n".join(
    f"[W{i}] {item['title']}\nURL: {item['url']}\n"
    f"Nội dung: {item['content'][:1800]}"
    for i, item in enumerate(response["results"], start=1)
)
print("\n=== CONTEXT GỬI CHO LLM ===")
print(context)
print("=== HẾT CONTEXT ===\n")
prompt = f"""Trả lời câu hỏi chỉ dựa trên NGUỒN WEB dưới đây.
Trích dẫn [W1], [W2]... ngay sau mỗi kết luận được nguồn hỗ trợ.
Nếu đoạn nguồn thiếu công thức hoặc điều kiện thiết kế, hãy nói rõ,
không tự bổ sung giá trị còn thiếu.

NGUỒN WEB:
{context}

CÂU HỎI: {question}

TRẢ LỜI BẰNG TIẾNG VIỆT:"""

llm = build_llm(load_settings().llm_model)
print("\n=== CÂU TRẢ LỜI TỪ WEB ===")
print(llm.complete(prompt).text.strip())