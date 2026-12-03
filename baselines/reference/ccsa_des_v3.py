from __future__ import annotations

from dataclasses import dataclass
import math
import numpy as np

from .base import DistributedOptimizer
from ..core.problem import DistributedProblemAdapter
from ..core.metrics import consensus_error, record_metrics
from ..core.result import RunResult
from ..core.communication import communication_event_rows


@dataclass
class CCSADESConfig:
    offspring: int = 34
    elites: int = 17
    communication_interval: int = 5
    sigma0: float = 1e-6
    r1: float = 0.01
    r2: float = 0.001
    beta: float = 0.97
    cs: float | None = None
    consensus_tol: float = 1e-10
    max_comm_rounds: int | None = None
    normalize_recombination_weights: bool = True
    sigma_min: float = 1e-12
    sigma_max_factor: float = 10.0
    termination_mode: str = "budget"  # "budget" or "natural"

    @classmethod
    def demo(cls):
        return cls(offspring=12, elites=6, communication_interval=2, sigma0=0.35,
                   r1=0.05, r2=0.01, beta=0.9, consensus_tol=1e-8,
                   max_comm_rounds=20)

    @classmethod
    def paper_like(cls):
        return cls(offspring=34, elites=17, communication_interval=5,
                   sigma0=1e-6, r1=0.01, r2=0.001, beta=0.97,
                   consensus_tol=1e-10)


class CCSA_DES(DistributedOptimizer):
    name = "CCSA-DES"

    def __init__(self, config: CCSADESConfig | None = None):
        self.config = config or CCSADESConfig()

    @staticmethod
    def _expected_gaussian_norm(dim: int) -> float:
        d = float(dim)
        return math.sqrt(d) * (1.0 - 1.0 / (4.0 * d) + 1.0 / (21.0 * d * d))

    def run(self, problem, seed: int = 0):
        cfg = self.config
        if cfg.termination_mode not in {"budget", "natural"}:
            raise ValueError("termination_mode must be budget or natural")
        if not (1 <= cfg.elites <= cfg.offspring):
            raise ValueError("CCSA-DES requires 1 <= elites <= offspring")
        rng = np.random.RandomState(seed)
        env = DistributedProblemAdapter(problem)
        n, d = env.n_nodes, env.dim

        # Algorithm 1 initializes x_i=0. Clip in case the benchmark bounds exclude 0.
        X = env.clip(np.zeros((n, d), dtype=float))
        sigma = np.full(n, float(cfg.sigma0), dtype=float)
        G = np.zeros((n, d), dtype=float)
        gradients = np.zeros((n, d), dtype=float)

        raw_w = np.log(cfg.elites + 0.5) - np.log(np.arange(1, cfg.elites + 1))
        if cfg.normalize_recombination_weights:
            w = raw_w / raw_w.sum()
        else:
            w = raw_w
        mu_eff = float((raw_w.sum() ** 2) / np.sum(raw_w ** 2))
        cs = float(cfg.cs) if cfg.cs is not None else (mu_eff + 2.0) / (d + mu_eff + 5.0)
        expected_p = self._expected_gaussian_norm(d)
        sigma_max = max(env.ub - env.lb, 1.0) * float(cfg.sigma_max_factor)
        Aoff = (env.connect_matrix > 0).astype(int)
        np.fill_diagonal(Aoff, 0)
        directed_edges = int(Aoff.sum())

        comm_rounds = comm_messages = comm_floats = 0
        communication_log = []
        history = [record_metrics(
            env, X, 0, 0,
            mean_sigma=float(sigma.mean()),
            mean_G_norm=0.0,
        )]

        round_id = 0
        while True:
            if cfg.max_comm_rounds is not None and round_id >= cfg.max_comm_rounds:
                break
            if cfg.termination_mode == "natural" and consensus_error(X) < cfg.consensus_tol and round_id > 0:
                break

            X_pre_comm = X.copy()
            G_prev = G.copy()
            completed_any = False

            # Local ES evolution with p_i reinitialized each communication round.
            for i in range(n):
                p = np.zeros(d, dtype=float)
                for _ in range(int(cfg.communication_interval)):
                    if not env.can_evaluate(i, cfg.offspring):
                        break
                    z = rng.normal(size=(cfg.offspring, d))
                    z = np.asarray([env.mask_delta(i, row) for row in z])
                    candidates = env.clip(X[i][None, :] + sigma[i] * z)
                    y = np.asarray(env.eval_local(i, candidates), dtype=float)
                    elite_idx = np.argsort(y)[:cfg.elites]
                    z_sel = z[elite_idx]
                    delta = sigma[i] * np.sum(w[:, None] * z_sel, axis=0)
                    delta = env.mask_delta(i, delta)
                    X[i] = env.clip(X[i] + delta)
                    denom = max(float(sigma[i]), cfg.sigma_min)
                    p = (1.0 - cs) * p + math.sqrt(cs * (2.0 - cs) * mu_eff) * (delta / denom)
                    local_signal = np.linalg.norm(p) / max(expected_p, 1e-12) - 1.0
                    neighbor_signal = np.linalg.norm(G_prev[i]) - 1.0
                    tau = 1.0 if local_signal * neighbor_signal > 0.0 else 0.0
                    sigma[i] *= math.exp(tau * cfg.r1 * local_signal)
                    sigma[i] = float(np.clip(sigma[i], cfg.sigma_min, sigma_max))
                    completed_any = True

            if not completed_any:
                break

            X_pre_comm = X.copy()
            fes_before = env.fes.copy()
            # Eq. (7) / line 20: stochastic-matrix recombination of local solutions.
            X_post = env.clip(env.mix_matrix @ X_pre_comm)

            # Eq. (5): local black-box gradient estimate from the communication move.
            # This requires two local evaluations per node; stop before an incomplete
            # synchronized cooperation step rather than silently exceed MaxFEs.
            if not all(env.can_evaluate(i, 2) for i in range(n)):
                break
            new_grad = np.zeros_like(gradients)
            for i in range(n):
                f_old = float(env.eval_local(i, X_pre_comm[i]))
                f_new = float(env.eval_local(i, X_post[i]))
                dx = X_post[i] - X_pre_comm[i]
                denom = float(np.dot(dx, dx))
                if denom > 1e-24:
                    new_grad[i] = ((f_new - f_old) / denom) * dx

            # Eq. (5): integrate own + one-hop neighbors' gradient estimates.
            Vdir = np.zeros_like(G)
            for i in range(n):
                neigh = np.where(env.connect_matrix[i] > 0)[0]
                gsum = new_grad[neigh].sum(axis=0)
                norm = np.linalg.norm(gsum)
                if norm > 1e-24:
                    Vdir[i] = gsum / norm

            # Eq. (7) diffuses the historical path, then Eq. (6) cumulates it.
            progress = 0.0
            if cfg.max_comm_rounds and cfg.max_comm_rounds > 1:
                progress = min(1.0, round_id / float(cfg.max_comm_rounds - 1))
            else:
                est = max(1, env.max_fes_per_node // max(1, cfg.communication_interval * cfg.offspring + 2))
                progress = min(1.0, round_id / float(max(1, est - 1)))
            theta = (1.0 - progress) * (math.pi / 2.0)
            disc = max(0.0, 1.0 - (cfg.beta * math.sin(theta)) ** 2)
            gamma = -cfg.beta * math.cos(theta) + math.sqrt(disc)
            G_diffused = env.mix_matrix @ G_prev
            G = cfg.beta * G_diffused + gamma * Vdir
            gradients = new_grad
            X = X_post

            sigma *= np.exp(cfg.r2 * (np.linalg.norm(G, axis=1) - 1.0))
            sigma = np.clip(sigma, cfg.sigma_min, sigma_max)

            comm_rounds += 1
            comm_messages += directed_edges
            # Each message conceptually carries x, gradient estimate, and G: 3*d floats.
            comm_floats += directed_edges * 3 * d
            round_id += 1
            communication_log.extend(communication_event_rows(
                env, X_pre_comm, X,
                event_id=round_id,
                comm_rounds=comm_rounds,
                comm_messages=comm_messages,
                comm_floats=comm_floats,
                fes_before=fes_before,
                fes_after=env.fes.copy(),
                local_best_before=None,
                local_best_after=None,
                population_before=None,
                population_after=None,
                event_type="cooperative_mixing",
                extra={
                    "mean_sigma": float(sigma.mean()),
                    "mean_G_norm": float(np.mean(np.linalg.norm(G, axis=1))),
                },
            ))
            history.append(record_metrics(
                env, X, round_id, comm_rounds, comm_messages, comm_floats,
                mean_sigma=float(sigma.mean()),
                mean_G_norm=float(np.mean(np.linalg.norm(G, axis=1))),
                gamma=float(gamma),
                theta_deg=float(theta * 180.0 / math.pi),
            ))

            if env.exhausted():
                break

        return RunResult(
            algorithm=self.name,
            seed=seed,
            final_solutions=X.copy(),
            history=history,
            communication_log=communication_log,
            metadata={
                "config": cfg.__dict__.copy(),
                "consensus_type": "emergent",
                "fes_per_node": env.fes.tolist(),
                "mu_eff": mu_eff,
                "cs": cs,
                "reconstruction_note": (
                    "Paper reconstruction from Algorithm 1 and Eqs. (2),(5)-(9). "
                    "cs uses the standard CSA default when not explicitly supplied."
                ),
            },
        )
