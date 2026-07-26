"""
atrisk_import.py — convert an @RISK Excel workbook into a ProRisk model.

WHY THIS EXISTS
---------------
@RISK stores the whole model INSIDE the spreadsheet's formulas:

    B2:  =RiskTriang(50000,60000,80000, RiskName("Investment"))   <- an input
    B7:  =RiskOutput("NPV") + NPV(0.1, B3:B6) - B2                 <- an output

ProRisk instead keeps a list of named inputs plus a plain formula string.
So a straight "read the cells" import gives you nothing: the numbers you
see in an @RISK sheet are just the last static sample, not the model.

This module reads the FORMULAS (openpyxl, data_only=False), finds the
Risk* distribution cells and the RiskOutput cells, and rewrites the Excel
formula into ProRisk syntax with cell references swapped for variable names.

It reports what it could not convert rather than silently guessing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

try:
    import openpyxl
except ImportError:  # pragma: no cover
    openpyxl = None


# ── @RISK distribution -> (ProRisk name, expected param count) ────────────────
# Only families ProRisk actually supports are mapped. Anything else is
# reported as unsupported rather than silently mangled.
DIST_MAP: dict[str, tuple[str, int]] = {
    "risknormal":     ("Normal",      2),   # (mean, sd)
    "risktriang":     ("Triangular",  3),   # (min, mode, max)
    "riskpert":       ("PERT",        3),   # (min, mode, max)
    "riskuniform":    ("Uniform",     2),   # (min, max)
    "risklognorm":    ("Lognormal",   2),   # (mean, sd)
    "risklognorm2":   ("Lognormal",   2),
    "riskexpon":      ("Exponential", 1),   # (beta)
    "riskbeta":       ("Beta",        2),   # (alpha, beta)
    "riskgamma":      ("Gamma",       2),   # (alpha, beta)
    "riskweibull":    ("Weibull",     2),   # (alpha, beta)
    "riskpoisson":    ("Poisson",     1),
    "riskbinomial":   ("Binomial",    2),
    "risklogistic":   ("Logistic",    2),
    "riskpareto":     ("Pareto",      2),
    "riskrayleigh":   ("Rayleigh",    1),
    "riskstudent":    ("StudentT",    1),
    "riskchisq":      ("ChiSquared",  1),
}

# @RISK "property functions" — these decorate a distribution but are NOT
# distribution parameters. They must be stripped before parsing params.
# e.g. =RiskTriang(1,2,3, RiskStatic(2), RiskName("Cost"))
PROPERTY_FUNCS = {
    "riskstatic", "riskname", "riskshift", "riskcorrmat", "riskseed",
    "riskcategory", "riskunits", "riskisdate", "riskisdiscrete",
    "risklock", "riskcollect", "riskindepc", "riskindep", "risktruncate",
    "risktrunc", "riskfit", "riskdepc", "risksixsigma", "riskconvergence",
}

CELL_RE = re.compile(r"\$?([A-Z]{1,3})\$?(\d+)")            # A1, $B$2
SHEETCELL_RE = re.compile(r"(?:'([^']+)'|([A-Za-z0-9_]+))!\$?([A-Z]{1,3})\$?(\d+)")


@dataclass
class ImportedInput:
    """One uncertain variable recovered from an @RISK sheet."""
    name: str
    dist: str                      # ProRisk distribution name
    params: list[float]
    cell: str                      # e.g. "Sheet1!B2"
    source_formula: str = ""


@dataclass
class ImportedOutput:
    """One RiskOutput cell, rewritten into ProRisk formula syntax."""
    name: str
    formula: str                   # ProRisk formula, variable names substituted
    cell: str
    source_formula: str = ""
    unresolved: list[str] = field(default_factory=list)


@dataclass
class ImportReport:
    inputs:  list[ImportedInput]  = field(default_factory=list)
    outputs: list[ImportedOutput] = field(default_factory=list)
    warnings: list[str]           = field(default_factory=list)
    unsupported: list[str]        = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.inputs) and bool(self.outputs)


# ── formula tokenising ────────────────────────────────────────────────────────

def _split_args(arg_str: str) -> list[str]:
    """Split "1,2,RiskName(""a,b"")" on top-level commas only."""
    args, depth, buf, in_str = [], 0, [], False
    for ch in arg_str:
        if ch == '"':
            in_str = not in_str
            buf.append(ch)
        elif in_str:
            buf.append(ch)
        elif ch == "(":
            depth += 1; buf.append(ch)
        elif ch == ")":
            depth -= 1; buf.append(ch)
        elif ch == "," and depth == 0:
            args.append("".join(buf).strip()); buf = []
        else:
            buf.append(ch)
    if buf:
        args.append("".join(buf).strip())
    return [a for a in args if a != ""]


def _match_call(formula: str, start: int) -> tuple[str, int]:
    """Given index of '(', return (inner_text, index_after_matching_paren)."""
    depth, i, in_str = 0, start, False
    while i < len(formula):
        ch = formula[i]
        if ch == '"':
            in_str = not in_str
        elif not in_str:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    return formula[start + 1:i], i + 1
        i += 1
    raise ValueError("unbalanced parentheses")


def _find_func(formula: str, names: set[str]) -> Optional[tuple[str, str, int, int]]:
    """Find the first call to any function in `names`.
    Returns (func_name_lower, inner_args, start_idx, end_idx)."""
    for m in re.finditer(r"([A-Za-z_][A-Za-z0-9_]*)\s*\(", formula):
        fname = m.group(1).lower()
        if fname in names:
            try:
                inner, end = _match_call(formula, m.end() - 1)
            except ValueError:
                return None
            return fname, inner, m.start(), end
    return None


def _strip_properties(args: list[str]) -> list[str]:
    """Drop @RISK property-function arguments, keeping true parameters."""
    kept = []
    for a in args:
        m = re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*\(", a)
        if m and m.group(1).lower() in PROPERTY_FUNCS:
            continue
        kept.append(a)
    return kept


def _extract_riskname(args: list[str]) -> Optional[str]:
    """Pull the label out of RiskName("...") if present."""
    for a in args:
        m = re.match(r'\s*RiskName\s*\(\s*"([^"]*)"\s*\)\s*$', a, re.I)
        if m:
            return m.group(1)
    return None


def _to_number(tok: str) -> Optional[float]:
    try:
        return float(tok.strip())
    except (TypeError, ValueError):
        return None


# ── name handling ─────────────────────────────────────────────────────────────

def sanitize(raw: str) -> str:
    """Same rule as ProRisk: strip symbols, spaces become underscores."""
    s = re.sub(r"\s+", "_", str(raw).strip())
    s = re.sub(r"[^A-Za-z0-9_]", "", s)
    s = re.sub(r"_+", "_", s).strip("_")
    if not s:
        return "input"
    if s[0].isdigit():
        s = "col_" + s
    return s[:40]


def _label_near(ws, row: int, col: int) -> Optional[str]:
    """@RISK names an unnamed input from nearby labels. Mimic that:
    look one cell left, then one cell up, for a text label."""
    for r, c in ((row, col - 1), (row - 1, col)):
        if r < 1 or c < 1:
            continue
        v = ws.cell(row=r, column=c).value
        if isinstance(v, str) and v.strip() and not v.strip().startswith("="):
            return v.strip()
    return None


# ── the converter ─────────────────────────────────────────────────────────────

class AtRiskImporter:
    """Reads an @RISK workbook and produces ProRisk inputs + formulas."""

    def __init__(self, path: str):
        if openpyxl is None:
            raise RuntimeError("openpyxl is required to import @RISK workbooks.")
        # data_only=False is ESSENTIAL: we need formulas, not cached values.
        self.wb = openpyxl.load_workbook(path, data_only=False)
        self.report = ImportReport()
        self._cell_to_var: dict[str, str] = {}   # "Sheet1!B2" -> "Investment"
        self._used_names: set[str] = set()

    # -- pass 1: find every distribution cell (the inputs) --------------------
    def _scan_inputs(self) -> None:
        for ws in self.wb.worksheets:
            for row in ws.iter_rows():
                for cell in row:
                    f = cell.value
                    if not isinstance(f, str) or not f.startswith("="):
                        continue
                    hit = _find_func(f, set(DIST_MAP))
                    if not hit:
                        # flag Risk* functions we do NOT support
                        for m in re.finditer(r"\b(Risk[A-Za-z0-9_]+)\s*\(", f):
                            fn = m.group(1).lower()
                            if (fn not in DIST_MAP and fn not in PROPERTY_FUNCS
                                    and fn != "riskoutput"):
                                self.report.unsupported.append(
                                    f"{ws.title}!{cell.coordinate}: {m.group(1)}()"
                                )
                        continue

                    fname, inner, _, _ = hit
                    raw_args = _split_args(inner)
                    label = _extract_riskname(raw_args)
                    params_txt = _strip_properties(raw_args)

                    pr_dist, want = DIST_MAP[fname]
                    nums, bad = [], False
                    for t in params_txt[:want]:
                        v = _to_number(t)
                        if v is None:
                            bad = True
                            break
                        nums.append(v)

                    key = f"{ws.title}!{cell.coordinate}"
                    if bad or len(nums) < want:
                        # A parameter is itself a formula/cell ref. We cannot
                        # resolve that safely, so report rather than guess.
                        self.report.warnings.append(
                            f"{key}: {pr_dist} has non-numeric parameters "
                            f"({', '.join(params_txt[:want])}). Set this input by hand."
                        )
                        continue

                    if not label:
                        label = _label_near(ws, cell.row, cell.column) or f"{pr_dist}_{cell.coordinate}"

                    # DANGER CASE: the distribution is wrapped in arithmetic,
                    # e.g. "=RiskTriang(1,2,3)*100". If we only take the
                    # distribution we silently drop the "*100" and produce a
                    # WRONG model. Detect it and say so loudly.
                    _, _, ds, de = hit
                    remainder = (f[1:ds] + f[de:]).strip()  # formula minus the dist call
                    if remainder:
                        self.report.warnings.append(
                            f"{ws.title}!{cell.coordinate}: the distribution is combined with "
                            f"other maths (\"{f}\"). ProRisk imported only the distribution; "
                            f"fold the rest (\"{remainder}\") into your output formula."
                        )

                    name = sanitize(label)
                    base, n = name, 2
                    while name in self._used_names:
                        name = f"{base}_{n}"; n += 1
                    self._used_names.add(name)

                    self._cell_to_var[key] = name
                    self.report.inputs.append(ImportedInput(
                        name=name, dist=pr_dist, params=nums,
                        cell=key, source_formula=f,
                    ))

    # -- pass 2: find RiskOutput cells and rewrite their formulas -------------
    def _rewrite(self, ws, formula: str, out: ImportedOutput) -> str:
        """Turn an Excel formula into a ProRisk formula.
        Cell refs that point at inputs become variable names.
        Refs to plain constants are inlined. Anything else is reported."""
        expr = formula

        # Strip the RiskOutput(...) marker and any leading '+' it leaves behind.
        hit = _find_func(expr, {"riskoutput"})
        if hit:
            _, _, s, e = hit
            expr = expr[:s] + expr[e:]
        expr = expr.lstrip("=").strip()
        expr = re.sub(r"^\s*\+\s*", "", expr)

        def repl(m: re.Match) -> str:
            # qualified ref (Sheet2!B3) or bare ref (B3 -> current sheet)
            if m.re is SHEETCELL_RE:
                sheet = m.group(1) or m.group(2)
                coord = f"{m.group(3)}{m.group(4)}"
            else:
                sheet = ws.title
                coord = f"{m.group(1)}{m.group(2)}"
            key = f"{sheet}!{coord}"

            if key in self._cell_to_var:          # it's an input -> variable
                return self._cell_to_var[key]

            try:
                target = self.wb[sheet][coord].value
            except Exception:
                out.unresolved.append(key)
                return key.replace("!", "_")

            if isinstance(target, (int, float)):  # a constant -> inline it
                return repr(target)

            # points at another formula we haven't modelled
            out.unresolved.append(key)
            return key.replace("!", "_")

        expr = SHEETCELL_RE.sub(repl, expr)
        expr = CELL_RE.sub(repl, expr)
        expr = expr.replace("^", "**")            # Excel power -> Python
        return expr.strip()

    def _scan_outputs(self) -> None:
        for ws in self.wb.worksheets:
            for row in ws.iter_rows():
                for cell in row:
                    f = cell.value
                    if not isinstance(f, str) or "riskoutput" not in f.lower():
                        continue

                    hit = _find_func(f, {"riskoutput"})
                    label = None
                    if hit:
                        args = _split_args(hit[1])
                        if args:
                            m = re.match(r'\s*"([^"]*)"\s*$', args[0])
                            if m:
                                label = m.group(1)
                    if not label:
                        label = _label_near(ws, cell.row, cell.column) or f"Output_{cell.coordinate}"

                    key = f"{ws.title}!{cell.coordinate}"
                    out = ImportedOutput(name=sanitize(label), formula="",
                                         cell=key, source_formula=f)
                    out.formula = self._rewrite(ws, f, out)
                    if out.unresolved:
                        self.report.warnings.append(
                            f"{key}: could not resolve {', '.join(sorted(set(out.unresolved)))}. "
                            "Check this formula before running."
                        )
                    self.report.outputs.append(out)

    def run(self) -> ImportReport:
        self._scan_inputs()
        self._scan_outputs()
        if not self.report.inputs:
            self.report.warnings.append(
                "No @RISK distribution functions were found. "
                "Is this really an @RISK workbook?"
            )
        if not self.report.outputs:
            self.report.warnings.append(
                "No RiskOutput() cell was found, so there is no result formula to import. "
                "You can still keep the inputs and write the formula yourself."
            )
        return self.report


def import_atrisk(path: str) -> ImportReport:
    """Convenience entry point."""
    return AtRiskImporter(path).run()
