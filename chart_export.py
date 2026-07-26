"""
chart_export.py — export ProRisk charts as publication-quality images.

WHY THIS EXISTS
---------------
Researchers (Dr. Azanu's group among them) put ProRisk's distribution charts
straight into their papers and reports. Until now the only way to get one was
to screenshot the PDF report, which gives a blurry, cropped image.

The on-screen Tkinter canvas is NOT the right thing to export: it is drawn on
a dark card background with white text, which looks wrong in a white-page
report, and Tkinter has no direct raster export anyway.

So we re-render the chart with matplotlib at publication DPI, reusing the same
visual language as the PDF report so an exported image and the report figure
look identical.

Every exported image is watermarked with the licensed user's name,
organisation and the export date. That gives the image provenance for a paper
and discourages one licence's charts being passed around.
"""

from __future__ import annotations

import io
import os
import platform
import subprocess
from datetime import datetime
from typing import Optional

import numpy as np


# ── watermark ────────────────────────────────────────────────────────────────

def _watermark_text(profile: Optional[dict] = None) -> str:
    """Build the provenance line: "Name · Organisation · 12 July 2026"."""
    profile = profile or {}
    name = (profile.get("full_name") or "").strip()
    org = (profile.get("organisation") or "").strip()
    date = datetime.now().strftime("%d %B %Y")

    bits = [b for b in (name, org) if b]
    bits.append(date)
    return "  ·  ".join(bits)


def _stamp(fig, profile: Optional[dict] = None) -> None:
    """Draw the provenance watermark on a matplotlib figure.

    Two marks:
      - a discreet footer line (readable, for citation/provenance)
      - a faint diagonal name across the plot (hard to crop out)
    """
    text = _watermark_text(profile)

    # Footer line, bottom-right. Small and unobtrusive, but legible.
    fig.text(
        0.995, 0.005,
        f"Generated with ProRisk  ·  {text}",
        ha="right", va="bottom",
        fontsize=5.6, color="#9AA5B4", alpha=0.95,
    )

    # Faint diagonal identity mark. Deliberately low alpha so it does not
    # spoil the figure for publication, but survives cropping the footer.
    profile = profile or {}
    who = (profile.get("full_name") or profile.get("organisation") or "").strip()
    if who:
        fig.text(
            0.5, 0.5, who,
            ha="center", va="center", rotation=28,
            fontsize=26, color="#9AA5B4", alpha=0.07,
            zorder=0,
        )


# ── figure builders ──────────────────────────────────────────────────────────

def _fmt(v: float, unit: str = "") -> str:
    if v != 0 and (abs(v) < 1e-2 or abs(v) > 1e5):
        s = f"{v:.3e}"
    elif abs(v) >= 10:
        s = f"{v:.1f}"
    else:
        s = f"{v:.3g}"
    return f"{s} {unit}".strip() if unit else s


def build_distribution_figure(
    samples: np.ndarray,
    name: str,
    unit: str = "",
    fit=None,
    profile: Optional[dict] = None,
    width_in: float = 7.0,
    height_in: float = 4.0,
    dpi: int = 300,
):
    """Histogram + KDE + optional fitted PDF + percentile markers.

    Mirrors the PDF report figure so exports and reports match.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(width_in, height_in), dpi=dpi)
    fig.patch.set_facecolor("#FFFFFF")     # white: it is going into a paper
    ax.set_facecolor("#F7FAFF")

    s = np.asarray(samples)
    s = s[np.isfinite(s)]
    if len(s) == 0:
        ax.text(0.5, 0.5, "No finite values", ha="center", va="center",
                transform=ax.transAxes, fontsize=10, color="#6B7280")
        _stamp(fig, profile)
        return fig

    n_bins = min(60, max(20, int(len(s) ** 0.5)))
    ax.hist(s, bins=n_bins, density=True, color="#2451A3", alpha=0.55,
            edgecolor="white", linewidth=0.4, label="Histogram")

    try:
        from scipy.stats import gaussian_kde
        kde = gaussian_kde(s)
        xs = np.linspace(np.percentile(s, 0.5), np.percentile(s, 99.5), 400)
        ax.plot(xs, kde(xs), color="#02C39A", linewidth=2.0, label="KDE")
    except Exception:
        pass

    if fit is not None:
        try:
            xs2 = np.linspace(np.percentile(s, 0.5), np.percentile(s, 99.5), 400)
            pdf_vals = np.clip(fit.dist.pdf(xs2, *fit.params), 0, None)
            if np.any(np.isfinite(pdf_vals) & (pdf_vals > 0)):
                ax.plot(xs2, pdf_vals, color="#E05252", linewidth=1.8,
                        linestyle="--", label=f"Fit: {fit.dist_name}")
        except Exception:
            pass

    p5, p50 = float(np.percentile(s, 5)), float(np.percentile(s, 50))
    p80, p95 = float(np.percentile(s, 80)), float(np.percentile(s, 95))
    mean_v = float(np.mean(s))

    for val, lbl, col, ls, yf in [
        (p5,  "P5",    "#F59E0B", ":",  0.88),
        (p50, "P50",   "#02C39A", "-",  0.78),
        (p80, "P80 *", "#7C3AED", "--", 0.68),
        (p95, "P95",   "#F59E0B", ":",  0.58),
    ]:
        ax.axvline(val, color=col, linewidth=1.4, linestyle=ls, alpha=0.9)
        ax.text(val, ax.get_ylim()[1] * yf, f" {lbl}\n {_fmt(val, unit)}",
                fontsize=7, color=col, va="top", ha="left", clip_on=True,
                fontweight="bold" if lbl.endswith("*") else "normal")

    ax.axvline(mean_v, color="#6D28D9", linewidth=1.2, linestyle="-.",
               alpha=0.75, label="Mean")

    ax.set_xlabel(f"{name}{(' (' + unit + ')') if unit else ''}",
                  fontsize=10, color="#374151")
    ax.set_ylabel("Density", fontsize=10, color="#374151")
    ax.tick_params(labelsize=8.5, colors="#374151")
    for sp in ax.spines.values():
        sp.set_edgecolor("#CBD5E1")
    ax.legend(fontsize=8, framealpha=0.75, loc="upper right")
    ax.grid(True, alpha=0.25, color="#CBD5E1")

    fig.tight_layout(pad=0.8)
    _stamp(fig, profile)
    return fig


def build_scurve_figure(
    samples: np.ndarray,
    name: str,
    unit: str = "",
    profile: Optional[dict] = None,
    width_in: float = 7.0,
    height_in: float = 4.0,
    dpi: int = 300,
):
    """Cumulative distribution (S-curve): P(X <= x), with P50/P80/P95 markers.

    This is the chart practitioners actually put in front of a client to
    answer "what is the chance we come in under budget?".
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(width_in, height_in), dpi=dpi)
    fig.patch.set_facecolor("#FFFFFF")
    ax.set_facecolor("#F7FAFF")

    s = np.asarray(samples)
    s = s[np.isfinite(s)]
    if len(s) == 0:
        ax.text(0.5, 0.5, "No finite values", ha="center", va="center",
                transform=ax.transAxes, fontsize=10, color="#6B7280")
        _stamp(fig, profile)
        return fig

    xs = np.sort(s)
    ys = np.linspace(0.0, 1.0, len(xs))
    ax.plot(xs, ys, color="#02C39A", linewidth=2.2, label="Cumulative probability")
    ax.fill_between(xs, 0, ys, color="#02C39A", alpha=0.08)

    for pct, col, ls in [(50, "#02C39A", "-"), (80, "#7C3AED", "--"), (95, "#F59E0B", ":")]:
        v = float(np.percentile(s, pct))
        ax.axvline(v, color=col, linewidth=1.3, linestyle=ls, alpha=0.9)
        ax.axhline(pct / 100.0, color=col, linewidth=1.0, linestyle=ls, alpha=0.5)
        ax.plot([v], [pct / 100.0], marker="o", markersize=5, color=col)
        ax.annotate(f"P{pct} = {_fmt(v, unit)}",
                    xy=(v, pct / 100.0), xytext=(6, -12),
                    textcoords="offset points", fontsize=8,
                    color=col, fontweight="bold")

    ax.set_ylim(0, 1.02)
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0])
    ax.set_yticklabels(["0%", "25%", "50%", "75%", "100%"])
    ax.set_xlabel(f"{name}{(' (' + unit + ')') if unit else ''}",
                  fontsize=10, color="#374151")
    ax.set_ylabel("Probability of being at or below", fontsize=10, color="#374151")
    ax.tick_params(labelsize=8.5, colors="#374151")
    for sp in ax.spines.values():
        sp.set_edgecolor("#CBD5E1")
    ax.grid(True, alpha=0.25, color="#CBD5E1")
    ax.legend(fontsize=8, framealpha=0.75, loc="lower right")

    fig.tight_layout(pad=0.8)
    _stamp(fig, profile)
    return fig


def build_tornado_figure(
    data: dict,
    title: str = "Sensitivity",
    profile: Optional[dict] = None,
    width_in: float = 7.0,
    height_in: float = 4.2,
    dpi: int = 300,
):
    """Horizontal tornado of rank correlations, largest magnitude at the top.

    `data` is {variable_name: correlation}. Positive bars point right, negative
    point left.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(width_in, height_in), dpi=dpi)
    fig.patch.set_facecolor("#FFFFFF")
    ax.set_facecolor("#FFFFFF")

    items = list(data.items()) if data else []
    if not items:
        ax.text(0.5, 0.5, "No sensitivity data", ha="center", va="center",
                transform=ax.transAxes, fontsize=10, color="#6B7280")
        _stamp(fig, profile)
        return fig

    items.sort(key=lambda kv: abs(kv[1]))     # biggest driver ends up on top
    names = [k for k, _ in items][:12]
    vals  = [v for _, v in items][:12]

    y = np.arange(len(names))
    colors = ["#12A150" if v >= 0 else "#E05252" for v in vals]
    ax.barh(y, vals, color=colors, edgecolor="white", linewidth=0.5, height=0.72)

    ax.axvline(0, color="#94A3B8", linewidth=1.0)
    ax.set_yticks(y)
    ax.set_yticklabels(names, fontsize=9, color="#374151")
    ax.set_xlabel("Rank correlation with output", fontsize=10, color="#374151")
    ax.tick_params(labelsize=8.5, colors="#374151")

    for yi, v in zip(y, vals):
        ax.text(v + (0.02 if v >= 0 else -0.02), yi, f"{v:+.3f}",
                va="center", ha="left" if v >= 0 else "right",
                fontsize=8, color="#374151")

    lim = max(abs(min(vals)), abs(max(vals)), 0.1) * 1.25
    ax.set_xlim(-lim, lim)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_edgecolor("#CBD5E1")
    ax.grid(True, axis="x", alpha=0.25, color="#CBD5E1")

    fig.tight_layout(pad=0.8)
    _stamp(fig, profile)
    return fig


def build_scenario_figure(
    data,
    title: str = "Scenarios",
    unit: str = "",
    profile: Optional[dict] = None,
    width_in: float = 7.0,
    height_in: float = 4.2,
    dpi: int = 300,
):
    """P5-P50-P95 range bars per scenario. `data` is [(label, p5, p50, p95)]."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(width_in, height_in), dpi=dpi)
    fig.patch.set_facecolor("#FFFFFF")
    ax.set_facecolor("#FFFFFF")

    rows = list(data) if data else []
    if not rows:
        ax.text(0.5, 0.5, "No scenario data", ha="center", va="center",
                transform=ax.transAxes, fontsize=10, color="#6B7280")
        _stamp(fig, profile)
        return fig

    labels = [r[0] for r in rows]
    y = np.arange(len(rows))
    for yi, row in zip(y, rows):
        _, p5, p50, p95 = row
        ax.plot([p5, p95], [yi, yi], color="#0077CC", linewidth=6,
                solid_capstyle="round", alpha=0.35)
        ax.plot([p5, p95], [yi, yi], color="#0077CC", linewidth=1.4, alpha=0.9)
        ax.plot([p50], [yi], marker="o", markersize=8, color="#02C39A",
                markeredgecolor="white", markeredgewidth=1.2, zorder=3)
        ax.text(p5, yi + 0.16, f"P5 {p5:.3g}", fontsize=7, color="#6B7280",
                ha="left", va="bottom")
        ax.text(p95, yi + 0.16, f"P95 {p95:.3g}", fontsize=7, color="#6B7280",
                ha="right", va="bottom")
        ax.text(p50, yi - 0.22, f"{p50:.3g}", fontsize=8, color="#0a7a4a",
                ha="center", va="top", fontweight="bold")

    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=9, color="#374151")
    ax.set_xlabel(f"Outcome{(' (' + unit + ')') if unit else ''}",
                  fontsize=10, color="#374151")
    ax.tick_params(labelsize=8.5, colors="#374151")
    ax.margins(y=0.15)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_edgecolor("#CBD5E1")
    ax.grid(True, axis="x", alpha=0.25, color="#CBD5E1")

    fig.tight_layout(pad=0.8)
    _stamp(fig, profile)
    return fig


def build_series_figure(
    series,
    title: str = "",
    xlabel: str = "",
    ylabel: str = "",
    x_labels=None,
    profile: Optional[dict] = None,
    width_in: float = 7.5,
    height_in: float = 4.0,
    dpi: int = 300,
):
    """Line chart for time-series / forecast views.
    `series` is [(values, color, label, style)]."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import is_color_like

    fig, ax = plt.subplots(figsize=(width_in, height_in), dpi=dpi)
    fig.patch.set_facecolor("#FFFFFF")
    ax.set_facecolor("#FFFFFF")

    series = list(series) if series else []
    if not series:
        ax.text(0.5, 0.5, "No series", ha="center", va="center",
                transform=ax.transAxes, fontsize=10, color="#6B7280")
        _stamp(fig, profile)
        return fig

    palette = ["#0077CC", "#02C39A", "#E0930B", "#7C3AED", "#E05252"]
    has_labels = False
    for i, item in enumerate(series):
        vals = item[0]
        color = item[1] if len(item) > 1 else None
        label = item[2] if len(item) > 2 else None
        style = item[3] if len(item) > 3 else "solid"
        if not (color and is_color_like(color)):
            color = palette[i % len(palette)]
        ls = "--" if str(style).lower() in ("dashed", "dash", "--") else "-"
        xs = np.arange(len(vals))
        if label:
            has_labels = True
        ax.plot(xs, vals, color=color, linewidth=1.8, linestyle=ls, label=label)

    if x_labels:
        step = max(1, len(x_labels) // 10)
        idx = list(range(0, len(x_labels), step))
        ax.set_xticks(idx)
        ax.set_xticklabels([str(x_labels[i]) for i in idx],
                           fontsize=8, rotation=30, ha="right")

    ax.set_xlabel(xlabel, fontsize=10, color="#374151")
    ax.set_ylabel(ylabel, fontsize=10, color="#374151")
    ax.tick_params(labelsize=8.5, colors="#374151")
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_edgecolor("#CBD5E1")
    ax.grid(True, alpha=0.25, color="#CBD5E1")
    if has_labels:
        ax.legend(fontsize=8, framealpha=0.75)

    fig.tight_layout(pad=0.8)
    _stamp(fig, profile)
    return fig


# ── output: file + clipboard ─────────────────────────────────────────────────

def figure_to_png_bytes(fig, dpi: int = 300) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight",
                facecolor=fig.get_facecolor())
    buf.seek(0)
    data = buf.getvalue()
    try:
        import matplotlib.pyplot as plt
        plt.close(fig)
    except Exception:
        pass
    return data


def save_figure(fig, path: str, dpi: int = 300) -> str:
    """Save to .png / .pdf / .svg. Vector formats are ideal for journals."""
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "png"
    fig.savefig(path, format=ext, dpi=dpi, bbox_inches="tight",
                facecolor=fig.get_facecolor())
    try:
        import matplotlib.pyplot as plt
        plt.close(fig)
    except Exception:
        pass
    return path


def copy_png_to_clipboard(png_bytes: bytes) -> bool:
    """Put a PNG on the system clipboard so the user can paste into Word.

    Windows is the primary target (ProRisk is a Windows app): we convert to
    DIB, which is what Office expects. Falls back gracefully elsewhere.
    """
    system = platform.system()

    if system == "Windows":
        try:
            from PIL import Image
            import win32clipboard  # type: ignore

            img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
            out = io.BytesIO()
            img.save(out, "BMP")
            dib = out.getvalue()[14:]      # strip the 14-byte BMP file header

            win32clipboard.OpenClipboard()
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32clipboard.CF_DIB, dib)
            win32clipboard.CloseClipboard()
            return True
        except Exception:
            return False

    if system == "Darwin":
        try:
            with _temp_png(png_bytes) as p:
                script = f'set the clipboard to (read (POSIX file "{p}") as «class PNGf»)'
                subprocess.run(["osascript", "-e", script], check=True,
                               capture_output=True)
            return True
        except Exception:
            return False

    # Linux
    try:
        proc = subprocess.Popen(
            ["xclip", "-selection", "clipboard", "-t", "image/png"],
            stdin=subprocess.PIPE,
        )
        proc.communicate(png_bytes)
        return proc.returncode == 0
    except Exception:
        return False


class _temp_png:
    """Context manager writing PNG bytes to a temp file (macOS clipboard path)."""

    def __init__(self, data: bytes):
        self.data = data
        self.path = ""

    def __enter__(self) -> str:
        import tempfile
        fd, self.path = tempfile.mkstemp(suffix=".png")
        with os.fdopen(fd, "wb") as f:
            f.write(self.data)
        return self.path

    def __exit__(self, *exc):
        try:
            os.unlink(self.path)
        except OSError:
            pass


# ── the one call the GUI makes ───────────────────────────────────────────────

def export_figure(fig, name: str, path: Optional[str] = None,
                  dpi: int = 300) -> tuple[bool, str]:
    """Save a prepared figure to `path`, or copy it to the clipboard when path
    is None. Falls back to a temp file if the clipboard is unavailable. This is
    the shared output path for every chart type."""
    try:
        if path:
            save_figure(fig, path, dpi=dpi)
            return True, f"Chart saved to {os.path.basename(path)}"

        png = figure_to_png_bytes(fig, dpi=dpi)
        if copy_png_to_clipboard(png):
            return True, "Chart copied. Paste it into your document."

        try:
            import tempfile
            safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in name) or "chart"
            fallback = os.path.join(tempfile.gettempdir(), f"ProRisk_{safe}.png")
            with open(fallback, "wb") as f:
                f.write(png)
            return True, ("Clipboard is unavailable on this machine, so the chart "
                          f"was saved instead:\n\n{fallback}")
        except Exception:
            return False, "Could not copy or save the chart. Use Save image instead."
    except Exception as exc:
        return False, f"Could not export the chart: {exc}"


def export_chart(
    samples: np.ndarray,
    name: str,
    mode: str = "dist",          # "dist" | "scurve"
    unit: str = "",
    fit=None,
    profile: Optional[dict] = None,
    path: Optional[str] = None,  # None => clipboard only
    dpi: int = 300,
) -> tuple[bool, str]:
    """Render, watermark, then save and/or copy. Returns (ok, message)."""
    try:
        builder = build_scurve_figure if mode == "scurve" else build_distribution_figure
        kwargs = dict(samples=samples, name=name, unit=unit,
                      profile=profile, dpi=dpi)
        if builder is build_distribution_figure:
            kwargs["fit"] = fit
        fig = builder(**kwargs)
    except Exception as exc:
        return False, f"Could not export the chart: {exc}"
    return export_figure(fig, name, path=path, dpi=dpi)


def export_tornado(data, name="Sensitivity", profile=None, path=None, dpi=300):
    try:
        fig = build_tornado_figure(data, title=name, profile=profile, dpi=dpi)
    except Exception as exc:
        return False, f"Could not export the chart: {exc}"
    return export_figure(fig, name, path=path, dpi=dpi)


def export_scenarios(data, name="Scenarios", unit="", profile=None, path=None, dpi=300):
    try:
        fig = build_scenario_figure(data, title=name, unit=unit,
                                    profile=profile, dpi=dpi)
    except Exception as exc:
        return False, f"Could not export the chart: {exc}"
    return export_figure(fig, name, path=path, dpi=dpi)


def export_series(series, name="Chart", xlabel="", ylabel="", x_labels=None,
                  profile=None, path=None, dpi=300):
    try:
        fig = build_series_figure(series, title=name, xlabel=xlabel, ylabel=ylabel,
                                  x_labels=x_labels, profile=profile, dpi=dpi)
    except Exception as exc:
        return False, f"Could not export the chart: {exc}"
    return export_figure(fig, name, path=path, dpi=dpi)
