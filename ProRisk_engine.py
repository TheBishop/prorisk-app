"""
ProRisk Engine — Pure Monte Carlo Simulation
No domain assumptions. Works for any formula the user defines.
"""

import numpy as np
import pandas as pd
from scipy import stats
from dataclasses import dataclass, field
from typing import Any
import os
import warnings
warnings.filterwarnings("ignore")

SEED = 42

# ── All supported distributions ───────────────────────────────────────────────
DISTRIBUTIONS = {
    # ── Original distributions ────────────────────────────────────────────────
    "Normal":           (stats.norm,          False, ["mean (loc)", "std (scale)"]),
    "Log-Normal":       (stats.lognorm,       True,  ["shape (s)", "loc", "scale"]),
    "Triangular":       (stats.triang,        False, ["shape (c)", "loc", "scale"]),
    "Uniform":          (stats.uniform,       False, ["min (loc)", "range (scale)"]),
    "PERT":             (stats.beta,          False, ["alpha (a)", "beta (b)", "loc", "scale"]),
    "Gamma":            (stats.gamma,         True,  ["shape (a)", "loc", "scale"]),
    "Weibull":          (stats.weibull_min,   True,  ["shape (c)", "loc", "scale"]),
    "Beta":             (stats.beta,          False, ["alpha (a)", "beta (b)", "loc", "scale"]),
    "Exponential":      (stats.expon,         True,  ["loc", "scale"]),
    "Log-Logistic":     (stats.fisk,          True,  ["shape (c)", "loc", "scale"]),
    "Gumbel":           (stats.gumbel_r,      False, ["loc", "scale"]),
    "GEV":              (stats.genextreme,    False, ["shape (c)", "loc", "scale"]),
    "Cauchy":           (stats.cauchy,        False, ["loc", "scale"]),
    "Inv-Gamma":        (stats.invgamma,      True,  ["shape (a)", "loc", "scale"]),
    "Pareto":           (stats.pareto,        True,  ["shape (b)", "loc", "scale"]),
    "Half-Normal":      (stats.halfnorm,      False, ["loc", "scale"]),
    "Logistic":         (stats.logistic,      False, ["loc", "scale"]),
    "Rayleigh":         (stats.rayleigh,      False, ["loc", "scale"]),
    "Chi-Squared":      (stats.chi2,          False, ["df", "loc", "scale"]),
    "Burr":             (stats.burr,          True,  ["c", "d", "loc", "scale"]),
    "Gompertz":         (stats.gompertz,      True,  ["shape (c)", "loc", "scale"]),

    # ── New continuous distributions ─────────────────────────────────────────
    "BetaGeneral":      (stats.beta,          False, ["alpha (a)", "beta (b)", "loc", "scale"]),
    "BetaSubj":         (stats.beta,          False, ["alpha (a)", "beta (b)", "loc", "scale"]),
    "Burr12":           (stats.burr12,        True,  ["c", "d", "loc", "scale"]),
    "Cumul":            (stats.beta,          False, ["alpha (a)", "beta (b)", "loc", "scale"]),
    "CumulID":          (stats.beta,          False, ["alpha (a)", "beta (b)", "loc", "scale"]),
    "Dagum":            (stats.mielke,        True,  ["k", "s", "loc", "scale"]),
    "DoubleTriangular": (stats.triang,        False, ["shape (c)", "loc", "scale"]),
    "Erf":              (stats.halfnorm,      False, ["loc", "scale"]),
    "Erlang":           (stats.gamma,         True,  ["shape k (int)", "loc", "scale"]),
    "ExtValue":         (stats.gumbel_r,      False, ["loc (mu)", "scale (beta)"]),
    "ExtValueMin":      (stats.gumbel_l,      False, ["loc (mu)", "scale (beta)"]),
    "F":                (stats.f,             False, ["dfn", "dfd", "loc", "scale"]),
    "FatigueLife":      (stats.fatiguelife,   True,  ["shape (c)", "loc", "scale"]),
    "Frechet":          (stats.invweibull,    True,  ["shape (c)", "loc", "scale"]),
    "General":          (stats.gennorm,       False, ["beta (shape)", "loc", "scale"]),
    "Histogram":        (stats.uniform,       False, ["min (loc)", "range (scale)"]),
    "HypSecant":        (stats.hypsecant,     False, ["loc", "scale"]),
    "JohnsonMoments":   (stats.johnsonsu,     False, ["a", "b", "loc", "scale"]),
    "JohnsonSB":        (stats.johnsonsb,     False, ["a", "b", "loc", "scale"]),
    "JohnsonSU":        (stats.johnsonsu,     False, ["a", "b", "loc", "scale"]),
    "Kumaraswamy":      (stats.beta,          False, ["alpha (a)", "beta (b)", "loc", "scale"]),
    "Laplace":          (stats.laplace,       False, ["loc (mu)", "scale (b)"]),
    "Levy":             (stats.levy,          True,  ["loc", "scale"]),
    "Lognorm2":         (stats.lognorm,       True,  ["shape (s)", "loc", "scale"]),
    "Pareto2":          (stats.lomax,         True,  ["shape (c)", "loc", "scale"]),
    "Pearson5":         (stats.invgamma,      True,  ["shape (a)", "loc", "scale"]),
    "Pearson6":         (stats.betaprime,     True,  ["alpha (a)", "beta (b)", "loc", "scale"]),
    "Reciprocal":       (stats.reciprocal,    True,  ["low (a)", "high (b)"]),
    "Student":          (stats.t,             False, ["df (nu)", "loc", "scale"]),
    "StudentT":         (stats.t,             False, ["df (nu)", "loc", "scale"]),
    "Trigen":           (stats.triang,        False, ["shape (c)", "loc", "scale"]),
}
DIST_NAMES = list(DISTRIBUTIONS.keys())

# Safe namespace for formula evaluation
_SAFE_NS = {
    "__builtins__": {},
    "np": np, "abs": np.abs, "sqrt": np.sqrt,
    "log": np.log, "log10": np.log10, "log2": np.log2,
    "exp": np.exp, "sin": np.sin, "cos": np.cos, "tan": np.tan,
    "pi": np.pi, "e": np.e,
    "min": np.minimum, "max": np.maximum,
    "floor": np.floor, "ceil": np.ceil, "round": np.round,
    "pow": np.power,
}


# ════════════════════════════════════════════════════════════════════════════
#  DATA CLASSES
# ════════════════════════════════════════════════════════════════════════════

@dataclass
class FitResult:
    """Result of fitting a distribution to data."""
    dist_name:   str
    dist:        Any
    params:      tuple
    param_names: list[str]
    aic:         float
    bic:         float
    ks_stat:     float
    ks_pvalue:   float
    n:           int

    def sample(self, n: int) -> np.ndarray:
        return self.dist.rvs(*self.params, size=n)

    def percentile_summary(self) -> dict:
        qs = self.dist.ppf([0.001, 0.05, 0.10, 0.25, 0.50, 0.75, 0.80, 0.90, 0.95, 0.999],
                           *self.params)
        try:
            mean = float(self.dist.mean(*self.params))
            if not np.isfinite(mean):
                mean = float(np.mean(self.sample(50_000)))
        except Exception:
            mean = float(np.mean(self.sample(50_000)))
        lo  = max(float(self.dist.ppf(0.001, *self.params)), 1e-15)
        hi  = float(self.dist.ppf(0.999, *self.params))
        grd = np.linspace(lo, hi, 500)
        try:
            mode = float(grd[np.argmax(self.dist.pdf(grd, *self.params))])
        except Exception:
            mode = float(qs[4])
        return dict(
            P0_1=float(qs[0]), P5=float(qs[1]),  P10=float(qs[2]),
            P25=float(qs[3]),  P50=float(qs[4]),  P75=float(qs[5]),
            P80=float(qs[6]),  P90=float(qs[7]),  P95=float(qs[8]),  P99_9=float(qs[9]),
            Mean=mean, Mode=mode,
        )


@dataclass
class InputDef:
    """
    One uncertain (or constant) input to the model.
    source: "data" | "manual" | "constant"
    """
    name:        str
    source:      str              = "manual"   # "data"|"manual"|"constant"
    # manual / data-fitted
    dist_name:   str              = "Normal"
    params:      list             = field(default_factory=lambda: [0, 1])
    # raw data (for "data" source)
    data:        np.ndarray | None = None
    fit:         FitResult | None  = None
    # constant
    constant:    float            = 0.0
    # optional truncation
    trunc_low:   float | None     = None
    trunc_high:  float | None     = None
    # display
    unit:        str              = ""
    description: str              = ""

    def sample(self, n: int, rng: np.random.Generator) -> np.ndarray:
        if self.source == "constant":
            return np.full(n, self.constant)
        if self.source == "data" and self.fit:
            s = self.fit.sample(n)
        else:
            dist, pos_only, _ = DISTRIBUTIONS[self.dist_name]
            s = dist.rvs(*self.params, size=n,
                         random_state=rng.integers(0, 2**31))
        # Apply truncation by RESAMPLING out-of-range draws. Clipping piles
        # probability mass into spikes at the bounds and biases every
        # statistic; rejection sampling preserves the conditional (truncated)
        # distribution shape.
        if self.trunc_low is not None or self.trunc_high is not None:
            lo = self.trunc_low  if self.trunc_low  is not None else -np.inf
            hi = self.trunc_high if self.trunc_high is not None else  np.inf
            bad = (s < lo) | (s > hi)
            tries = 0
            while bad.any() and tries < 100:
                n_bad = int(bad.sum())
                if self.source == "data" and self.fit:
                    repl = self.fit.sample(n_bad)
                else:
                    dist, _, _ = DISTRIBUTIONS[self.dist_name]
                    repl = dist.rvs(*self.params, size=n_bad,
                                    random_state=rng.integers(0, 2**31))
                s[bad] = repl
                bad = (s < lo) | (s > hi)
                tries += 1
            if bad.any():
                # Bounds exclude almost all probability mass — clip the
                # stragglers rather than loop forever.
                s = np.clip(s, lo, hi)
        return s.astype(float)


@dataclass
class OutputDef:
    """One model output — a formula evaluated over samples."""
    name:    str
    formula: str
    unit:    str = ""
    description: str = ""


@dataclass
class SimResult:
    """Everything returned by a simulation run."""
    outputs:      dict[str, np.ndarray]   # name → array of n_mc values
    inputs:       dict[str, np.ndarray]   # name → array of n_mc values
    output_stats: dict[str, dict]         # name → empirical percentile summary
    output_fits:  dict[str, "FitResult | None"]  # name → best-fit distribution
    input_stats:  dict[str, dict]         # name → percentile summary dict
    tornado:      dict[str, dict]         # output_name → {input_name: importance}
    n_mc:         int
    n_valid:      dict[str, int]          # output_name → count of finite values
    warnings:     list[str]


# ════════════════════════════════════════════════════════════════════════════
#  MODEL SAVE / LOAD  (.prorisk JSON format)
# ════════════════════════════════════════════════════════════════════════════

import json as _json

PRORISK_FORMAT_VERSION = "1.0"


def save_model(
    path: str,
    inputs:  list,
    outputs: list,
    settings: dict | None = None,
    corr_matrix = None,
    corr_vars:   list | None = None,
    name:        str = "",
    description: str = "",
):
    """
    Serialise a ProRisk model to a .prorisk JSON file.

    Saves: all input definitions (name, source, dist, params, unit, description,
    truncation), all output formulas, simulation settings, correlation matrix.

    Note: raw data arrays are NOT saved (they could be large). Data-fitted
    inputs save the fitted distribution name and parameters instead.
    """
    import datetime as _dt

    def _serialise_input(inp) -> dict:
        d = {
            "name":        inp.name,
            "source":      inp.source,
            "dist_name":   inp.dist_name,
            "params":      [float(p) for p in inp.params] if inp.params else [],
            "constant":    float(inp.constant),
            "trunc_low":   float(inp.trunc_low)  if inp.trunc_low  is not None else None,
            "trunc_high":  float(inp.trunc_high) if inp.trunc_high is not None else None,
            "unit":        inp.unit,
            "description": inp.description,
        }
        # For data-fitted inputs, store the fitted dist name/params
        # (not the raw data — user re-fits from their data file if needed)
        if inp.source == "data" and inp.fit is not None:
            d["fitted_dist_name"] = inp.fit.dist_name
            d["fitted_params"]    = [float(p) for p in inp.fit.params]
        return d

    def _serialise_output(out) -> dict:
        return {
            "name":        out.name,
            "formula":     out.formula,
            "unit":        out.unit,
            "description": out.description,
        }

    model = {
        "prorisk_version": PRORISK_FORMAT_VERSION,
        "saved_at":        _dt.datetime.now().isoformat(timespec="seconds"),
        "name":            name,
        "description":     description,
        "inputs":          [_serialise_input(i)  for i in inputs],
        "outputs":         [_serialise_output(o) for o in outputs],
        "settings":        settings or {},
        "correlation": {
            "matrix": corr_matrix.tolist() if corr_matrix is not None else None,
            "vars":   corr_vars or [],
        },
    }

    with open(path, "w", encoding="utf-8") as f:
        _json.dump(model, f, indent=2)


def load_model(path: str) -> dict:
    """
    Load a .prorisk JSON file.

    Returns a dict with keys:
      inputs    — list of InputDef objects
      outputs   — list of OutputDef objects
      settings  — dict of simulation settings
      corr_matrix — np.ndarray or None
      corr_vars   — list of str
      name        — str
      description — str
      saved_at    — str
    """
    with open(path, "r", encoding="utf-8") as f:
        model = _json.load(f)

    version = model.get("prorisk_version", "unknown")
    # Future: handle version migration here

    inputs = []
    for d in model.get("inputs", []):
        inp = InputDef(
            name        = d["name"],
            source      = d["source"],
            dist_name   = d.get("dist_name", "Normal"),
            params      = d.get("params", []),
            constant    = float(d.get("constant", 0.0)),
            trunc_low   = d.get("trunc_low"),
            trunc_high  = d.get("trunc_high"),
            unit        = d.get("unit", ""),
            description = d.get("description", ""),
        )
        # Re-attach a minimal FitResult stub for data-fitted inputs
        if inp.source == "data" and "fitted_dist_name" in d:
            dn = d["fitted_dist_name"]
            params = tuple(d.get("fitted_params", []))
            if dn in DISTRIBUTIONS:
                dist_obj, _, param_names = DISTRIBUTIONS[dn]
                inp.fit = FitResult(
                    dist_name   = dn,
                    dist        = dist_obj,
                    params      = params,
                    param_names = param_names[:len(params)],
                    aic=float("nan"), bic=float("nan"),
                    ks_stat=float("nan"), ks_pvalue=float("nan"),
                    n=0,
                )
                inp.params = list(params)
        inputs.append(inp)

    outputs = [
        OutputDef(
            name        = d["name"],
            formula     = d["formula"],
            unit        = d.get("unit", ""),
            description = d.get("description", ""),
        )
        for d in model.get("outputs", [])
    ]

    corr_data = model.get("correlation", {})
    corr_raw  = corr_data.get("matrix")
    corr_matrix = np.array(corr_raw) if corr_raw is not None else None
    corr_vars   = corr_data.get("vars", [])

    return {
        "inputs":       inputs,
        "outputs":      outputs,
        "settings":     model.get("settings", {}),
        "corr_matrix":  corr_matrix,
        "corr_vars":    corr_vars,
        "name":         model.get("name", ""),
        "description":  model.get("description", ""),
        "saved_at":     model.get("saved_at", ""),
        "version":      version,
    }


# ════════════════════════════════════════════════════════════════════════════
#  DISTRIBUTION FITTING
# ════════════════════════════════════════════════════════════════════════════

def fit_distribution(x: np.ndarray,
                     top_n: int = 5) -> list[FitResult]:
    """
    Fit all candidate distributions to x via MLE.
    Returns top_n results ranked by AIC.
    """
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    n_full = len(x)
    if n_full < 5:
        raise ValueError(f"Need at least 5 data points (got {n_full}).")

    # MLE over millions of points is slow and adds no practical accuracy for
    # model selection: subsample for fitting. AIC/BIC/KS are computed on the
    # same subsample so candidate rankings stay comparable.
    FIT_CAP = 10_000
    if n_full > FIT_CAP:
        _sub_rng = np.random.default_rng(SEED)
        x = np.sort(_sub_rng.choice(x, FIT_CAP, replace=False))

    results = []
    _fit_cache = {}   # (id(dist), constraints) -> result, so names that alias
                      # the same scipy dist (six map to beta) fit only once
    for name, (dist, pos_only, param_names) in DISTRIBUTIONS.items():
        if pos_only and np.any(x <= 0):
            continue
        if name == "Beta" and (np.any(x <= 0) or np.any(x >= 1)):
            continue
        if name == "PERT" and (np.any(x <= 0) or np.any(x >= 1)):
            continue
        try:
            constraint = ("floc0" if pos_only
                          else "floc0fscale1" if name in ("Beta", "PERT")
                          else "free")
            ck = (id(dist), constraint)
            if ck in _fit_cache:
                params, ll, ks_s, ks_p = _fit_cache[ck]
            else:
                if pos_only:
                    params = dist.fit(x, floc=0)
                elif name in ("Beta", "PERT"):
                    params = dist.fit(x, floc=0, fscale=1)
                else:
                    params = dist.fit(x)
                ll = np.sum(dist.logpdf(x, *params))
                ks_s, ks_p = stats.kstest(x, lambda v: dist.cdf(v, *params))
                _fit_cache[ck] = (params, ll, ks_s, ks_p)
            k   = len(params)
            aic = 2*k - 2*ll
            bic = k*np.log(len(x)) - 2*ll
            if not np.isfinite(aic):
                continue
            pn = param_names[:len(params)]
            results.append(FitResult(
                dist_name=name, dist=dist, params=params,
                param_names=pn,
                aic=aic, bic=bic,  # full float precision — display layer formats
                ks_stat=round(float(ks_s), 6),
                ks_pvalue=round(float(ks_p), 6),
                n=n_full,
            ))
        except Exception:
            continue

    results.sort(key=lambda r: r.aic)
    return results[:top_n]


def empirical_stats(x: np.ndarray) -> dict:
    x = x[np.isfinite(x)]
    qs   = np.percentile(x, [0.1, 5, 10, 25, 50, 75, 80, 90, 95, 99.9])
    # gaussian_kde requires at least 2 distinct values; fall back to median for mode
    if len(x) >= 2 and np.std(x) > 0:
        # KDE is O(n * grid): a 50k subsample locates the mode to well within
        # plotting resolution even for multi-million-draw runs.
        xk = x if len(x) <= 50_000 else \
             np.random.default_rng(SEED).choice(x, 50_000, replace=False)
        kde  = stats.gaussian_kde(xk)
        grd  = np.linspace(np.percentile(x, 1), np.percentile(x, 99), 500)
        mode = float(grd[np.argmax(kde(grd))])
    else:
        mode = float(qs[4])  # degenerate / constant array — mode == median
    return dict(
        P0_1=float(qs[0]), P5=float(qs[1]),  P10=float(qs[2]),
        P25=float(qs[3]),  P50=float(qs[4]),  P75=float(qs[5]),
        P80=float(qs[6]),  P90=float(qs[7]),  P95=float(qs[8]),  P99_9=float(qs[9]),
        Mean=float(np.mean(x)), Mode=mode, StdDev=float(np.std(x)),
        Min=float(np.min(x)),   Max=float(np.max(x)), N=len(x),
    )


# ════════════════════════════════════════════════════════════════════════════
#  FORMULA TOOLS
# ════════════════════════════════════════════════════════════════════════════

def validate_formula(formula: str,
                     var_names: list[str]) -> tuple[bool, str]:
    """
    Dry-run formula with dummy values.
    Returns (ok, error_message).
    """
    ns = {**_SAFE_NS, **{v: 1.0 for v in var_names}}
    try:
        result = eval(formula, ns)
        if not np.isfinite(float(np.mean(result))):
            return False, "Formula returns non-finite value with test inputs."
        return True, ""
    except NameError as e:
        bad = str(e).split("'")[1] if "'" in str(e) else str(e)
        return False, f"Unknown name '{bad}' — not defined as an input above."
    except ZeroDivisionError:
        return False, "Division by zero with test inputs."
    except SyntaxError as e:
        return False, f"Syntax error: {e.msg}"
    except Exception as e:
        return False, str(e)


def eval_formula(formula: str,
                 samples: dict[str, np.ndarray]) -> np.ndarray:
    """Evaluate formula vectorised over all MC samples."""
    ns = {**_SAFE_NS, **samples}
    result = eval(formula, ns)
    return np.asarray(result, dtype=float)


# ════════════════════════════════════════════════════════════════════════════
#  CORRELATION  (Iman-Conover rank reordering)
# ════════════════════════════════════════════════════════════════════════════

def apply_correlation(samples: dict[str, np.ndarray],
                      corr_matrix: np.ndarray,
                      var_names: list[str]) -> dict[str, np.ndarray]:
    """
    Iman-Conover method: reorder samples to match a target
    Spearman rank correlation matrix without changing marginal distributions.
    """
    n  = len(next(iter(samples.values())))
    k  = len(var_names)
    rng = np.random.default_rng(SEED)

    # Cholesky of target correlation
    try:
        L = np.linalg.cholesky(corr_matrix)
    except np.linalg.LinAlgError:
        # Not positive definite — nearest PD
        eigvals, eigvecs = np.linalg.eigh(corr_matrix)
        eigvals = np.clip(eigvals, 1e-8, None)
        corr_matrix = eigvecs @ np.diag(eigvals) @ eigvecs.T
        L = np.linalg.cholesky(corr_matrix)

    # Generate correlated normal scores
    Z = rng.standard_normal((n, k))
    S = Z @ L.T

    # Reorder each input sample to match rank structure of S
    result = {}
    for i, v in enumerate(var_names):
        target_ranks = stats.rankdata(S[:, i]).astype(int) - 1
        sorted_orig  = np.sort(samples[v])
        result[v]    = sorted_orig[target_ranks]

    return result


# ════════════════════════════════════════════════════════════════════════════
#  TORNADO  (sensitivity analysis)
# ════════════════════════════════════════════════════════════════════════════

def _formula_vars(formula: str) -> set:
    """Return the set of identifier names referenced in a formula.
    Uses the AST so it is robust (won't match names inside function calls like
    'log' as variables, and ignores numbers/operators)."""
    import ast as _ast
    names = set()
    try:
        tree = _ast.parse(formula, mode="eval")
        for node in _ast.walk(tree):
            if isinstance(node, _ast.Name):
                names.add(node.id)
    except Exception:
        # Fall back to a simple identifier regex if the formula won't parse
        import re as _re
        names = set(_re.findall(r"[A-Za-z_][A-Za-z0-9_]*", formula))
    # Drop known function/constant names from the safe namespace
    return {n for n in names if n not in _SAFE_NS}


def _root_inputs_for_output(out_name: str,
                            formula_map: dict,
                            input_names: set,
                            _seen=None) -> set:
    """Trace an output's formula back to the root INPUT names that feed it,
    following references through any intermediate outputs.

    formula_map: {name: formula} for every output
    input_names: set of all model input names
    """
    if _seen is None:
        _seen = set()
    if out_name in _seen:
        return set()          # guard against cycles
    _seen.add(out_name)

    roots = set()
    formula = formula_map.get(out_name, "")
    for var in _formula_vars(formula):
        if var in input_names:
            roots.add(var)                     # a real model input
        elif var in formula_map:
            # references another output → recurse into its formula
            roots |= _root_inputs_for_output(var, formula_map,
                                             input_names, _seen)
    return roots


def compute_tornado(input_samples: dict[str, np.ndarray],
                    output_samples: np.ndarray,
                    method: str = "spearman") -> dict[str, float]:
    """
    Rank inputs by their contribution to output variance.
    Returns {input_name: importance_score}, sorted descending.
    method: "spearman" (rank correlation) or "pearson"
    """
    out = np.asarray(output_samples, dtype=float)
    scores = {}
    for name, arr in input_samples.items():
        arr = np.asarray(arr, dtype=float)
        # Pair row-by-row; lengths must match for a meaningful correlation.
        # (Slicing unequal arrays silently scrambles pairs and corrupts the
        # ranking, so truncate to the common length only as a last resort.)
        m = min(len(arr), len(out))
        inp, o = arr[:m], out[:m]
        valid = np.isfinite(inp) & np.isfinite(o)
        if valid.sum() < 10:
            scores[name] = 0.0
            continue
        if method == "spearman":
            r, _ = stats.spearmanr(inp[valid], o[valid])
        else:
            r, _ = stats.pearsonr(inp[valid], o[valid])
        scores[name] = float(r) if np.isfinite(r) else 0.0

    return dict(sorted(scores.items(), key=lambda x: abs(x[1]), reverse=True))


# ════════════════════════════════════════════════════════════════════════════
#  MAIN SIMULATE FUNCTION
# ════════════════════════════════════════════════════════════════════════════

def simulate(
    inputs:      list[InputDef],
    outputs:     list[OutputDef],
    n_mc:        int = 10_000,
    corr_matrix: np.ndarray | None = None,
    corr_vars:   list[str] | None  = None,
    progress_cb  = None,             # optional callable(pct: int)
    tornado_method: str = "spearman",   # "spearman" | "pearson"
    output_cb    = None,             # optional callable(name, partial_dict) — fires
                                     # as each output finishes, for streaming UIs
) -> SimResult:
    """
    Core simulation engine.

    1. Sample all inputs (n_mc draws each)
    2. Apply correlation if specified
    3. Evaluate each output formula
    4. Compute statistics and tornado for each output
    """
    rng = np.random.default_rng(SEED)
    warns = []

    if progress_cb: progress_cb(5)

    # ── Step 1: Sample inputs ─────────────────────────────────────────────────
    input_samples: dict[str, np.ndarray] = {}
    stochastic_names = []   # non-constant inputs

    for inp in inputs:
        try:
            s = inp.sample(n_mc, rng)
        except Exception as e:
            raise ValueError(f"Error sampling input '{inp.name}': {e}")
        input_samples[inp.name] = s
        if inp.source != "constant":
            stochastic_names.append(inp.name)

    if progress_cb: progress_cb(25)

    # ── Step 2: Apply correlation ─────────────────────────────────────────────
    if (corr_matrix is not None and corr_vars and
            len(corr_vars) >= 2):
        present = [v for v in corr_vars if v in input_samples]
        if len(present) >= 2:
            sub_corr = corr_matrix[
                np.ix_([corr_vars.index(v) for v in present],
                       [corr_vars.index(v) for v in present])
            ]
            corr_samples = apply_correlation(
                {v: input_samples[v] for v in present},
                sub_corr, present
            )
            input_samples.update(corr_samples)

    if progress_cb: progress_cb(40)

    # ── Step 3: Evaluate each output formula ──────────────────────────────────
    output_samples: dict[str, np.ndarray]        = {}
    output_stats:   dict[str, dict]              = {}
    output_fits:    dict[str, "FitResult | None"] = {}
    tornado_results: dict[str, dict]             = {}
    n_valid: dict[str, int]                      = {}

    # Namespace grows as each output is evaluated so later outputs can reference
    # earlier ones (e.g. chronic_exp = avg_exp * exp_freq * exp_duration).
    eval_ns = dict(input_samples)

    for i, out in enumerate(outputs):
        pct = 40 + int(50 * (i+1) / len(outputs))
        try:
            raw = eval_formula(out.formula, eval_ns)
        except Exception as e:
            raise ValueError(f"Error in formula '{out.name}': {e}")

        valid_mask = np.isfinite(raw)
        n_fin      = int(valid_mask.sum())
        n_valid[out.name] = n_fin

        if n_fin == 0:
            raise ValueError(
                f"Output '{out.name}': formula produced no finite values. "
                "Check your formula and inputs.")

        if n_fin < n_mc * 0.5:
            warns.append(
                f"Output '{out.name}': {n_mc - n_fin:,} of {n_mc:,} draws "
                "were non-finite and excluded.")

        clean = raw[valid_mask]
        output_samples[out.name] = clean
        # Keep the FULL-LENGTH array (with NaNs) in the namespace: later output
        # formulas that reference this one must stay row-aligned with the input
        # samples. Non-finite rows propagate and are masked per-output.
        eval_ns[out.name] = raw

        # Statistics
        output_stats[out.name] = empirical_stats(clean)

        # Fit best distribution to output
        try:
            fits = fit_distribution(clean, top_n=1)
            output_fits[out.name] = fits[0] if fits else None
        except Exception:
            output_fits[out.name] = None

        # Tornado — only correlate inputs that ACTUALLY feed this output's
        # formula (traced back through any intermediate outputs). Previously
        # every stochastic input was shown, including ones not in the formula,
        # which was misleading. We still restrict to stochastic inputs because a
        # constant has no variance to correlate.
        _formula_map = {o.name: o.formula for o in outputs}
        _input_name_set = {i.name for i in inputs}
        _relevant = _root_inputs_for_output(out.name, _formula_map,
                                            _input_name_set)
        inp_for_tornado = {
            k: v[valid_mask] for k, v in input_samples.items()
            if k in stochastic_names and k in _relevant
        }
        tornado_results[out.name] = compute_tornado(inp_for_tornado, clean,
                                                     method=tornado_method)

        # Stream this output's complete result to the UI the instant it is
        # ready, so a 20-output run shows result #1 in ~2s instead of making
        # the user wait for all 20. The inputs were sampled once and are shared,
        # so every streamed output is mutually consistent (same random draws).
        if output_cb:
            output_cb(out.name, {
                "samples": clean,
                "stats":   output_stats[out.name],
                "fit":     output_fits[out.name],
                "tornado": tornado_results[out.name],
                "n_valid": n_fin,
                "index":   i,
                "total":   len(outputs),
            })

        if progress_cb: progress_cb(pct)

    # ── Step 4: Input statistics ──────────────────────────────────────────────
    input_stats: dict[str, dict] = {}
    for inp in inputs:
        s = input_samples[inp.name]
        if inp.source == "constant":
            input_stats[inp.name] = {k: inp.constant for k in
                ["P0_1","P5","P10","P25","P50","P75","P90","P95","P99_9",
                 "Mean","Mode","StdDev","Min","Max","N"]}
        else:
            try:
                input_stats[inp.name] = empirical_stats(s)
            except Exception:
                input_stats[inp.name] = {}

    if progress_cb: progress_cb(100)

    return SimResult(
        outputs       = output_samples,
        inputs        = input_samples,
        output_stats  = output_stats,
        output_fits   = output_fits,
        input_stats   = input_stats,
        tornado       = tornado_results,
        n_mc          = n_mc,
        n_valid       = n_valid,
        warnings      = warns,
    )




# ════════════════════════════════════════════════════════════════════════════
#  SCENARIO COMPARISON
# ════════════════════════════════════════════════════════════════════════════

from dataclasses import dataclass, field
from copy import deepcopy

@dataclass
class Scenario:
    """
    A named set of input overrides applied on top of the base model.
    overrides: {input_name: InputDef}  — only inputs that differ are listed.
    """
    name:      str
    color:     str = "#02C39A"
    overrides: dict = field(default_factory=dict)


def apply_scenario(base_inputs: list, scenario: Scenario) -> list:
    """
    Return a copy of base_inputs with scenario overrides applied.
    Inputs not in overrides are kept exactly as-is (same object reference is fine
    since simulate() only reads from them).
    """
    result = []
    for inp in base_inputs:
        if inp.name in scenario.overrides:
            result.append(scenario.overrides[inp.name])
        else:
            result.append(inp)
    return result


def run_scenarios(
    base_inputs:  list,
    outputs:      list,
    scenarios:    list,           # list[Scenario]
    n_mc:         int   = 10_000,
    include_base: bool  = True,   # always simulate the base model too
    corr_matrix         = None,
    corr_vars:    list  = None,
) -> dict:
    """
    Run the same model under multiple scenarios and return a comparison dict.

    Returns:
        {
          "base":        SimResult | None,
          "scenarios":   [(Scenario, SimResult), ...],
          "all_results": [(label, SimResult), ...],   # base first if included
          "comparison":  {output_name: {scenario_label: stat_dict}}
        }
    """
    all_results = []

    if include_base:
        base_result = simulate(
            inputs      = base_inputs,
            outputs     = outputs,
            n_mc        = n_mc,
            corr_matrix = corr_matrix,
            corr_vars   = corr_vars,
        )
        all_results.append(("Base", base_result))
    else:
        base_result = None

    scenario_results = []
    for sc in scenarios:
        sc_inputs = apply_scenario(base_inputs, sc)
        sc_result = simulate(
            inputs      = sc_inputs,
            outputs     = outputs,
            n_mc        = n_mc,
            corr_matrix = corr_matrix,
            corr_vars   = corr_vars,
        )
        scenario_results.append((sc, sc_result))
        all_results.append((sc.name, sc_result))

    # Build comparison table: output → scenario_label → stats
    comparison = {}
    for out in outputs:
        comparison[out.name] = {}
        for label, res in all_results:
            comparison[out.name][label] = res.output_stats.get(out.name, {})

    return {
        "base":        base_result,
        "scenarios":   scenario_results,
        "all_results": all_results,
        "comparison":  comparison,
    }

# ════════════════════════════════════════════════════════════════════════════
#  STRESS TESTING
# ════════════════════════════════════════════════════════════════════════════

def stress_test(
    inputs:      list,
    outputs:     list,
    target_input: str,
    stress_values: list[float],
    n_mc:         int = 10_000,
    corr_matrix = None,
    corr_vars:   list | None = None,
) -> dict:
    """
    Fix one input to each value in stress_values, run the full simulation
    for each, and return how the outputs respond.

    Returns:
        {
          "input_name": str,
          "stress_values": [v1, v2, ...],
          "results": {
              output_name: {
                  "P5":   [p5_at_v1, p5_at_v2, ...],
                  "P50":  [...],
                  "P95":  [...],
                  "Mean": [...],
              }
          }
        }
    """
    # Find the target input
    base_inp = next((i for i in inputs if i.name == target_input), None)
    if base_inp is None:
        raise ValueError(f"Input '{target_input}' not found.")

    results_by_output = {out.name: {"P5":[],"P50":[],"P95":[],"Mean":[]}
                         for out in outputs}

    for val in stress_values:
        # Build modified input list: target becomes a constant
        modified = []
        for inp in inputs:
            if inp.name == target_input:
                forced = InputDef(
                    name        = inp.name,
                    source      = "constant",
                    constant    = float(val),
                    unit        = inp.unit,
                    description = inp.description,
                )
                modified.append(forced)
            else:
                modified.append(inp)

        result = simulate(
            inputs      = modified,
            outputs     = outputs,
            n_mc        = n_mc,
            corr_matrix = corr_matrix,
            corr_vars   = corr_vars,
        )

        for out in outputs:
            s = result.output_stats.get(out.name, {})
            results_by_output[out.name]["P5"].append(s.get("P5", float("nan")))
            results_by_output[out.name]["P50"].append(s.get("P50", float("nan")))
            results_by_output[out.name]["P95"].append(s.get("P95", float("nan")))
            results_by_output[out.name]["Mean"].append(s.get("Mean", float("nan")))

    return {
        "input_name":   target_input,
        "stress_values": stress_values,
        "results":       results_by_output,
    }


# ════════════════════════════════════════════════════════════════════════════
#  CONVERGENCE ANALYSIS
# ════════════════════════════════════════════════════════════════════════════

def convergence_analysis(
    inputs:  list,
    outputs: list,
    tol:     float = 0.01,        # stop when every tracked stat moves < 1% per step
    max_n:   int   = 200_000,     # safety cap only — never runs past this
    min_n:   int   = 200,         # first sample size
    growth:  float = 1.6,         # multiply n by this each step
    patience: int  = 2,           # consecutive in-tolerance steps required to stop
    corr_matrix = None,
    corr_vars: list | None = None,
    progress_cb = None,           # optional callable(n_current, converged_bool)
) -> dict:
    """
    Adaptive convergence: keep increasing the sample size until the percentile
    estimates stop moving, then stop automatically. The user does NOT have to
    guess a sample ceiling — convergence is detected.

    Stopping rule:
        At each step the sample size grows by `growth`. For every output and
        every tracked percentile (P5, P50, P95) the relative change from the
        previous step is measured. When the LARGEST such change stays below
        `tol` for `patience` consecutive steps, the run stops and the model is
        declared converged. `max_n` is only a hard safety cap.

    Returns:
        {
          "n_values":   [n1, n2, ...],
          "converged":  bool,
          "converged_n": int | None,   # the n at which tolerance was met
          "tol":        float,
          "max_rel_change": [rc1, rc2, ...],   # largest relative move per step
          "output_name": {"P5": [...], "P50": [...], "P95": [...]},
        }
    """
    n_values        = []
    max_rel_change  = []
    conv = {out.name: {"P5": [], "P50": [], "P95": []} for out in outputs}

    prev_stats   = None     # {out: {stat: value}} from the previous step
    in_tol_count = 0
    converged    = False
    converged_n  = None

    n = int(min_n)
    while True:
        result = simulate(
            inputs      = inputs,
            outputs     = outputs,
            n_mc        = n,
            corr_matrix = corr_matrix,
            corr_vars   = corr_vars,
        )

        cur_stats = {}
        for out in outputs:
            s = result.output_stats.get(out.name, {})
            for stat in ("P5", "P50", "P95"):
                conv[out.name][stat].append(s.get(stat, float("nan")))
            cur_stats[out.name] = {st: s.get(st, float("nan"))
                                   for st in ("P5", "P50", "P95")}
        n_values.append(n)

        # Relative change vs previous step
        if prev_stats is None:
            step_rc = float("inf")          # no baseline yet
        else:
            worst = 0.0
            for out in outputs:
                for stat in ("P5", "P50", "P95"):
                    a = prev_stats[out.name][stat]
                    b = cur_stats[out.name][stat]
                    if not (np.isfinite(a) and np.isfinite(b)):
                        continue
                    denom = max(abs(a), abs(b), 1e-12)
                    worst = max(worst, abs(b - a) / denom)
            step_rc = worst
        max_rel_change.append(step_rc)

        if progress_cb:
            progress_cb(n, converged)

        # Stopping logic
        if step_rc < tol:
            in_tol_count += 1
            if in_tol_count >= patience and converged_n is None:
                converged   = True
                converged_n = n
        else:
            in_tol_count = 0

        # Carry the current stats forward so the NEXT step can measure change
        # against them. (Without this, prev_stats stays None and every step is
        # treated as the baseline, so convergence is never detected.)
        prev_stats = cur_stats

        if converged:
            break
        if n >= max_n:
            break
        n = min(int(n * growth), max_n)

    return {
        "n_values":       n_values,
        "converged":      converged,
        "converged_n":    converged_n,
        "tol":            tol,
        "max_rel_change": max_rel_change,
        **conv,
    }


# ════════════════════════════════════════════════════════════════════════════
#  EXCEL EXPORT  -  multi-sheet professional layout
# ════════════════════════════════════════════════════════════════════════════

def export_excel(
    path: str,
    result,
    inputs:  list,
    outputs: list,
    theme:   str  = "Navy",
    num_fmt: str  = "auto",
    include_input_stats:  bool = True,
    include_output_stats: bool = True,
    include_tornado:      bool = True,
    include_raw_samples:  int  = 0,
    target_path:  str | None = None,
    sheet_prefix: str = "ProRisk",
    on_conflict:  str = "timestamp",
):
    """
    Multi-sheet Excel export.
    New file (target_path=None): Contents, Inputs, one sheet per output, Samples.
    Inject mode (target_path=existing file): adds sheets without touching existing ones.
    """
    import os as _os, datetime as _dt
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    THEMES = {
        "Navy":    {"t":"0A1628","h1":"1A3A6B","h2":"2451A3","alt":"0D2040"},
        "Teal":    {"t":"053D2D","h1":"065F46","h2":"047857","alt":"064E3B"},
        "Slate":   {"t":"1E293B","h1":"334155","h2":"475569","alt":"273549"},
        "Carbon":  {"t":"111827","h1":"1F2937","h2":"374151","alt":"1A2433"},
        "Minimal": {"t":"2D3748","h1":"4A5568","h2":"718096","alt":"374151"},
    }
    th = THEMES.get(theme, THEMES["Navy"])

    STAT_KEYS = ["Min","P0_1","P5","P10","P25","P50","P75","P80","P90","P95","P99_9",
                 "Max","Mean","Mode","StdDev"]
    STAT_LABELS = {
        "Min":"Minimum","P0_1":"0.1%","P5":"P5","P10":"P10","P25":"P25",
        "P50":"P50 (Median)","P75":"P75","P80":"P80 ★","P90":"P90","P95":"P95",
        "P99_9":"P99.9","Max":"Maximum","Mean":"Mean","Mode":"Mode","StdDev":"Std Dev",
    }
    thin = Border(**{s: Side(style="thin", color="CBD5E1")
                     for s in ("left","right","top","bottom")})

    def _f(v):
        if v is None or (isinstance(v, float) and not np.isfinite(v)):
            return "N/A"
        try:
            fv = float(v)
        except Exception:
            return str(v)
        if num_fmt == "scientific": return f"{fv:.4e}"
        if num_fmt == "fixed":      return f"{fv:.6f}"
        return f"{fv:.4e}" if (abs(fv)<1e-3 or abs(fv)>1e5) and fv!=0 else f"{fv:.6g}"

    # Workbook setup
    _inject = (target_path is not None and _os.path.isfile(target_path))
    wb = load_workbook(target_path) if _inject else Workbook()

    def _safe(name):
        name = name[:31]
        if name not in wb.sheetnames:
            return name
        if on_conflict == "error":
            raise ValueError(f"Sheet '{name}' already exists in {target_path}")
        if on_conflict == "overwrite":
            del wb[name]; return name
        ts = _dt.datetime.now().strftime("%m%d %H%M")
        return f"{name[:24]} {ts}"[:31]

    def _stitle(base):
        return f"{sheet_prefix} - {base}" if _inject else base

    def _mkws(base):
        safe = _safe(_stitle(base))
        ws   = wb.create_sheet(title=safe)
        ws.sheet_view.showGridLines = False
        return ws, safe

    def _hdr(ws, r, c, txt, bg, fg="FFFFFF", span=1, sz=11, bold=True):
        cell = ws.cell(row=r, column=c, value=txt)
        cell.font      = Font(bold=bold, color=fg, name="Calibri", size=sz)
        cell.fill      = PatternFill("solid", fgColor=bg)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border    = thin
        if span > 1:
            ws.merge_cells(start_row=r, start_column=c,
                           end_row=r, end_column=c+span-1)

    def _val(ws, r, c, v, left=False, bold=False, bg=None, fg="000000"):
        cell = ws.cell(row=r, column=c, value=v)
        cell.font      = Font(name="Calibri", size=10, bold=bold, color=fg)
        cell.alignment = Alignment(horizontal="left" if left else "center",
                                   vertical="center")
        if bg: cell.fill = PatternFill("solid", fgColor=bg)
        cell.border = thin

    def _titblock(ws, title, subtitle=""):
        ws.merge_cells("A1:N1")
        c = ws["A1"]
        c.value = title
        c.font  = Font(bold=True, size=16, color="FFFFFF", name="Calibri")
        c.fill  = PatternFill("solid", fgColor=th["t"])
        c.alignment = Alignment(horizontal="left", vertical="center")
        ws.row_dimensions[1].height = 32
        ws.merge_cells("A2:N2")
        c2 = ws["A2"]
        c2.value = subtitle
        c2.font  = Font(italic=True, size=10, color="FFFFFF", name="Calibri")
        c2.fill  = PatternFill("solid", fgColor=th["h1"])
        c2.alignment = Alignment(horizontal="left", vertical="center")
        ws.row_dimensions[2].height = 18
        return 4

    registry = []   # (safe_title, description, n_rows)

    # TOC (new file only)
    toc = None; toc_row = 4
    if not _inject:
        toc = wb.active
        toc.title = "Contents"
        toc.sheet_view.showGridLines = False
        for w, col in [(32,"A"),(24,"B"),(18,"C")]:
            toc.column_dimensions[col].width = w
        toc.merge_cells("A1:C1")
        tc      = toc["A1"]
        tc.value = "ProRisk  -  Monte Carlo Simulation Results"
        tc.font  = Font(bold=True, size=18, color="FFFFFF", name="Calibri")
        tc.fill  = PatternFill("solid", fgColor=th["t"])
        tc.alignment = Alignment(horizontal="left", vertical="center")
        toc.row_dimensions[1].height = 40
        toc.merge_cells("A2:C2")
        sc      = toc["A2"]
        sc.value = (f"{result.n_mc:,} simulations  -  "
                    f"{len(inputs)} inputs  -  {len(outputs)} outputs")
        sc.font  = Font(italic=True, size=10, color="FFFFFF", name="Calibri")
        sc.fill  = PatternFill("solid", fgColor=th["h1"])
        sc.alignment = Alignment(horizontal="left", vertical="center")
        toc.row_dimensions[2].height = 18
        for ci, h in enumerate(["Sheet","Contents","Rows"], 1):
            _hdr(toc, toc_row, ci, h, th["h2"], sz=10)
        toc_row += 1

    # Inputs sheet
    ws_inp, inp_t = _mkws("Inputs")
    for ci, w in enumerate([18,12,18,14,10,20,12,12], 1):
        ws_inp.column_dimensions[get_column_letter(ci)].width = w
    row = _titblock(ws_inp, "Input Definitions & Statistics",
                    f"{len(inputs)} inputs")
    if include_input_stats:
        for ci, h in enumerate(["Name","Source","Distribution","Parameters",
                                  "Unit","Description","Trunc Lo","Trunc Hi"], 1):
            _hdr(ws_inp, row, ci, h, th["h2"], sz=9)
        row += 1
        for i, inp in enumerate(inputs):
            bg = "F0F9FF" if i%2==0 else "FFFFFF"
            ds = ("Constant" if inp.source=="constant"
                  else inp.dist_name if inp.source=="manual"
                  else (inp.fit.dist_name if inp.fit else "fitted"))
            ps = (str(inp.constant) if inp.source=="constant"
                  else ", ".join(f"{round(float(p),4)}" for p in inp.params[:4]))
            for ci, v in enumerate([
                inp.name, inp.source, ds, ps, inp.unit, inp.description,
                str(inp.trunc_low)  if inp.trunc_low  is not None else "-",
                str(inp.trunc_high) if inp.trunc_high is not None else "-",
            ], 1):
                _val(ws_inp, row, ci, v, left=(ci<=2), bg=bg)
            row += 1
        row += 1
        _hdr(ws_inp, row, 1, "INPUT STATISTICS", th["t"],
             span=len(STAT_KEYS)+2, sz=11)
        row += 1
        for ci, h in enumerate(["Input","Source"]+[STAT_LABELS[k] for k in STAT_KEYS], 1):
            _hdr(ws_inp, row, ci, h, th["h2"], sz=9)
        row += 1
        for i, inp in enumerate(inputs):
            s  = result.input_stats.get(inp.name, {})
            bg = "F0FDF4" if i%2==0 else "FFFFFF"
            _val(ws_inp, row, 1, inp.name,   left=True, bold=True, bg=bg)
            _val(ws_inp, row, 2, inp.source, bg=bg)
            for ci, k in enumerate(STAT_KEYS, 3):
                _val(ws_inp, row, ci, _f(s.get(k)), bg=bg)
            row += 1
    registry.append((inp_t, "Input definitions and statistics", row))

    # One sheet per output
    for out in outputs:
        ws_out, out_t = _mkws(out.name[:28])
        s   = result.output_stats.get(out.name, {})
        for ci, w in enumerate([22,16]+[14]*20, 1):
            ws_out.column_dimensions[get_column_letter(ci)].width = w
        row = _titblock(ws_out, f"Output: {out.name}",
                        f"Formula: {out.formula}  |  Unit: {out.unit or '-'}  |  "
                        f"n={result.n_valid.get(out.name,0):,} valid draws")
        if include_output_stats:
            _hdr(ws_out, row, 1, "KEY STATISTICS", th["t"], span=4, sz=11)
            row += 1
            spairs = [("Mean",_f(s.get("Mean"))),("Median",_f(s.get("P50"))),
                      ("Std Dev",_f(s.get("StdDev"))),("Min",_f(s.get("Min"))),
                      ("Max",_f(s.get("Max"))),("Mode",_f(s.get("Mode")))]
            for i,(lbl,val) in enumerate(spairs):
                ro=i//2; co=(i%2)*2
                _hdr(ws_out,row+ro,1+co,lbl,th["alt"] if i%2==0 else th["h1"],sz=10)
                _val(ws_out,row+ro,2+co,val,bg="F8FAFC")
            row += len(spairs)//2+2
            _hdr(ws_out,row,1,"PERCENTILE TABLE",th["t"],span=2,sz=11); row+=1
            _hdr(ws_out,row,1,"Percentile",th["h2"],sz=9)
            _hdr(ws_out,row,2,f"Value ({out.unit or 'unitless'})",th["h2"],sz=9)
            row+=1
            for i,(k,lbl) in enumerate([(k,STAT_LABELS[k]) for k in STAT_KEYS]):
                bg="F0F9FF" if i%2==0 else "FFFFFF"
                _val(ws_out,row,1,lbl,bg=bg,bold=(k in ("P50","Mean")))
                _val(ws_out,row,2,_f(s.get(k)),bg=bg,bold=(k in ("P50","Mean")))
                row+=1
            row+=1
        if include_tornado:
            torn = result.tornado.get(out.name, {})
            _hdr(ws_out,row,1,"SENSITIVITY ANALYSIS (TORNADO)",th["t"],span=3,sz=11); row+=1
            for ci,h in enumerate(["Input","Rank","Spearman r"],1):
                _hdr(ws_out,row,ci,h,th["h2"],sz=9)
            row+=1
            for i,(nm,rv) in enumerate(sorted(torn.items(),
                                              key=lambda x:abs(x[1]),reverse=True)):
                bg="FFF7ED" if i%2==0 else "FFFFFF"
                _val(ws_out,row,1,nm,left=True,bg=bg)
                _val(ws_out,row,2,i+1,bg=bg)
                cell=ws_out.cell(row=row,column=3,value=round(float(rv),4))
                cell.font=Font(name="Calibri",size=10,bold=True,
                               color="065F46" if rv>=0 else "991B1B")
                cell.fill=PatternFill("solid",fgColor=bg)
                cell.alignment=Alignment(horizontal="center",vertical="center")
                cell.border=thin; row+=1
            row+=1
        registry.append((out_t, f"Output: {out.name}  |  {out.formula}", row))

    # Raw samples
    if include_raw_samples > 0:
        ws2, samp_t = _mkws("Samples")
        all_names = [i.name for i in inputs]+[o.name for o in outputs]
        for ci, nm in enumerate(all_names, 1):
            cell = ws2.cell(row=1,column=ci,value=nm)
            cell.font      = Font(bold=True,color="FFFFFF",name="Calibri",size=9)
            cell.fill      = PatternFill("solid",fgColor=th["h2"])
            cell.alignment = Alignment(horizontal="center",vertical="center")
            ws2.column_dimensions[get_column_letter(ci)].width = 16
        for ri in range(min(include_raw_samples, result.n_mc)):
            for ci, nm in enumerate(all_names, 1):
                arr2 = (result.inputs.get(nm) if nm in result.inputs
                        else result.outputs.get(nm))
                if arr2 is not None and ri < len(arr2):
                    ws2.cell(row=ri+2,column=ci,value=float(arr2[ri]))
        ws2.freeze_panes = "A2"
        registry.append((samp_t,
                         f"Raw draws (first {include_raw_samples:,} rows)",
                         include_raw_samples+2))

    # Populate TOC
    if not _inject and toc is not None:
        for i, (title, desc, n_rows) in enumerate(registry):
            bg  = "F0F9FF" if i%2==0 else "FFFFFF"
            r   = toc_row + i
            lc  = toc.cell(row=r, column=1, value=title)
            lc.hyperlink = f"#{title}!A1"
            lc.font      = Font(name="Calibri",size=10,bold=True,
                                color="1A3A6B",underline="single")
            lc.fill      = PatternFill("solid",fgColor=bg)
            lc.alignment = Alignment(horizontal="left",vertical="center")
            lc.border    = thin
            _val(toc, r, 2, desc,              left=True, bg=bg)
            _val(toc, r, 3, f"{n_rows:,} rows", bg=bg)
        toc.freeze_panes = "A5"

    wb.save(target_path if _inject else path)


# ════════════════════════════════════════════════════════════════════════════
#  REPORT GENERATION  (PDF — includes distribution plots)
# ════════════════════════════════════════════════════════════════════════════

def _fmt_val(v: float, unit: str = "") -> str:
    """Format a float value for chart labels — compact with unit suffix."""
    if not np.isfinite(v):
        return "—"
    if abs(v) >= 1_000_000:
        return f"{v/1_000_000:.2f}M"
    if abs(v) >= 1_000:
        return f"{v:,.0f}"
    if abs(v) >= 10:
        return f"{v:.1f}"
    return f"{v:.3g}"


def _build_dist_chart_image(
    samples: "np.ndarray",
    name: str,
    unit: str = "",
    fit: "FitResult | None" = None,
    width_pts: float = 400,
    height_pts: float = 220,
) -> "io.BytesIO":
    """
    Render a matplotlib histogram + KDE (+ optional fitted PDF) for one
    input or output variable and return it as a PNG BytesIO buffer.
    """
    import io
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(width_pts / 72, height_pts / 72), dpi=120)
    fig.patch.set_facecolor("#F8FAFC")
    ax.set_facecolor("#F0F6FF")

    s = samples[np.isfinite(samples)]
    if len(s) == 0:
        ax.text(0.5, 0.5, "No finite values", ha="center", va="center",
                transform=ax.transAxes, fontsize=9, color="#6B7280")
        buf = io.BytesIO()
        fig.savefig(buf, format="png", bbox_inches="tight")
        plt.close(fig)
        buf.seek(0)
        return buf

    # Histogram
    n_bins = min(60, max(20, int(len(s) ** 0.5)))
    ax.hist(s, bins=n_bins, density=True, color="#2451A3", alpha=0.55,
            edgecolor="white", linewidth=0.4, label="Histogram")

    # KDE
    try:
        from scipy.stats import gaussian_kde
        kde = gaussian_kde(s)
        xs = np.linspace(np.percentile(s, 0.5), np.percentile(s, 99.5), 400)
        ax.plot(xs, kde(xs), color="#02C39A", linewidth=2.0, label="KDE")
    except Exception:
        pass

    # Fitted PDF overlay
    if fit is not None:
        try:
            lo = np.percentile(s, 0.5)
            hi = np.percentile(s, 99.5)
            xs2 = np.linspace(lo, hi, 400)
            pdf_vals = fit.dist.pdf(xs2, *fit.params)
            pdf_vals = np.clip(pdf_vals, 0, None)
            if np.any(np.isfinite(pdf_vals) & (pdf_vals > 0)):
                ax.plot(xs2, pdf_vals, color="#E05252", linewidth=1.8,
                        linestyle="--", label=f"Fit: {fit.dist_name}")
        except Exception:
            pass

    # Key percentile lines: P5, P50, P80, P95 — industry standard markers
    p5   = float(np.percentile(s, 5))
    p50  = float(np.percentile(s, 50))
    p80  = float(np.percentile(s, 80))
    p95  = float(np.percentile(s, 95))
    mean_v = float(np.mean(s))

    # Compute a sensible y-position for labels (top 20% of axis)
    ymax = ax.get_ylim()[1] if ax.get_ylim()[1] > 0 else 1.0

    pct_lines = [
        (p5,   "P5",   "#F59E0B", ":"),
        (p50,  "P50",  "#02C39A", "-"),
        (p80,  "P80 ★","#7C3AED", "--"),
        (p95,  "P95",  "#F59E0B", ":"),
    ]
    for val, lbl, col, ls in pct_lines:
        ax.axvline(val, color=col, linewidth=1.4, linestyle=ls, alpha=0.9)
        # Stagger label heights so they don't overlap
        y_frac = {"P5": 0.88, "P50": 0.78, "P80 ★": 0.68, "P95": 0.58}
        y_pos  = ax.get_ylim()[1] * y_frac.get(lbl, 0.80)
        ax.text(val, y_pos, f" {lbl}\n {_fmt_val(val, unit)}", fontsize=6.2,
                color=col, va="top", ha="left", clip_on=True,
                fontweight="bold" if lbl == "P80 ★" else "normal")

    ax.axvline(mean_v, color="#6D28D9", linewidth=1.2, linestyle="-.", alpha=0.75,
               label="Mean")

    ax.set_xlabel(f"{name}{(' (' + unit + ')') if unit else ''}", fontsize=8,
                  color="#374151")
    ax.set_ylabel("Density", fontsize=8, color="#374151")
    ax.tick_params(labelsize=7, colors="#374151")
    for spine in ax.spines.values():
        spine.set_edgecolor("#CBD5E1")
    ax.legend(fontsize=6.5, framealpha=0.7, loc="upper right")
    ax.grid(True, alpha=0.25, color="#CBD5E1")

    fig.tight_layout(pad=0.6)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", dpi=120)
    plt.close(fig)
    buf.seek(0)
    return buf


def generate_report(
    path:    str,
    result:  "SimResult",
    inputs:  list,
    outputs: list,
    model_name:   str = "ProRisk Analysis",
    analyst_name: str = "",
    organisation: str = "",
    client_name:  str = "",
    theme:   str = "Navy",
    stress_results:      "dict | None" = None,
    scenario_results:    "dict | None" = None,
    convergence_results: "dict | None" = None,
):
    """
    Generate a professional PDF report including:
      • Cover page with metadata
      • Executive summary table
      • Input distribution charts (histogram + KDE + fitted PDF)
      • Output distribution charts
      • Percentile tables per output
      • Tornado / sensitivity tables
      • Stress test and scenario comparison tables (if provided)

    Requires: reportlab, matplotlib
    """
    import io
    import datetime as _dt
    import matplotlib
    matplotlib.use("Agg")

    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.lib.enums import TA_LEFT, TA_CENTER
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
        PageBreak, Image, HRFlowable, KeepTogether
    )
    from reportlab.platypus.flowables import Flowable

    # ── Colour palette ────────────────────────────────────────────────────────
    PALETTES = {
        "Navy":  {"bg": (10,22,40),    "h1": (26,58,107),  "h2": (36,81,163),
                  "acc": (2,195,154),  "lt": (235,244,255), "txt": (26,36,67)},
        "Teal":  {"bg": (5,61,45),     "h1": (6,95,70),    "h2": (4,120,87),
                  "acc": (52,211,153), "lt": (236,253,245), "txt": (6,61,45)},
        "Slate": {"bg": (30,41,59),    "h1": (51,65,85),   "h2": (71,85,105),
                  "acc": (148,163,184),"lt": (241,245,249), "txt": (30,41,59)},
    }
    pal = PALETTES.get(theme, PALETTES["Navy"])

    def _rgb(t):
        return colors.Color(t[0]/255, t[1]/255, t[2]/255)

    C_BG   = _rgb(pal["bg"])
    C_H1   = _rgb(pal["h1"])
    C_H2   = _rgb(pal["h2"])
    C_ACC  = _rgb(pal["acc"])
    C_LT   = _rgb(pal["lt"])
    C_TXT  = _rgb(pal["txt"])
    C_WHT  = colors.white
    C_GRY  = colors.HexColor("#CBD5E1")
    C_ROW  = colors.HexColor("#F0F6FF")

    # ── Styles ────────────────────────────────────────────────────────────────
    styles = getSampleStyleSheet()

    def _sty(name, parent="Normal", **kw):
        return ParagraphStyle(name, parent=styles[parent], **kw)

    sty_title   = _sty("PRT", fontSize=22, textColor=C_WHT, leading=28,
                        spaceAfter=6, alignment=TA_LEFT)
    sty_sub     = _sty("PRS", fontSize=11, textColor=C_ACC,  leading=16,
                        spaceAfter=4, alignment=TA_LEFT)
    sty_h1      = _sty("PRH1", fontSize=13, textColor=C_WHT, leading=18,
                        spaceBefore=8, spaceAfter=4, fontName="Helvetica-Bold")
    sty_h2      = _sty("PRH2", fontSize=11, textColor=C_TXT, leading=16,
                        spaceBefore=6, spaceAfter=3, fontName="Helvetica-Bold")
    sty_body    = _sty("PRB",  fontSize=9,  textColor=C_TXT, leading=14,
                        spaceAfter=4)
    # Wrapping cell styles so long units/names wrap inside the cell instead of
    # overflowing into the neighbouring column.
    sty_cell    = _sty("PRCELL", fontSize=8, textColor=colors.HexColor("#1F2937"),
                       leading=10, wordWrap="CJK")
    sty_cell_c  = _sty("PRCELLC", fontSize=8, textColor=colors.HexColor("#1F2937"),
                       leading=10, alignment=1, wordWrap="CJK")
    sty_meta    = _sty("PRM",  fontSize=9,  textColor=colors.HexColor("#374151"),
                        leading=13, spaceAfter=2)
    sty_small   = _sty("PRSM", fontSize=7.5, textColor=colors.HexColor("#6B7280"),
                        leading=11)
    sty_caption = _sty("PRCAP", fontSize=8, textColor=colors.HexColor("#374151"),
                        leading=12, spaceAfter=6, alignment=TA_CENTER,
                        fontName="Helvetica-Oblique")

    def _hdr_para(text, style=None):
        return Paragraph(text, style or sty_h1)

    def _tbl_style(header_bg=None, row_alt=True):
        header_bg = header_bg or C_H2
        base = [
            ("BACKGROUND",  (0,0), (-1,0),  header_bg),
            ("TEXTCOLOR",   (0,0), (-1,0),  C_WHT),
            ("FONTNAME",    (0,0), (-1,0),  "Helvetica-Bold"),
            ("FONTSIZE",    (0,0), (-1,0),  8),
            ("ALIGN",       (0,0), (-1,-1), "CENTER"),
            ("ALIGN",       (0,1), (0,-1),  "LEFT"),
            ("FONTNAME",    (0,1), (-1,-1), "Helvetica"),
            ("FONTSIZE",    (0,1), (-1,-1), 8),
            ("GRID",        (0,0), (-1,-1), 0.4, C_GRY),
            ("ROWBACKGROUNDS", (0,1), (-1,-1),
             [colors.white, C_ROW] if row_alt else [colors.white]),
            ("VALIGN",      (0,0), (-1,-1), "MIDDLE"),
            ("TOPPADDING",  (0,0), (-1,-1), 3),
            ("BOTTOMPADDING",(0,0),(-1,-1), 3),
            ("LEFTPADDING", (0,0), (-1,-1), 5),
        ]
        return TableStyle(base)

    def _fmt(v):
        if v is None or (isinstance(v, float) and not np.isfinite(v)):
            return "N/A"
        try:
            fv = float(v)
        except Exception:
            return str(v)
        return f"{fv:.4e}" if (abs(fv) < 1e-3 or abs(fv) > 1e5) and fv != 0 else f"{fv:.5g}"

    # ── Section banner helper ─────────────────────────────────────────────────
    class _Banner(Flowable):
        """Coloured full-width banner for section headings."""
        def __init__(self, text, bg=None, fg=None, height=18, font_size=11):
            super().__init__()
            self.text      = text
            self.bg        = bg or C_H1
            self.fg        = fg or C_WHT
            self.height    = height
            self.font_size = font_size
            self.width     = 0  # set by wrap

        def wrap(self, avW, avH):
            self.width = avW
            return avW, self.height + 4

        def draw(self):
            c = self.canv
            c.saveState()
            r, g, b = self.bg.red, self.bg.green, self.bg.blue
            c.setFillColorRGB(r, g, b)
            c.rect(0, 0, self.width, self.height, fill=1, stroke=0)
            c.setFillColor(self.fg)
            c.setFont("Helvetica-Bold", self.font_size)
            c.drawString(8, 4, self.text)
            c.restoreState()

    # ── Document setup ────────────────────────────────────────────────────────
    PAGE_W, PAGE_H = A4
    doc = SimpleDocTemplate(
        path, pagesize=A4,
        leftMargin=1.8*cm, rightMargin=1.8*cm,
        topMargin=1.8*cm, bottomMargin=1.8*cm,
        title=model_name,
        author=analyst_name or "ProRisk",
    )
    BODY_W = PAGE_W - 3.6*cm

    story = []
    now = _dt.datetime.now()

    STAT_KEYS = ["Min","P5","P10","P25","P50","P75","P80","P90","P95","P99_9","Max",
                 "Mean","Mode","StdDev"]
    STAT_LABELS = {
        "Min":"Min","P5":"P5","P10":"P10","P25":"P25","P50":"P50 (Median)",
        "P75":"P75","P80":"P80  ★","P90":"P90","P95":"P95","P99_9":"P99.9","Max":"Max",
        "Mean":"Mean","Mode":"Mode","StdDev":"Std Dev",
    }

    # ── PAGE 1: COVER ─────────────────────────────────────────────────────────
    class _CoverBlock(Flowable):
        def __init__(self, title, subtitle, meta_rows, width, height=200):
            super().__init__()
            self._title    = title
            self._subtitle = subtitle
            self._meta     = meta_rows
            self.width     = width
            self._height   = height

        def draw(self):
            c = self.canv
            c.saveState()
            # Size the dark panel to fit the title, subtitle, and every meta row
            # so nothing is clipped at the bottom edge. Compute needed height.
            row_h     = 14
            top_pad   = 52      # title baseline from top
            meta_top  = 30      # gap from subtitle to first meta row
            panel_h   = top_pad + meta_top + len(self._meta) * row_h + 16
            panel_h   = max(panel_h, 120)
            top_y     = self._height
            # Background panel
            c.setFillColor(C_BG)
            c.rect(0, top_y - panel_h, self.width, panel_h, fill=1, stroke=0)
            # Accent underline below the panel
            c.setFillColor(C_ACC)
            c.rect(0, top_y - panel_h - 4, self.width, 4, fill=1, stroke=0)
            # Title
            c.setFillColor(C_WHT)
            c.setFont("Helvetica-Bold", 20)
            c.drawString(20, top_y - top_pad, self._title[:72])
            # Subtitle
            c.setFont("Helvetica-Oblique", 10)
            c.setFillColor(C_ACC)
            c.drawString(20, top_y - top_pad - 20, self._subtitle)
            # Meta rows — lighter grey for a softer, more readable look
            y = top_y - top_pad - meta_top - 12
            for lbl, val in self._meta:
                c.setFillColor(C_GRY)
                c.setFont("Helvetica-Bold", 8.5)
                c.drawString(20, y, f"{lbl}:")
                c.setFillColor(colors.HexColor("#E8EEF6"))
                c.setFont("Helvetica", 8.5)
                c.drawString(140, y, str(val))
                y -= row_h
            c.restoreState()

        def wrap(self, avW, avH):
            row_h   = 14
            panel_h = 52 + 30 + len(self._meta) * row_h + 16
            self._height = max(panel_h + 10, self._height)
            return self.width, self._height

    meta_rows = [
        ("Prepared by",   analyst_name  or "—"),
        ("Organisation",  organisation  or "—"),
        ("Prepared for",  client_name   or "—"),
        ("Date / Time",   now.strftime("%d %B %Y  %H:%M")),
        ("Simulations",   f"{result.n_mc:,}"),
        ("Inputs",        str(len(inputs))),
        ("Outputs",       str(len(outputs))),
        ("Tool",          "ProRisk — Probabilistic Risk Analysis"),
    ]
    story.append(_CoverBlock(
        title    = model_name,
        subtitle = "Probabilistic Risk Assessment Report",
        meta_rows= meta_rows,
        width    = BODY_W,
        height   = 210,
    ))
    story.append(Spacer(1, 0.5*cm))

    # Table of contents (simple list)
    story.append(_Banner("Contents", font_size=10))
    story.append(Spacer(1, 4))
    toc_items = ["1.  Executive Summary",
                 "2.  Input Distributions",
                 "3.  Output Results",
                 "4.  Sensitivity Analysis (Tornado)"]
    if stress_results:      toc_items.append("5.  Stress Test")
    if scenario_results:    toc_items.append("6.  Scenario Comparison")
    if convergence_results: toc_items.append("7.  Convergence Analysis")
    for item in toc_items:
        story.append(Paragraph(item, sty_meta))
    story.append(PageBreak())

    # ── SECTION 1: EXECUTIVE SUMMARY ─────────────────────────────────────────
    story.append(_Banner("1.  Executive Summary"))
    story.append(Spacer(1, 6))
    hdrs = ["Output", "Unit", "P5", "P50 (Median)", "P80 ★", "P95", "Mean", "Std Dev", "Best Fit"]
    rows = [hdrs]
    for out in outputs:
        s   = result.output_stats.get(out.name, {})
        fit = (result.output_fits or {}).get(out.name)
        rows.append([
            Paragraph(str(out.name), sty_cell),
            Paragraph(str(out.unit or "—"), sty_cell),
            _fmt(s.get("P5")),    _fmt(s.get("P50")),
            _fmt(s.get("P80")),   _fmt(s.get("P95")),
            _fmt(s.get("Mean")),  _fmt(s.get("StdDev")),
            Paragraph(str(fit.dist_name if fit else "N/A"), sty_cell),
        ])
    col_w = [BODY_W * f for f in [0.17, 0.09, 0.085, 0.095, 0.085, 0.085, 0.085, 0.085, 0.12]]
    t = Table(rows, colWidths=col_w, repeatRows=1)
    t.setStyle(_tbl_style())
    story.append(t)
    story.append(Spacer(1, 0.3*cm))
    story.append(PageBreak())

    # ── SECTION 2: INPUT DISTRIBUTIONS ───────────────────────────────────────
    story.append(_Banner("2.  Input Distributions"))
    story.append(Spacer(1, 6))

    # Input definitions table
    inp_hdrs = ["Name", "Source", "Distribution", "Parameters", "Unit"]
    inp_rows = [inp_hdrs]
    for inp in inputs:
        ds = ("Constant" if inp.source == "constant"
              else inp.dist_name if inp.source == "manual"
              else (inp.fit.dist_name if inp.fit else "fitted"))
        ps = (str(inp.constant) if inp.source == "constant"
              else ", ".join(f"{round(float(p), 4)}" for p in inp.params[:4]))
        inp_rows.append([
            Paragraph(str(inp.name), sty_cell),
            Paragraph(str(inp.source), sty_cell),
            Paragraph(str(ds), sty_cell),
            Paragraph(str(ps), sty_cell),
            Paragraph(str(inp.unit or "—"), sty_cell),
        ])
    cw2 = [BODY_W * f for f in [0.20, 0.11, 0.17, 0.34, 0.18]]
    t2 = Table(inp_rows, colWidths=cw2, repeatRows=1)
    t2.setStyle(_tbl_style())
    story.append(t2)
    story.append(Spacer(1, 0.4*cm))

    # Charts — two per row
    IMG_W = BODY_W * 0.48
    IMG_H = IMG_W * (220 / 400)
    inp_pairs = []
    for inp in inputs:
        if inp.source == "constant":
            continue
        arr = result.inputs.get(inp.name)
        if arr is None or len(arr) == 0:
            continue
        fit_obj = inp.fit if inp.source == "data" else None
        buf = _build_dist_chart_image(arr, inp.name, inp.unit, fit_obj,
                                      width_pts=400, height_pts=220)
        img = Image(buf, width=IMG_W, height=IMG_H)
        caption = Paragraph(
            f"<b>{inp.name}</b> — {inp.dist_name if inp.source=='manual' else 'data-fitted'}"
            + (f"  |  unit: {inp.unit}" if inp.unit else ""),
            sty_caption
        )
        inp_pairs.append((img, caption))

    # Lay out 2-column grid
    for i in range(0, len(inp_pairs), 2):
        left  = inp_pairs[i]
        right = inp_pairs[i+1] if i+1 < len(inp_pairs) else (Spacer(1,1), Spacer(1,1))
        grid = Table(
            [[left[0], right[0]], [left[1], right[1]]],
            colWidths=[BODY_W * 0.49, BODY_W * 0.49],
        )
        grid.setStyle(TableStyle([
            ("VALIGN",  (0,0), (-1,-1), "TOP"),
            ("ALIGN",   (0,0), (-1,-1), "CENTER"),
            ("LEFTPADDING",  (0,0), (-1,-1), 2),
            ("RIGHTPADDING", (0,0), (-1,-1), 2),
        ]))
        story.append(KeepTogether([grid, Spacer(1, 6)]))

    story.append(PageBreak())

    # ── SECTION 3: OUTPUT RESULTS ─────────────────────────────────────────────
    story.append(_Banner("3.  Output Results"))
    story.append(Spacer(1, 6))

    for out in outputs:
        s   = result.output_stats.get(out.name, {})
        fit = (result.output_fits or {}).get(out.name)

        story.append(Paragraph(f"{out.name}", sty_h2))
        story.append(Paragraph(
            f"Formula: <i>{out.formula}</i>"
            + (f"  |  Unit: {out.unit}" if out.unit else "")
            + f"  |  n = {result.n_valid.get(out.name, 0):,} valid draws",
            sty_small
        ))
        story.append(Spacer(1, 4))

        # Distribution chart
        arr = result.outputs.get(out.name)
        if arr is not None and len(arr) > 0:
            buf = _build_dist_chart_image(arr, out.name, out.unit, fit,
                                          width_pts=480, height_pts=240)
            img = Image(buf, width=BODY_W * 0.72, height=BODY_W * 0.72 * (240/480))
            caption = Paragraph(
                f"Output distribution for <b>{out.name}</b>"
                + (f"  —  Best fit: {fit.dist_name}" if fit else ""),
                sty_caption
            )
            story.append(KeepTogether([img, caption, Spacer(1, 6)]))

        # Percentile table
        ptbl_rows = [["Percentile", f"Value ({out.unit or 'unitless'})"]]
        for k in STAT_KEYS:
            ptbl_rows.append([STAT_LABELS[k], _fmt(s.get(k))])
        pt = Table(ptbl_rows, colWidths=[BODY_W*0.35, BODY_W*0.35], repeatRows=1)
        pt.setStyle(_tbl_style())
        story.append(pt)
        story.append(Spacer(1, 0.5*cm))

    story.append(PageBreak())

    # ── SECTION 4: SENSITIVITY ────────────────────────────────────────────────
    story.append(_Banner("4.  Sensitivity Analysis (Tornado)"))
    story.append(Spacer(1, 6))

    for out in outputs:
        torn = result.tornado.get(out.name, {})
        story.append(Paragraph(f"Output: {out.name}", sty_h2))
        t_rows = [["Rank", "Input", "Spearman r"]]
        for i, (nm, rv) in enumerate(
            sorted(torn.items(), key=lambda x: abs(x[1]), reverse=True), 1
        ):
            t_rows.append([str(i), nm, f"{float(rv):+.4f}"])
        tw = [BODY_W * f for f in [0.08, 0.55, 0.20]]
        tt = Table(t_rows, colWidths=tw, repeatRows=1)
        tt.setStyle(_tbl_style())
        story.append(tt)
        story.append(Spacer(1, 0.4*cm))

    # ── SECTION 5: STRESS TEST ────────────────────────────────────────────────
    if stress_results:
        story.append(PageBreak())
        story.append(_Banner("5.  Stress Test"))
        story.append(Spacer(1, 6))
        story.append(Paragraph(
            f"Input fixed: <b>{stress_results['input_name']}</b>", sty_body))
        story.append(Spacer(1, 4))
        sv = stress_results["stress_values"]
        for out_name, out_data in stress_results["results"].items():
            story.append(Paragraph(f"Output: {out_name}", sty_h2))
            st_rows = [["Statistic"] + [_fmt(v) for v in sv]]
            for stat, vals in out_data.items():
                st_rows.append([stat] + [_fmt(v) for v in vals])
            n_sv = len(sv)
            sw = [BODY_W * 0.18] + [BODY_W * 0.82 / n_sv] * n_sv
            stbl = Table(st_rows, colWidths=sw, repeatRows=1)
            stbl.setStyle(_tbl_style())
            story.append(stbl)
            story.append(Spacer(1, 0.4*cm))

    # ── SECTION 6: SCENARIOS ──────────────────────────────────────────────────
    if scenario_results:
        story.append(PageBreak())
        story.append(_Banner("6.  Scenario Comparison"))
        story.append(Spacer(1, 6))
        comp = scenario_results.get("comparison", {})
        for out_name, sc_data in comp.items():
            sc_labels = list(sc_data.keys())
            story.append(Paragraph(f"Output: {out_name}", sty_h2))
            sc_rows = [["Statistic"] + sc_labels]
            for stat in ["P5", "P50", "P95", "Mean", "StdDev"]:
                sc_rows.append([stat] + [
                    _fmt(sc_data[lbl].get(stat)) for lbl in sc_labels
                ])
            n_sc = len(sc_labels)
            scw = [BODY_W * 0.18] + [BODY_W * 0.82 / n_sc] * n_sc
            sctbl = Table(sc_rows, colWidths=scw, repeatRows=1)
            sctbl.setStyle(_tbl_style())
            story.append(sctbl)
            story.append(Spacer(1, 0.4*cm))

    # ── SECTION 7: CONVERGENCE ────────────────────────────────────────────────
    if convergence_results:
        story.append(PageBreak())
        story.append(_Banner("7.  Convergence Analysis"))
        story.append(Spacer(1, 6))
        story.append(Paragraph(
            "Shows how P5, P50, and P95 stabilise as simulation size increases.",
            sty_body))
        story.append(Spacer(1, 4))
        n_vals = convergence_results["n_values"]
        out_names = [k for k in convergence_results if k != "n_values"]
        for out_name in out_names:
            cd = convergence_results[out_name]
            story.append(Paragraph(f"Output: {out_name}", sty_h2))
            max_cols = 12
            n_vals_show = n_vals[:max_cols]
            cv_rows = [["Stat"] + [f"n={v:,}" for v in n_vals_show]]
            for stat in ["P5", "P50", "P95"]:
                cv_rows.append([stat] + [_fmt(v) for v in cd[stat][:max_cols]])
            n_c = len(n_vals_show)
            cvw = [BODY_W * 0.10] + [BODY_W * 0.90 / n_c] * n_c
            cvtbl = Table(cv_rows, colWidths=cvw, repeatRows=1)
            cvtbl.setStyle(_tbl_style())
            story.append(cvtbl)
            story.append(Spacer(1, 0.4*cm))


    # ── APPENDIX: METHODOLOGY NOTE ───────────────────────────────────────────
    story.append(PageBreak())
    story.append(_Banner("Appendix — Modelling Methodology"))
    story.append(Spacer(1, 8))

    sty_app_h2   = ParagraphStyle("apph2",   parent=sty_h2,   spaceBefore=14, spaceAfter=4)
    sty_app_body = ParagraphStyle("appbody", parent=sty_body, spaceBefore=0,  spaceAfter=6)

    story.append(Paragraph("Distribution Fitting", sty_app_h2))
    story.append(Paragraph(
        "All probability distributions in this report were fitted to data using "
        "<b>Maximum Likelihood Estimation (MLE)</b>. MLE selects the parameter "
        "values that maximise the likelihood of observing the sample data under the "
        "assumed distribution family. This is the standard fitting method in "
        "mathematical statistics and produces asymptotically unbiased, efficient "
        "estimates as sample size increases.",
        sty_app_body))

    story.append(Paragraph("Model Selection Criterion", sty_app_h2))
    story.append(Paragraph(
        "Candidate distributions are ranked by the <b>Akaike Information Criterion "
        "(AIC)</b>, defined as AIC = 2k − 2 ln(L), where k is the number of "
        "estimated parameters and ln(L) is the maximised log-likelihood. AIC "
        "balances goodness of fit against model complexity: distributions with more "
        "parameters are penalised unless they provide a commensurate improvement in "
        "fit. The distribution with the lowest AIC is reported as the best fit.",
        sty_app_body))

    story.append(Paragraph("Comparison with Other Tools", sty_app_h2))
    story.append(Paragraph(
        "Results from ProRisk may differ from those produced by other risk analysis "
        "software. Common sources of difference include: (1) use of Method of Moments "
        "or Least Squares fitting instead of MLE; (2) ranking by Anderson-Darling, "
        "chi-squared, or Kolmogorov-Smirnov statistic instead of AIC; (3) differences "
        "in parametrisation conventions for the same distribution family; and "
        "(4) whether a location parameter is freely estimated or fixed at zero. "
        "These are methodological differences, not errors. Analysts comparing results "
        "across tools should document the fitting method and selection criterion used "
        "in their reports.",
        sty_app_body))

    story.append(Paragraph("Simulation Engine", sty_app_h2))
    story.append(Paragraph(
        "Monte Carlo sampling uses NumPy’s PCG-64 pseudo-random number generator, "
        "which passes the TestU01 BigCrush test suite. Sampling is simple (independent) "
        "Monte Carlo. Rank-based correlation between inputs is implemented using the "
        "Iman-Conover method, which preserves marginal distributions while imposing the "
        "specified Spearman rank correlation structure. Input truncation, where applied, "
        "uses rejection resampling so the truncated distribution shape is preserved "
        "rather than accumulating probability mass at the bounds.",
        sty_app_body))

    story.append(Paragraph("Software and Disclaimer", sty_app_h2))
    story.append(Paragraph(
        f"This report was generated by <b>ProRisk</b> on "
        f"{now.strftime('%d %B %Y at %H:%M')}. "
        "Results are provided for decision-support purposes only. The analyst is "
        "responsible for verifying that chosen distributions are appropriate for the "
        "physical or financial processes being modelled, and that all model assumptions "
        "are disclosed to report recipients.",
        sty_app_body))
    story.append(Spacer(1, 0.5*cm))

    # ── Build PDF ─────────────────────────────────────────────────────────────
    def _on_page(canvas_obj, doc_obj):
        """Page footer — a thin rule, methodology note on the left, page number
        on the right. Laid out so the two never overlap, with a separator line
        above for clarity."""
        canvas_obj.saveState()
        # Thin separator rule above the footer
        canvas_obj.setStrokeColor(colors.HexColor("#E5E7EB"))
        canvas_obj.setLineWidth(0.5)
        canvas_obj.line(1.8*cm, 1.35*cm, PAGE_W - 1.8*cm, 1.35*cm)

        canvas_obj.setFont("Helvetica", 6.5)
        canvas_obj.setFillColor(colors.HexColor("#9CA3AF"))

        # Right side first: page number (short, fixed). Reserve its space.
        page_txt = f"Page {doc_obj.page}"
        canvas_obj.drawRightString(PAGE_W - 1.8*cm, 1.0*cm, page_txt)

        # Left side: methodology note. Keep it short so it never reaches the
        # page number on the right.
        canvas_obj.drawString(
            1.8*cm, 1.0*cm,
            "Fitting: MLE  ·  Selection: AIC  ·  Generated by ProRisk"
        )

        # Centre: the model name, truncated, so a long title cannot collide
        # with either side.
        name = model_name if len(model_name) <= 48 else model_name[:45] + "…"
        canvas_obj.setFillColor(colors.HexColor("#B6BECC"))
        canvas_obj.drawCentredString(PAGE_W / 2.0, 1.0*cm, name)
        canvas_obj.restoreState()

    doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page)
