"""Stateless proposal policy: reconstruct the GP from this campaign's observations."""
from __future__ import annotations

import math
from threading import RLock

_BO_LOCK = RLock()
from dataclasses import asdict, dataclass

from .proposer import propose_next

TUNABLE = ("mmi_length_um", "input_offset_um", "output_offset_um")


@dataclass(frozen=True)
class OptimizerConfig:
    method: str = "bayes"
    initial_points: int = 4
    seed: int = 0

    def __post_init__(self):
        if self.method not in {"bayes", "random"}:
            raise ValueError("optimizer must be bayes or random")
        if self.initial_points < 2:
            raise ValueError("initial_points must be >= 2")

    def to_dict(self):
        return asdict(self)


def propose(history, start, bounds, iteration, config: OptimizerConfig):
    """Return parameters and audit metadata. Failed/rejected trials never train the GP."""
    if config.method == "random":
        return propose_next(history, start, bounds, iteration, seed=config.seed,
                            free_vars=TUNABLE, tie_offsets=False), {"phase": "random"}
    try:
        import torch
        from botorch.acquisition.logei import qLogNoisyExpectedImprovement
        from botorch.fit import fit_gpytorch_mll
        from botorch.models import SingleTaskGP
        from botorch.models.transforms.outcome import Standardize
        from botorch.optim import optimize_acqf
        from botorch.sampling.normal import SobolQMCNormalSampler
        from gpytorch.mlls import ExactMarginalLogLikelihood
    except ImportError as exc:
        raise RuntimeError("Bayes requires the [bo] extra: pip install -e '.[lc,bo]'") from exc

    def key(params):
        return tuple(round(params[k], 6) for k in TUNABLE)

    seen = {key(h["params"]) for h in history}
    observations = {}
    for h in history:
        if (h.get("status") == "ok" and h.get("objective") is not None
                and math.isfinite(h["objective"])
                and all(bounds[k][0] <= h["params"][k] <= bounds[k][1] for k in TUNABLE)):
            observations.setdefault(key(h["params"]), h)
    rows = list(observations.values())
    meta = {"phase": "initial", "training_points": len(rows)}
    if not history:
        return dict(start), meta
    limits = torch.tensor([bounds[k] for k in TUNABLE], dtype=torch.double).T
    lower, span = limits[0], limits[1] - limits[0]
    if not torch.isfinite(limits).all() or (span <= 0).any():
        raise ValueError("Search bounds must be finite and nonempty")

    def decode(x):
        values = lower + span * x
        return {**start, **{k: float(values[i]) for i, k in enumerate(TUNABLE)}}

    # fork_rng prevents changing the surrounding application's Torch RNG state.
    with _BO_LOCK, torch.random.fork_rng(devices=[]):
        torch.manual_seed(config.seed + iteration)
        if len(rows) >= config.initial_points:
            x = torch.tensor([[h["params"][k] for k in TUNABLE] for h in rows], dtype=torch.double)
            x = (x - lower) / span
            y = torch.tensor([[-h["objective"]] for h in rows], dtype=torch.double)
            model = SingleTaskGP(x, y, outcome_transform=Standardize(m=1))
            fit_gpytorch_mll(ExactMarginalLogLikelihood(model.likelihood, model),
                            optimizer_kwargs={"options": {"maxiter": 100}})
            acquisition = qLogNoisyExpectedImprovement(
                model=model, X_baseline=x,
                sampler=SobolQMCNormalSampler(torch.Size([128]), seed=config.seed + iteration),
                prune_baseline=True)
            candidate, value = optimize_acqf(
                acquisition, bounds=torch.stack([torch.zeros(3, dtype=torch.double),
                                                  torch.ones(3, dtype=torch.double)]),
                q=1, num_restarts=5, raw_samples=128, options={"maxiter": 100})
            params = decode(candidate.detach()[0])
            if all(math.isfinite(params[k]) for k in TUNABLE) and key(params) not in seen:
                return params, {**meta, "phase": "bayes", "acquisition": "qLogNEI",
                                "acquisition_value": float(value.detach())}
            meta["reason"] = "Acquisition returned a duplicate or nonfinite candidate"
        # A deterministic scrambled Sobol sequence, skipping all attempted points.
        sobol = torch.quasirandom.SobolEngine(3, scramble=True, seed=config.seed)
        for x in sobol.draw(1024, dtype=torch.double):
            params = decode(x)
            if key(params) not in seen:
                return params, {**meta, "phase": "sobol"}
    raise RuntimeError("No unseen candidate found; narrow/degenerate search space")
