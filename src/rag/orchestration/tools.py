"""Tool của LangChain: tri thức (bọc ToolBox) và EDA (công thức, mô phỏng)."""
from __future__ import annotations

from typing import Any

from langchain_core.tools import BaseTool, tool

from .eda.constraints import FabConstraints, check_candidate
from .eda.formulas import estimate_mmi
from .eda.spec import DEFAULT_DEVICE, DesignSpec, evaluate_spec


def build_knowledge_tools(toolbox: Any) -> list[BaseTool]:
    """Bọc KnowledgeToolBox để giữ mã nguồn [S#] trong phiên."""

    @tool(response_format="content_and_artifact")
    def search_pic_knowledge(query: str, tags: list[str] | None = None, top_k: int = 5) -> tuple[str, dict]:
        """Tìm đoạn tài liệu Photonic IC (MMI, SiN, FDTD/EME, Lumerical...) trong kho RAG.
        Viết query bằng tiếng Anh. `tags` (tuỳ chọn) lọc theo topic, ví dụ ["mmi_coupler"].
        Mỗi kết quả có mã [S#] để trích dẫn; đoạn gắn [CHỈ ABSTRACT] chỉ là tóm tắt bài báo."""
        return toolbox.run("search_documents", {"query": query, "tags": tags, "top_k": top_k}), {"sources": dict(toolbox.sources)}

    @tool(response_format="content_and_artifact")
    def list_pic_documents(tag: str | None = None, file_type: str | None = None) -> tuple[str, dict]:
        """Liệt kê tài liệu trong kho (tên file, loại, tag, số chunk). Dùng để biết tag hợp lệ."""
        return toolbox.run("list_documents", {"tag": tag, "file_type": file_type}), {"sources": dict(toolbox.sources)}

    @tool(response_format="content_and_artifact")
    def read_chunk_context(ref: str, window: int = 1) -> tuple[str, dict]:
        """Đọc các đoạn liền trước/sau một nguồn đã tìm thấy (ref dạng 'S3') khi đoạn bị cắt ngang."""
        return toolbox.run("read_context", {"ref": ref, "window": window}), {"sources": dict(toolbox.sources)}

    return [search_pic_knowledge, list_pic_documents, read_chunk_context]


def build_eda_tools(
    simulator: Any,
    spec: DesignSpec | None = None,
    constraints: FabConstraints | None = None,
) -> list[BaseTool]:
    spec = spec or DesignSpec()
    constraints = constraints or FabConstraints()

    @tool
    def estimate_mmi_geometry(
        width_um: float,
        core_index: float,
        wavelength_um: float = 1.55,
        cladding_index: float | None = None,
        interference: str = "paired",
    ) -> dict:
        """Ước lượng giải tích cho MMI 2x2: độ rộng hiệu dụng, beat length Lπ=4·nr·We²/(3λ),
        chiều dài MMI và vị trí cổng. interference: 'paired' (L=Lπ/2) hoặc 'general' (L=3Lπ/2).
        Chỉ là điểm xuất phát, phải kiểm chứng bằng mô phỏng."""
        return estimate_mmi(width_um, core_index, wavelength_um, cladding_index, 2, interference)

    @tool
    def simulate_mmi(
        mmi_length_um: float,
        input_offset_um: float,
        output_offset_um: float,
        mmi_width_um: float = DEFAULT_DEVICE["mmi_width_um"],
        wg_width_nm: float = DEFAULT_DEVICE["wg_width_nm"],
    ) -> dict:
        """Mô phỏng MMI 2x2 và so với yêu cầu thiết kế. Kiểm tra ràng buộc chế
        tạo trước; vi phạm thì không chạy. Kết quả 'synthetic' không phải vật lý; kết quả Meep là
        mô hình 2D chiết suất hiệu dụng, chưa đủ để chốt thiết kế."""
        params = {
            **DEFAULT_DEVICE,
            "mmi_length_um": mmi_length_um, "mmi_width_um": mmi_width_um, "wg_width_nm": wg_width_nm,
            "input_offset_um": input_offset_um, "output_offset_um": output_offset_um,
            "wavelength_min_um": spec.center_wavelength_um - spec.wavelength_span_um / 2,
            "wavelength_max_um": spec.center_wavelength_um + spec.wavelength_span_um / 2,
        }
        violations = check_candidate(params, constraints)
        if violations:
            return {"status": "rejected", "violations": violations}
        result = simulator.simulate(params)
        if result["status"] != "ok":
            return {"status": "failed", "error": result["error"]}
        metrics = {k: v for k, v in result["metrics"].items() if k != "spectrum"}
        return {
            "status": "ok", "simulator": simulator.name, "params": params, "metrics": metrics,
            "evaluation": evaluate_spec(result["metrics"], spec), "warning": result["meta"].get("warning"),
        }

    return [estimate_mmi_geometry, simulate_mmi]
