"""Hoi dap lien tuc, chi tai model mot lan: python scripts/chat.py

Lenh trong luc chat:
  /tag a b      loc theo tag (khong tham so = bo loc)
  /type pdf     loc theo loai file (khong tham so = bo loc)
  /clear        bo tat ca bo loc
  /noanswer     bat/tat buoc sinh cau tra loi (chi xem ket qua truy xuat)
  /sim-health   kiem tra EDA server
  /sim-mode     MPB mode: [width_nm] [height_nm] [wavelength_um]
  /sim-wg       Meep FDTD: [width_nm] [length_um]
  /sim-mmi      Meep MMI: [length_um] [width_um] [offset_um]
  /sim-mmi-2x2  Meep MMI 2x2: [length_um] [width_um] [input_offset_um] [output_offset_um]
  /exit         thoat
"""
from rag.config import load_settings
from rag.factory import build_funnel
from rag.generation.answer import build_llm, generate_answer
from rag.models import SearchFilters


def describe(f: SearchFilters) -> str:
    parts = []
    if f.tags:
        parts.append(f"tag={f.tags}")
    if f.file_types:
        parts.append(f"type={f.file_types}")
    return ", ".join(parts) if parts else "khong loc"


def main() -> None:
    settings = load_settings()
    print("Dang tai model (chi mot lan)...")
    funnel = build_funnel(settings)
    llm = build_llm(settings.llm_model)
    filters = SearchFilters()
    answer_on = True
    print("San sang. Go cau hoi, hoac /exit de thoat.")

    while True:
        try:
            line = input(f"\n[{describe(filters)}] > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not line:
            continue
        if line in {"/exit", "/quit"}:
            break
        if line.startswith("/tag"):
            filters.tags = line.split()[1:] or None
            continue
        if line.startswith("/type"):
            filters.file_types = line.split()[1:] or None
            continue
        if line == "/clear":
            filters = SearchFilters()
            continue
        if line == "/noanswer":
            answer_on = not answer_on
            print("Sinh cau tra loi:", "bat" if answer_on else "tat")
            continue

        try:
            if line == "/sim-health":
                from rag.integrations.lumerical_tools import build_eda_client
                with build_eda_client(settings) as client:
                    print(client.health())
                continue
            if line.split()[0] == "/sim-wg":
                # Cú pháp: /sim-wg [width_nm] [length_um]
                from rag.integrations.meep_tools import run_meep_fdtd_waveguide
                parts = line.split()[1:]
                w = float(parts[0]) if len(parts) > 0 else 500.0
                l = float(parts[1]) if len(parts) > 1 else 12.0
                print(run_meep_fdtd_waveguide(length_um=l, width_nm=w, settings=settings))
                continue
            if line.split()[0] == "/sim-mode":
                # Cú pháp: /sim-mode [width_nm] [height_nm] [wavelength_um]
                from rag.integrations.meep_tools import run_meep_mode_waveguide
                parts = line.split()[1:]
                w = float(parts[0]) if len(parts) > 0 else 500.0
                h = float(parts[1]) if len(parts) > 1 else 220.0
                wl = float(parts[2]) if len(parts) > 2 else 1.55
                print(run_meep_mode_waveguide(width_nm=w, height_nm=h, wavelength_um=wl, settings=settings))
                continue
            if line.split()[0] == "/sim-mmi":
                # Cú pháp: /sim-mmi [length_um] [width_um] [offset_um]
                from rag.integrations.meep_tools import run_meep_mmi_coupler
                parts = line.split()[1:]
                l = float(parts[0]) if len(parts) > 0 else 14.5
                w = float(parts[1]) if len(parts) > 1 else 3.0
                offset = float(parts[2]) if len(parts) > 2 else 0.75
                print(run_meep_mmi_coupler(mmi_length_um=l, mmi_width_um=w, output_offset_um=offset, settings=settings))
                continue
            if line.split()[0] == "/sim-mmi-2x2":
                from rag.integrations.meep_tools import run_meep_mmi_2x2
                parts = line.split()[1:]
                if len(parts) > 4:
                    raise ValueError("Cú pháp: /sim-mmi-2x2 [length_um] [width_um] [input_offset_um] [output_offset_um]")
                l = float(parts[0]) if len(parts) > 0 else 22.0
                w = float(parts[1]) if len(parts) > 1 else 4.0
                input_offset = float(parts[2]) if len(parts) > 2 else 0.7
                output_offset = float(parts[3]) if len(parts) > 3 else 0.7
                print(run_meep_mmi_2x2(
                    mmi_length_um=l,
                    mmi_width_um=w,
                    input_offset_um=input_offset,
                    output_offset_um=output_offset,
                    settings=settings,
                ))
                continue
        except (ValueError, RuntimeError) as exc:
            print(f"Lỗi solver: {exc}")
            continue

        result = funnel.search(line, filters=filters)
        st = result.stats
        print(
            f"[funnel] docs sau filter={st.candidate_docs} | hybrid={st.hybrid_hits} | "
            f"tra ve={st.returned} | rerank={st.reranked} | "
            f"{ {k: round(v) for k, v in st.timings_ms.items()} } ms\n"
        )
        for i, c in enumerate(result.candidates, start=1):
            score = c.rerank_score if c.rerank_score is not None else c.hybrid_score
            print(f"[{i}] {c.file_name} (chunk {c.chunk_index}, score={score:.4f})")

        if answer_on:
            try:
                print("\n=== Tra loi ===")
                print(generate_answer(llm, line, result.candidates))
            except Exception as exc:  # noqa: BLE001
                print(f"Loi LLM: {exc}")


if __name__ == "__main__":
    main()
