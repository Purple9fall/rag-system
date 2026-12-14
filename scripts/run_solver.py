"""Gọi các solver trên PC Windows từ CLI của rag-system (MacBook).

Ví dụ:
    python scripts/run_solver.py health
    python scripts/run_solver.py workflows
    python scripts/run_solver.py waveguide --length-um 10 --width-nm 500 --height-nm 220 --substrate
    python scripts/run_solver.py mode --width-nm 500 --height-nm 220 --wavelength-um 1.55 --modes 4
    python scripts/run_solver.py meep-mode --width-nm 500 --height-nm 220
    python scripts/run_solver.py meep-fdtd --length-um 12 --width-nm 500
    python scripts/run_solver.py meep-mmi --length-um 14.5 --width-um 3 --offset-um 0.75
    python scripts/run_solver.py meep-mmi-2x2 --length-um 22 --width-um 4 --input-offset-um 0.7 --output-offset-um 0.7
"""

from __future__ import annotations

import argparse
import json

from rag.config import load_settings
from rag.integrations.lumerical_tools import (
    build_eda_client,
    check_lumerical_health,
    run_mode_waveguide_fde,
    run_silicon_waveguide_fdtd,
)
from rag.integrations.meep_tools import (
    run_meep_fdtd_waveguide,
    run_meep_mmi_coupler,
    run_meep_mmi_2x2,
    run_meep_mode_waveguide,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run remote MIT Meep/MPB and legacy Lumerical workflows from rag-system."
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("health", help="Kiểm tra trạng thái EDA server trên Windows.")
    sub.add_parser("workflows", help="Liệt kê các workflow và JSON Schema đang có trên Windows.")

    p_wg = sub.add_parser("waveguide", help="Chạy workflow silicon_waveguide (FDTD).")
    p_wg.add_argument("--length-um", type=float, default=10.0)
    p_wg.add_argument("--width-nm", type=float, default=500.0)
    p_wg.add_argument("--height-nm", type=float, default=220.0)
    p_wg.add_argument("--material", type=str, default="Si (Silicon) - Palik")
    p_wg.add_argument("--substrate", action="store_true")
    p_wg.add_argument("--run-fdtd", action="store_true")
    p_wg.add_argument("--no-download", action="store_true")

    p_mode = sub.add_parser("mode", help="Chạy workflow mode_waveguide (MODE FDE).")
    p_mode.add_argument("--width-nm", type=float, default=500.0)
    p_mode.add_argument("--height-nm", type=float, default=220.0)
    p_mode.add_argument("--wavelength-um", type=float, default=1.55)
    p_mode.add_argument("--modes", type=int, default=4)
    p_mode.add_argument("--no-download", action="store_true")

    p_meep_mode = sub.add_parser("meep-mode", help="MIT MPB: mode dẫn sóng 2D.")
    p_meep_mode.add_argument("--width-nm", type=float, default=500.0)
    p_meep_mode.add_argument("--height-nm", type=float, default=220.0)
    p_meep_mode.add_argument("--wavelength-um", type=float, default=1.55)
    p_meep_mode.add_argument("--core-index", type=float, default=3.476)
    p_meep_mode.add_argument("--substrate-index", type=float, default=1.444)
    p_meep_mode.add_argument("--cladding-index", type=float, default=1.0)
    p_meep_mode.add_argument("--modes", type=int, default=4)
    p_meep_mode.add_argument("--resolution", type=int, default=24)
    p_meep_mode.add_argument("--no-download", action="store_true")

    p_meep_fdtd = sub.add_parser("meep-fdtd", help="MIT Meep: truyền qua waveguide 2D.")
    p_meep_fdtd.add_argument("--length-um", type=float, default=12.0)
    p_meep_fdtd.add_argument("--width-nm", type=float, default=500.0)
    p_meep_fdtd.add_argument("--wl-min", type=float, default=1.50)
    p_meep_fdtd.add_argument("--wl-max", type=float, default=1.60)
    p_meep_fdtd.add_argument("--num-wavelengths", type=int, default=21)
    p_meep_fdtd.add_argument("--core-index", type=float, default=2.85)
    p_meep_fdtd.add_argument("--cladding-index", type=float, default=1.444)
    p_meep_fdtd.add_argument("--resolution", type=int, default=20)
    p_meep_fdtd.add_argument("--no-download", action="store_true")

    p_meep_mmi = sub.add_parser("meep-mmi", help="MIT Meep: MMI 1x2 2D.")
    p_meep_mmi.add_argument("--length-um", type=float, default=14.5)
    p_meep_mmi.add_argument("--width-um", type=float, default=3.0)
    p_meep_mmi.add_argument("--wg-width-nm", type=float, default=500.0)
    p_meep_mmi.add_argument("--offset-um", type=float, default=0.75)
    p_meep_mmi.add_argument("--wl-min", type=float, default=1.50)
    p_meep_mmi.add_argument("--wl-max", type=float, default=1.60)
    p_meep_mmi.add_argument("--num-wavelengths", type=int, default=15)
    p_meep_mmi.add_argument("--core-index", type=float, default=2.85)
    p_meep_mmi.add_argument("--cladding-index", type=float, default=1.444)
    p_meep_mmi.add_argument("--resolution", type=int, default=20)
    p_meep_mmi.add_argument("--no-download", action="store_true")

    p_meep_mmi_2x2 = sub.add_parser("meep-mmi-2x2", help="MIT Meep: MMI 2x2 2D, kích từng cổng vào.")
    p_meep_mmi_2x2.add_argument("--length-um", type=float, default=22.0)
    p_meep_mmi_2x2.add_argument("--width-um", type=float, default=4.0)
    p_meep_mmi_2x2.add_argument("--wg-width-nm", type=float, default=500.0)
    p_meep_mmi_2x2.add_argument("--input-offset-um", type=float, default=0.7)
    p_meep_mmi_2x2.add_argument("--output-offset-um", type=float, default=0.7)
    p_meep_mmi_2x2.add_argument("--port-length-um", type=float, default=3.5)
    p_meep_mmi_2x2.add_argument("--wl-min", type=float, default=1.50)
    p_meep_mmi_2x2.add_argument("--wl-max", type=float, default=1.60)
    p_meep_mmi_2x2.add_argument("--num-wavelengths", type=int, default=15)
    p_meep_mmi_2x2.add_argument("--core-index", type=float, default=2.85)
    p_meep_mmi_2x2.add_argument("--cladding-index", type=float, default=1.444)
    p_meep_mmi_2x2.add_argument("--resolution", type=int, default=20)
    p_meep_mmi_2x2.add_argument("--pml-um", type=float, default=1.0)
    p_meep_mmi_2x2.add_argument("--no-s-matrix", action="store_true", help="Chỉ lấy phổ công suất, bỏ ma trận truyền phức.")
    p_meep_mmi_2x2.add_argument("--no-download", action="store_true")

    args = parser.parse_args()
    settings = load_settings()

    if args.cmd == "health":
        out = check_lumerical_health(settings)
    elif args.cmd == "workflows":
        with build_eda_client(settings) as client:
            out = client.list_workflows()
    elif args.cmd == "waveguide":
        out = run_silicon_waveguide_fdtd(
            length_um=args.length_um,
            width_nm=args.width_nm,
            height_nm=args.height_nm,
            material=args.material,
            add_substrate=args.substrate,
            add_fdtd_region=args.run_fdtd,
            run_simulation=args.run_fdtd,
            download_artifact=not args.no_download,
            settings=settings,
        )
    elif args.cmd == "mode":
        out = run_mode_waveguide_fde(
            width_nm=args.width_nm,
            height_nm=args.height_nm,
            wavelength_um=args.wavelength_um,
            num_trial_modes=args.modes,
            download_artifact=not args.no_download,
            settings=settings,
        )
    elif args.cmd == "meep-mode":
        out = run_meep_mode_waveguide(
            width_nm=args.width_nm,
            height_nm=args.height_nm,
            wavelength_um=args.wavelength_um,
            core_index=args.core_index,
            substrate_index=args.substrate_index,
            cladding_index=args.cladding_index,
            num_modes=args.modes,
            resolution=args.resolution,
            download_artifacts=not args.no_download,
            settings=settings,
        )
    elif args.cmd == "meep-fdtd":
        out = run_meep_fdtd_waveguide(
            length_um=args.length_um,
            width_nm=args.width_nm,
            wavelength_min_um=args.wl_min,
            wavelength_max_um=args.wl_max,
            num_wavelengths=args.num_wavelengths,
            core_index=args.core_index,
            cladding_index=args.cladding_index,
            resolution=args.resolution,
            download_artifacts=not args.no_download,
            settings=settings,
        )
    elif args.cmd == "meep-mmi":
        out = run_meep_mmi_coupler(
            mmi_length_um=args.length_um,
            mmi_width_um=args.width_um,
            wg_width_nm=args.wg_width_nm,
            output_offset_um=args.offset_um,
            wavelength_min_um=args.wl_min,
            wavelength_max_um=args.wl_max,
            num_wavelengths=args.num_wavelengths,
            core_index=args.core_index,
            cladding_index=args.cladding_index,
            resolution=args.resolution,
            download_artifacts=not args.no_download,
            settings=settings,
        )
    elif args.cmd == "meep-mmi-2x2":
        out = run_meep_mmi_2x2(
            mmi_length_um=args.length_um,
            mmi_width_um=args.width_um,
            wg_width_nm=args.wg_width_nm,
            input_offset_um=args.input_offset_um,
            output_offset_um=args.output_offset_um,
            port_length_um=args.port_length_um,
            wavelength_min_um=args.wl_min,
            wavelength_max_um=args.wl_max,
            num_wavelengths=args.num_wavelengths,
            core_index=args.core_index,
            cladding_index=args.cladding_index,
            resolution=args.resolution,
            pml_um=args.pml_um,
            compute_transmission_matrix=not args.no_s_matrix,
            download_artifacts=not args.no_download,
            settings=settings,
        )

    print(json.dumps(out, indent=2, ensure_ascii=False))
    if isinstance(out, dict) and out.get("status") in {"failed", "cancelled", "unavailable", "degraded"}:
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc
