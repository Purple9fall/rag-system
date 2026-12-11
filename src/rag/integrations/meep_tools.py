"""MIT Meep and MPB workflow helpers for the remote EDA service."""

from __future__ import annotations

from typing import Any

from rag.config import Settings, load_settings
from rag.integrations.artifact_paths import local_artifact_dir
from rag.integrations.lumerical_tools import build_eda_client


def _run_meep_workflow(
    workflow: str,
    params: dict[str, Any],
    *,
    download_artifacts: bool,
    settings: Settings | None,
) -> dict[str, Any]:
    s = settings or load_settings()
    with build_eda_client(s) as client:
        health = client.health()
        if not health.get("meep_ready"):
            return {
                "status": "unavailable",
                "error": "MIT Meep/MPB trên PC chưa sẵn sàng hoặc server chưa nạp các workflow Meep.",
                "meep": health.get("meep"),
            }

        job = client.run_workflow(
            workflow,
            params=params,
            poll_interval=s.eda_job_poll_interval,
            timeout=s.eda_job_wait_timeout,
        )
        if download_artifacts and job.get("status") == "succeeded":
            downloaded: list[str] = []
            filenames = [
                artifact["filename"]
                for artifact in job.get("artifacts") or []
                if isinstance(artifact, dict) and artifact.get("filename")
            ]
            if filenames:
                dest = local_artifact_dir(s.eda_download_dir, job, workflow)
                for filename in filenames:
                    downloaded.append(
                        str(client.download_artifact(job["job_id"], filename, dest))
                    )
            if downloaded:
                job["local_artifacts"] = downloaded
                job["local_artifact_dir"] = str(dest)
        return job


def run_meep_mode_waveguide(
    width_nm: float = 500.0,
    height_nm: float = 220.0,
    wavelength_um: float = 1.55,
    core_index: float = 3.476,
    substrate_index: float = 1.444,
    cladding_index: float = 1.0,
    num_modes: int = 4,
    resolution: int = 24,
    download_artifacts: bool = True,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Find 2D waveguide modes with MIT MPB."""
    return _run_meep_workflow(
        "meep_mode_waveguide",
        {
            "width_nm": width_nm,
            "height_nm": height_nm,
            "wavelength_um": wavelength_um,
            "core_index": core_index,
            "substrate_index": substrate_index,
            "cladding_index": cladding_index,
            "num_modes": num_modes,
            "resolution": resolution,
            "save_plot": True,
        },
        download_artifacts=download_artifacts,
        settings=settings,
    )


def run_meep_fdtd_waveguide(
    length_um: float = 12.0,
    width_nm: float = 500.0,
    wavelength_min_um: float = 1.50,
    wavelength_max_um: float = 1.60,
    num_wavelengths: int = 21,
    core_index: float = 2.85,
    cladding_index: float = 1.444,
    resolution: int = 20,
    download_artifacts: bool = True,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Simulate a straight 2D waveguide transmission spectrum with MIT Meep."""
    return _run_meep_workflow(
        "meep_fdtd_waveguide",
        {
            "length_um": length_um,
            "width_nm": width_nm,
            "wavelength_min_um": wavelength_min_um,
            "wavelength_max_um": wavelength_max_um,
            "num_wavelengths": num_wavelengths,
            "core_index": core_index,
            "cladding_index": cladding_index,
            "resolution": resolution,
            "save_plot": True,
        },
        download_artifacts=download_artifacts,
        settings=settings,
    )


def run_meep_mmi_coupler(
    mmi_length_um: float = 14.5,
    mmi_width_um: float = 3.0,
    wg_width_nm: float = 500.0,
    output_offset_um: float = 0.75,
    wavelength_min_um: float = 1.50,
    wavelength_max_um: float = 1.60,
    num_wavelengths: int = 15,
    core_index: float = 2.85,
    cladding_index: float = 1.444,
    resolution: int = 20,
    download_artifacts: bool = True,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Simulate a 1x2 MMI power splitter with MIT Meep FDTD."""
    return _run_meep_workflow(
        "meep_mmi_coupler",
        {
            "mmi_length_um": mmi_length_um,
            "mmi_width_um": mmi_width_um,
            "wg_width_nm": wg_width_nm,
            "output_offset_um": output_offset_um,
            "wavelength_min_um": wavelength_min_um,
            "wavelength_max_um": wavelength_max_um,
            "num_wavelengths": num_wavelengths,
            "core_index": core_index,
            "cladding_index": cladding_index,
            "resolution": resolution,
            "save_plot": True,
        },
        download_artifacts=download_artifacts,
        settings=settings,
    )


def run_meep_mmi_2x2(
    mmi_length_um: float = 22.0,
    mmi_width_um: float = 4.0,
    wg_width_nm: float = 500.0,
    input_offset_um: float = 0.7,
    output_offset_um: float = 0.7,
    port_length_um: float = 3.5,
    wavelength_min_um: float = 1.50,
    wavelength_max_um: float = 1.60,
    num_wavelengths: int = 15,
    core_index: float = 2.85,
    cladding_index: float = 1.444,
    resolution: int = 20,
    pml_um: float = 1.0,
    compute_transmission_matrix: bool = True,
    download_artifacts: bool = True,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Simulate a 2x2 MMI with two independent inputs on the remote Meep server."""
    return _run_meep_workflow(
        "meep_mmi_2x2",
        {
            "mmi_length_um": mmi_length_um,
            "mmi_width_um": mmi_width_um,
            "wg_width_nm": wg_width_nm,
            "input_offset_um": input_offset_um,
            "output_offset_um": output_offset_um,
            "port_length_um": port_length_um,
            "wavelength_min_um": wavelength_min_um,
            "wavelength_max_um": wavelength_max_um,
            "num_wavelengths": num_wavelengths,
            "core_index": core_index,
            "cladding_index": cladding_index,
            "resolution": resolution,
            "pml_um": pml_um,
            "compute_transmission_matrix": compute_transmission_matrix,
            "save_plot": True,
        },
        download_artifacts=download_artifacts,
        settings=settings,
    )


def build_meep_llamaindex_tools(settings: Settings | None = None) -> list[Any]:
    """Expose the remote Meep/MPB workflows as LlamaIndex tools."""
    from llama_index.core.tools import FunctionTool

    s = settings or load_settings()

    def meep_mode_waveguide(
        width_nm: float = 500.0,
        height_nm: float = 220.0,
        wavelength_um: float = 1.55,
        core_index: float = 3.476,
        substrate_index: float = 1.444,
        cladding_index: float = 1.0,
        num_modes: int = 4,
        resolution: int = 24,
    ) -> dict[str, Any]:
        """Find waveguide n_eff, group index and polarization with MPB."""
        return run_meep_mode_waveguide(
            width_nm=width_nm,
            height_nm=height_nm,
            wavelength_um=wavelength_um,
            core_index=core_index,
            substrate_index=substrate_index,
            cladding_index=cladding_index,
            num_modes=num_modes,
            resolution=resolution,
            settings=s,
        )

    def meep_fdtd_waveguide(
        length_um: float = 12.0,
        width_nm: float = 500.0,
        wavelength_min_um: float = 1.50,
        wavelength_max_um: float = 1.60,
        num_wavelengths: int = 21,
        core_index: float = 2.85,
        cladding_index: float = 1.444,
        resolution: int = 20,
    ) -> dict[str, Any]:
        """Compute a 2D straight-waveguide transmission spectrum with Meep FDTD."""
        return run_meep_fdtd_waveguide(
            length_um=length_um,
            width_nm=width_nm,
            wavelength_min_um=wavelength_min_um,
            wavelength_max_um=wavelength_max_um,
            num_wavelengths=num_wavelengths,
            core_index=core_index,
            cladding_index=cladding_index,
            resolution=resolution,
            settings=s,
        )

    def meep_mmi_coupler(
        mmi_length_um: float = 14.5,
        mmi_width_um: float = 3.0,
        wg_width_nm: float = 500.0,
        output_offset_um: float = 0.75,
        wavelength_min_um: float = 1.50,
        wavelength_max_um: float = 1.60,
        num_wavelengths: int = 15,
        core_index: float = 2.85,
        cladding_index: float = 1.444,
        resolution: int = 20,
    ) -> dict[str, Any]:
        """Compute 1x2 MMI transmission and imbalance with Meep FDTD."""
        return run_meep_mmi_coupler(
            mmi_length_um=mmi_length_um,
            mmi_width_um=mmi_width_um,
            wg_width_nm=wg_width_nm,
            output_offset_um=output_offset_um,
            wavelength_min_um=wavelength_min_um,
            wavelength_max_um=wavelength_max_um,
            num_wavelengths=num_wavelengths,
            core_index=core_index,
            cladding_index=cladding_index,
            resolution=resolution,
            settings=s,
        )

    def meep_mmi_2x2(
        mmi_length_um: float = 22.0,
        mmi_width_um: float = 4.0,
        wg_width_nm: float = 500.0,
        input_offset_um: float = 0.7,
        output_offset_um: float = 0.7,
        port_length_um: float = 3.5,
        wavelength_min_um: float = 1.50,
        wavelength_max_um: float = 1.60,
        num_wavelengths: int = 15,
        core_index: float = 2.85,
        cladding_index: float = 1.444,
        resolution: int = 20,
        pml_um: float = 1.0,
        compute_transmission_matrix: bool = True,
    ) -> dict[str, Any]:
        """Evaluate both inputs of a 2x2 MMI; return power and optional forward S block."""
        return run_meep_mmi_2x2(
            mmi_length_um=mmi_length_um,
            mmi_width_um=mmi_width_um,
            wg_width_nm=wg_width_nm,
            input_offset_um=input_offset_um,
            output_offset_um=output_offset_um,
            port_length_um=port_length_um,
            wavelength_min_um=wavelength_min_um,
            wavelength_max_um=wavelength_max_um,
            num_wavelengths=num_wavelengths,
            core_index=core_index,
            cladding_index=cladding_index,
            resolution=resolution,
            pml_um=pml_um,
            compute_transmission_matrix=compute_transmission_matrix,
            settings=s,
        )

    return [
        FunctionTool.from_defaults(fn=meep_mode_waveguide),
        FunctionTool.from_defaults(fn=meep_fdtd_waveguide),
        FunctionTool.from_defaults(fn=meep_mmi_coupler),
        FunctionTool.from_defaults(fn=meep_mmi_2x2),
    ]
