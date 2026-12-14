"""High-level solver helpers and LlamaIndex FunctionTools for rag-system."""

from __future__ import annotations

from typing import Any

from rag.config import Settings, load_settings
from rag.integrations.artifact_paths import local_artifact_dir
from rag.integrations.lumerical_client import RemoteEDAClient


def build_eda_client(settings: Settings | None = None) -> RemoteEDAClient:
    """Create a RemoteEDAClient from rag-system .env configuration."""
    s = settings or load_settings()
    if not s.eda_server_url:
        raise RuntimeError(
            "Thiếu EDA_SERVER_URL trong .env (ví dụ: EDA_SERVER_URL=http://100.x.y.z:8000)."
        )
    return RemoteEDAClient(
        base_url=s.eda_server_url,
        api_token=s.eda_api_token,
        request_timeout=s.eda_request_timeout,
        trust_env=False,
    )


def check_lumerical_health(settings: Settings | None = None) -> dict[str, Any]:
    """Check remote Windows server liveness, v241 installation, and license port 1055."""
    with build_eda_client(settings) as client:
        return client.health()


def run_silicon_waveguide_fdtd(
    length_um: float = 10.0,
    width_nm: float = 500.0,
    height_nm: float = 220.0,
    material: str = "Si (Silicon) - Palik",
    add_substrate: bool = False,
    add_fdtd_region: bool = False,
    run_simulation: bool = False,
    output_filename: str = "waveguide.fsp",
    download_artifact: bool = True,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Run the silicon_waveguide workflow on Windows Lumerical FDTD and optionally download .fsp."""
    s = settings or load_settings()
    with build_eda_client(s) as client:
        health = client.health()
        if not health.get("ready_for_simulation"):
            return {
                "status": "unavailable",
                "error": "Windows Lumerical server chưa sẵn sàng (kiểm tra License Manager).",
                "warnings": health.get("warnings", []),
            }

        job = client.run_workflow(
            "silicon_waveguide",
            params={
                "length_um": length_um,
                "width_nm": width_nm,
                "height_nm": height_nm,
                "material": material,
                "add_substrate": add_substrate,
                "add_fdtd_region": add_fdtd_region,
                "run_simulation": run_simulation,
                "output_filename": output_filename,
            },
            hide_gui=True,
            poll_interval=s.eda_job_poll_interval,
            timeout=s.eda_job_wait_timeout,
        )

        if download_artifact and job.get("status") == "succeeded":
            primary = (job.get("result") or {}).get("primary_artifact")
            if primary:
                dest = local_artifact_dir(s.eda_download_dir, job, "silicon_waveguide")
                saved = client.download_artifact(job["job_id"], primary, dest)
                job["local_artifact_path"] = str(saved)
                job["local_artifact_dir"] = str(dest)
        return job


def run_mode_waveguide_fde(
    width_nm: float = 500.0,
    height_nm: float = 220.0,
    wavelength_um: float = 1.55,
    num_trial_modes: int = 4,
    material: str = "Si (Silicon) - Palik",
    substrate_material: str = "SiO2 (Glass) - Palik",
    run_findmodes: bool = True,
    output_filename: str = "waveguide_mode.lms",
    download_artifact: bool = True,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Run 2D FDE eigenmode analysis on Windows Lumerical MODE and return n_eff + TE fractions."""
    s = settings or load_settings()
    with build_eda_client(s) as client:
        health = client.health()
        if not health.get("ready_for_simulation"):
            return {
                "status": "unavailable",
                "error": "Windows Lumerical server chưa sẵn sàng.",
                "warnings": health.get("warnings", []),
            }

        job = client.run_workflow(
            "mode_waveguide",
            params={
                "width_nm": width_nm,
                "height_nm": height_nm,
                "wavelength_um": wavelength_um,
                "num_trial_modes": num_trial_modes,
                "material": material,
                "substrate_material": substrate_material,
                "run_findmodes": run_findmodes,
                "output_filename": output_filename,
            },
            hide_gui=True,
            poll_interval=s.eda_job_poll_interval,
            timeout=s.eda_job_wait_timeout,
        )

        if download_artifact and job.get("status") == "succeeded":
            primary = (job.get("result") or {}).get("primary_artifact")
            if primary:
                dest = local_artifact_dir(s.eda_download_dir, job, "mode_waveguide")
                saved = client.download_artifact(job["job_id"], primary, dest)
                job["local_artifact_path"] = str(saved)
                job["local_artifact_dir"] = str(dest)
        return job


def run_lumerical_template_script(
    solver: str = "fdtd",
    template_name: str | None = None,
    variables: dict[str, Any] | None = None,
    script: str | None = None,
    run_solver: bool = False,
    output_variables: list[str] | None = None,
    output_filename: str | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Execute a template from templates/ on Windows and/or custom LSF script."""
    s = settings or load_settings()
    with build_eda_client(s) as client:
        return client.run_workflow(
            "template_script",
            params={
                "solver": solver,
                "template_name": template_name,
                "variables": variables or {},
                "script": script,
                "run_solver": run_solver,
                "output_variables": output_variables or [],
                "output_filename": output_filename,
            },
            hide_gui=True,
            poll_interval=s.eda_job_poll_interval,
            timeout=s.eda_job_wait_timeout,
        )


def build_rag_and_eda_tools(funnel, settings: Settings | None = None) -> list[Any]:
    """Expose RAG retrieval and remote MIT Meep/MPB as LlamaIndex tools."""
    from llama_index.core.tools import FunctionTool
    from rag.integrations.meep_tools import build_meep_llamaindex_tools

    s = settings or load_settings()

    def search_photonics_knowledge(query: str, top_k: int = 5) -> str:
        """Tra cứu tài liệu quang tử (PIC, MMI, waveguide, Ansys Lumerical) từ kho RAG."""
        res = funnel.search(query, final_top_k=top_k)
        if not res.candidates:
            return "Không tìm thấy tài liệu phù hợp trong kho tri thức."
        return "\n\n".join(
            f"[{i}] ({c.file_name})\n{c.text}"
            for i, c in enumerate(res.candidates, start=1)
        )

    return [
        FunctionTool.from_defaults(fn=search_photonics_knowledge),
        *build_meep_llamaindex_tools(s),
    ]
