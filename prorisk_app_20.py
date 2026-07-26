"""
ProRisk - Monte Carlo Simulation Tool
@Risk-style: define inputs, write formula, simulate, analyse.
"""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import threading, queue, os, sys, traceback
from scipy import stats
from pathlib import Path
import pandas as pd
import numpy as np

if getattr(sys,"frozen",False): BASE_DIR = Path(sys.executable).parent
else: BASE_DIR = Path(__file__).parent
sys.path.insert(0, str(BASE_DIR))

# ── Licence ───────────────────────────────────────────────────────────────────
# Update PRORISK_API_URL to your live Railway/Render URL before building.
# The env var override lets you test against a local backend without recompiling.
PRORISK_API_URL = os.environ.get("PRORISK_API_URL", "https://prorisk-backend-production.up.railway.app")

try:
    from license_client import LicenseManager
    _LICENCE_AVAILABLE = True
except ImportError:
    _LICENCE_AVAILABLE = False   # dev mode — skips check if client not present

# When running as a packaged app (PyInstaller sets sys.frozen), the licence
# client MUST be present. If it isn't, that's a build error, not dev mode —
# fail loudly rather than silently shipping an unprotected app.
import sys as _sys
if getattr(_sys, "frozen", False) and not _LICENCE_AVAILABLE:
    try:
        import tkinter as _tk
        from tkinter import messagebox as _mb
        _r = _tk.Tk(); _r.withdraw()
        _mb.showerror("ProRisk", "Licence component missing from this build. "
                                 "Please reinstall ProRisk or contact support.")
        _r.destroy()
    except Exception:
        pass
    _sys.exit(1)

from ProRisk_engine import (
    simulate, fit_distribution, validate_formula,
    export_excel, empirical_stats,
    save_model, load_model,
    stress_test, convergence_analysis, generate_report,
    InputDef, OutputDef, SimResult,
    DISTRIBUTIONS, DIST_NAMES, compute_tornado,
    Scenario, run_scenarios, apply_scenario,
)

BG="#F4F6F9"; PANEL="#FFFFFF"; CARD="#F8FAFB"; BORDER="#DDE3EC"
SIDEBAR="#FFFFFF"; SIDEBAR_ACTIVE="#0077CC"; SIDEBAR_ICON="#6B7C93"; SIDEBAR_HOVER="#EEF3F9"
TEAL="#0077CC"; TEAL2="#005FA3"; WHITE="#1A2433"; MUTED="#6B7C93"
AMBER="#C47A00"; RED="#C0392B"; GREEN="#1A7A4A"; PURPLE="#6C3FC4"
INPUT_BG="#FFFFFF"; SEL="#D6E8F7"

def _fnt(fam,sz,wt="normal"):
    return (fam,sz,wt)

FONT="Helvetica"   # base font family used across dialogs
FB=("Helvetica",10)
SCENARIO_COLORS = ["#02C39A","#F59E0B","#A78BFA","#E85555","#34D399","#60A5FA","#F97316","#EC4899"]; FS=("Helvetica",10,"bold"); FM=("Courier New",10)
FT=("Helvetica",20,"bold"); FSL=("Helvetica",8); FST=("Helvetica",17,"bold")

def _style():
    s=ttk.Style()
    try: s.theme_use("clam")
    except: pass
    for nm,cfg in [
        ("P.TCombobox",{"fieldbackground":INPUT_BG,"background":INPUT_BG,
                        "foreground":WHITE,"arrowcolor":TEAL,
                        "selectbackground":SEL,"selectforeground":WHITE}),
        ("P.Treeview",{"background":"#FFFFFF","foreground":"#1A2433",
                       "fieldbackground":"#FFFFFF","rowheight":24}),
        ("P.Treeview.Heading",{"background":TEAL2,"foreground":"#FFFFFF",
                                "relief":"flat"}),
        ("Teal.Horizontal.TProgressbar",{"troughcolor":BORDER,"background":TEAL}),
        ("P.TNotebook",{"background":PANEL,"borderwidth":0}),
        ("P.TNotebook.Tab",{"background":CARD,"foreground":MUTED,
                             "padding":[14,6]}),
    ]:
        s.configure(nm,**cfg)
    s.map("P.Treeview",
          background=[("selected",SEL)],foreground=[("selected",WHITE)])
    s.map("P.TNotebook.Tab",
          background=[("selected",TEAL2)],foreground=[("selected",WHITE)])

def _find_scrollable(widget):
    """
    Depth-first search for the first Canvas or Treeview child with
    scrollable content (yview != (0.0, 1.0)). Returns it or None.
    """
    try:
        children = widget.winfo_children()
    except Exception:
        return None
    for child in children:
        wclass = child.winfo_class()
        if wclass in ("Treeview", "Canvas"):
            try:
                if child.yview() != (0.0, 1.0):
                    return child
            except Exception:
                pass
        found = _find_scrollable(child)
        if found:
            return found
    return None


class Btn(tk.Button):
    def __init__(self,master,text,cmd=None,accent=False,danger=False,sm=False,**kw):
        bg=TEAL if accent else(RED if danger else CARD)
        fg=BG if accent else WHITE
        fnt=("Helvetica",9,"bold") if sm else ("Helvetica",10,"bold")
        # macOS draws tk.Button with the native Aqua renderer, which IGNORES the
        # bg colour — so accent buttons lost their teal fill and their light
        # text became near-invisible on the default grey button. On macOS the
        # visible fill of a flat button comes from highlightbackground, so set
        # that to the intended colour; give plain (non-accent) buttons a visible
        # border there too so they don't blend into the panel.
        extra = {}
        if sys.platform == "darwin":
            extra["highlightbackground"] = bg
            if not accent and not danger:
                # Plain buttons: CARD is near-white and would vanish on the
                # white panel, so use the border colour as the visible edge.
                fg = WHITE
                extra["highlightbackground"] = BORDER
        super().__init__(master,text=text,command=cmd,bg=bg,fg=fg,font=fnt,
                         relief="flat",cursor="hand2",
                         padx=8 if sm else 12,pady=3 if sm else 6,
                         activebackground=TEAL2 if accent else SEL,
                         activeforeground=WHITE,bd=0,
                         # No dotted focus ring after clicking. Tk draws one
                         # around whichever widget holds keyboard focus; taking
                         # buttons out of focus traversal removes it everywhere.
                         takefocus=0, highlightthickness=0,
                         **extra, **kw)
        self._bg=bg; self._acc=accent
        self.bind("<Enter>",lambda _:self._h(True))
        self.bind("<Leave>",lambda _:self._h(False))
    def _h(self,on):
        if str(self["state"])!="disabled":
            new = (TEAL2 if self._acc else SEL) if on else self._bg
            self.config(bg=new)
            # Keep the macOS-visible fill in step with the hover state.
            if sys.platform == "darwin":
                self.config(highlightbackground=new)

def _pert_params(low, ml, high, lam=4):
    """Convert Beta-PERT (min, most-likely, max) to scipy beta params (a,b,loc,scale)."""
    low, ml, high = float(low), float(ml), float(high)
    if high <= low:
        raise ValueError("Max must be greater than Min.")
    if not (low <= ml <= high):
        raise ValueError("Most Likely must be between Min and Max.")
    mean = (low + lam*ml + high) / (lam + 2)
    if abs(ml - mean) < 1e-12 or abs(high - low) < 1e-12:
        a = b = 1.0
    else:
        a = (mean - low) * (2*ml - low - high) / ((ml - mean) * (high - low))
        b = a * (high - mean) / (mean - low)
    # Guard against degenerate/negative shape params
    if not (a > 0 and b > 0):
        a = b = 1.0
    return (a, b, low, high - low)


def _triang_params(low, peak, high):
    """Convert Triangular (min, peak, max) to scipy triang params (c, loc, scale)."""
    low, peak, high = float(low), float(peak), float(high)
    if high <= low:
        raise ValueError("Max must be greater than Min.")
    if not (low <= peak <= high):
        raise ValueError("Peak must be between Min and Max.")
    scale = high - low
    c = (peak - low) / scale if scale > 0 else 0.5
    return (c, low, scale)


def _entry(parent,width=12,default="",mono=False,fg=WHITE,**kw):
    var=tk.StringVar(value=str(default))
    # INPUT_BG and PANEL are both white in the light theme, and a flat entry has
    # no outline — so on a white dialog the field was invisible (white box on
    # white, no border) and users could not see where to type. Give every entry
    # a solid 1px border in the theme's BORDER colour so the field is always
    # visible regardless of the surface behind it.
    e=tk.Entry(parent,textvariable=var,width=width,
               bg=INPUT_BG,fg=fg,insertbackground=TEAL,
               relief="solid",bd=1,
               highlightbackground=BORDER,highlightcolor=TEAL,highlightthickness=1,
               font=FM if mono else FB,**kw)
    e.var=var; return e

def _lbl(parent,text,fg=MUTED,font=None,**kw):
    return tk.Label(parent,text=text,bg=parent["bg"],fg=fg,font=font or FSL,**kw)

def _validate_var_name(name: str):
    """
    Returns (True, "") if name is valid, else (False, reason).
    Rules:
      - Must not be empty
      - Must start with a letter (a-z / A-Z) or underscore
      - May contain letters, digits, underscores only (no spaces or symbols)
      - Cannot be *only* digits (e.g. "123" is rejected; "x1" is fine)
      - Maximum 40 characters
    """
    import re as _re
    n = name.strip()
    if not n:
        return False, "Name cannot be empty."
    if len(n) > 40:
        return False, "Name must be 40 characters or fewer."
    if n.isdigit():
        return False, "Name cannot be only numbers. Add a letter (e.g. cost_1)."
    if not _re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", n):
        if n[0].isdigit():
            return False, "Name must start with a letter or underscore, not a number."
        return False, ("Name can only contain letters, numbers, and underscores. "
                       "No spaces or symbols allowed.")
    return True, ""


def _sanitize_var_name(raw: str) -> str:
    """
    Turn an arbitrary spreadsheet column header into a valid ProRisk variable
    name. Symbols are REMOVED (not turned into underscores), so "Cost ($)"
    becomes "Cost" rather than "Cost____". Spaces separate words, so
    "Labour Cost" becomes "Labour_Cost".

    Steps:
      - whitespace (spaces, tabs) becomes a single underscore
      - every character that is not a letter, digit, or underscore is dropped
      - runs of underscores collapse to one, and leading/trailing ones are trimmed
      - if the result starts with a digit, prefix "col_" (names can't start
        with a number)
      - trim to 40 characters, the validator's maximum
      - if nothing usable is left, fall back to "input"

    The output is always accepted by _validate_var_name (unless empty input
    with no letters at all, which falls back to "input").
    """
    import re as _re
    s = str(raw).strip()
    # spaces/tabs -> underscore so word boundaries survive
    s = _re.sub(r"\s+", "_", s)
    # drop anything that isn't a letter, digit, or underscore (removes $, %, (), etc.)
    s = _re.sub(r"[^A-Za-z0-9_]", "", s)
    # collapse repeated underscores and trim the ends
    s = _re.sub(r"_+", "_", s).strip("_")
    if not s:
        return "input"
    # can't start with a digit
    if s[0].isdigit():
        s = "col_" + s
    return s[:40]

def _run_in_thread(widget, fn, on_done, on_err, poll_ms=120):
    """
    Run fn() on a daemon thread and deliver its result (or error) to the main
    thread via a queue + after() poller. Worker threads must never call
    Tkinter directly — on Windows that intermittently crashes with
    "main thread is not in main loop".
    """
    q = queue.Queue()
    def _worker():
        try:
            q.put(("ok", fn()))
        except Exception as e:
            q.put(("err", (str(e), traceback.format_exc())))
    threading.Thread(target=_worker, daemon=True).start()
    def _poll():
        try:
            status, payload = q.get_nowait()
        except queue.Empty:
            widget.after(poll_ms, _poll)
            return
        if status == "ok":
            on_done(payload)
        else:
            on_err(*payload)
    widget.after(poll_ms, _poll)

def _bind_debounced_redraw(canvas, redraw, delay=120):
    """
    Bind <Configure> so the chart redraws once, ~delay ms after the LAST
    resize event, instead of on every event. Maximizing the window fires a
    burst of Configure events; redrawing synchronously on each one (thousands
    of canvas item creations across stacked charts) freezes the UI.

    Also binds <Map> so the canvas immediately paints its placeholder state
    the instant it becomes visible — this eliminates the black-square flash
    that appears on startup before the first <Configure> event fires.
    """
    canvas._rsz_job  = None
    canvas._rsz_last = (-1, -1)

    def _on_cfg(e):
        size = (e.width, e.height)
        if size == canvas._rsz_last:
            return                       # spurious event, same size
        canvas._rsz_last = size
        if canvas._rsz_job is not None:
            try: canvas.after_cancel(canvas._rsz_job)
            except Exception: pass
        canvas._rsz_job = canvas.after(delay, redraw)

    def _on_map(e):
        # Paint immediately when first shown so the background colour is
        # visible before the first Configure fires. after(0) ensures the
        # canvas has real dimensions by the time redraw() runs.
        canvas.after(0, redraw)

    canvas.bind("<Configure>", _on_cfg)
    canvas.bind("<Map>",       _on_map)

def _combo(parent,var,values,width=14):
    return ttk.Combobox(parent,textvariable=var,values=values,
                        width=width,state="readonly",style="P.TCombobox",font=FB)

def _shdr(parent,text):
    f=tk.Frame(parent,bg=parent["bg"]); f.pack(fill="x",padx=12,pady=(12,3))
    tk.Label(f,text=text,bg=parent["bg"],fg=TEAL,font=FS).pack(side="left")
    tk.Frame(f,bg=BORDER,height=1).pack(side="left",fill="x",expand=True,padx=(8,0),pady=5)

# ── Dist Param Editor 
class DistParamEditor(tk.Toplevel):
    def __init__(self,master,inp,data_df,on_save):
        super().__init__(master); self.title(f"Edit - {inp.name}")
        try: _set_app_icon(self)
        except Exception: pass
        self.configure(bg=PANEL); self.resizable(False,False); self.grab_set()
        self._inp=inp; self._df=data_df; self._on_save=on_save
        self._app=master   # reference to ProRiskApp for querying used columns
        self._fits=[]; self._build(); self.wait_window()

    def _build(self):
        top=tk.Frame(self,bg=PANEL,padx=14,pady=10); top.pack(fill="x")
        r0=tk.Frame(top,bg=PANEL); r0.pack(fill="x",pady=2)
        _lbl(r0,"Name:").pack(side="left")
        self._ne=_entry(r0,16,self._inp.name,fg=TEAL); self._ne.pack(side="left",padx=(4,12))
        if not self._inp.name:
            self._ne.config(fg="#888888"); self._ne.insert(0,"e.g. labour_cost")
            def _ni(e):
                if self._ne.get()=="e.g. labour_cost":
                    self._ne.delete(0,"end"); self._ne.config(fg=TEAL)
            def _no(e):
                if not self._ne.get().strip():
                    self._ne.insert(0,"e.g. labour_cost"); self._ne.config(fg="#888888")
            self._ne.bind("<FocusIn>",_ni); self._ne.bind("<FocusOut>",_no)
        _lbl(r0,"Unit (optional):").pack(side="left")
        self._ue=_entry(r0,8,self._inp.unit); self._ue.pack(side="left",padx=4)
        r1=tk.Frame(top,bg=PANEL); r1.pack(fill="x",pady=2)
        _lbl(r1,"Description:").pack(side="left")
        self._de=_entry(r1,34,self._inp.description); self._de.pack(side="left",padx=4)

        # IMPORTANT: pack the bottom rows (Save/Cancel buttons, then Truncation)
        # BEFORE the expanding notebook. In Tk, side="bottom" widgets packed
        # first are reserved space at the very bottom, so the notebook fills the
        # middle and the buttons can never be pushed off-screen — which was the
        # bug when the Fit-from-Data column list made the dialog too tall.
        bot=tk.Frame(self,bg=PANEL,padx=14,pady=8); bot.pack(side="bottom",fill="x")
        Btn(bot,"Save",cmd=self._save,accent=True).pack(side="right",padx=(6,0))
        Btn(bot,"Cancel",cmd=self.destroy).pack(side="right")

        tr=tk.Frame(self,bg=PANEL,padx=14,pady=6); tr.pack(side="bottom",fill="x")
        _lbl(tr,"Truncation: Min").pack(side="left")
        self._tlo=_entry(tr,7,self._inp.trunc_low if self._inp.trunc_low is not None else "")
        self._tlo.pack(side="left",padx=(3,10))
        _lbl(tr,"Max").pack(side="left")
        self._thi=_entry(tr,7,self._inp.trunc_high if self._inp.trunc_high is not None else "")
        self._thi.pack(side="left",padx=3)

        nb=ttk.Notebook(self,style="P.TNotebook"); nb.pack(fill="both",expand=True,padx=12,pady=4)
        self._t_man=tk.Frame(nb,bg=CARD,padx=10,pady=8)
        self._t_dat=tk.Frame(nb,bg=CARD,padx=10,pady=8)
        self._t_con=tk.Frame(nb,bg=CARD,padx=10,pady=8)
        nb.add(self._t_man,text="Manual")
        nb.add(self._t_dat,text="Fit from Data")
        nb.add(self._t_con,text="Constant")
        tab_map={"manual":0,"data":1,"constant":2}
        nb.select(tab_map.get(self._inp.source,0)); self._nb=nb
        self._build_man(); self._build_dat(); self._build_con()

        # Cap the dialog height so it always fits on screen. If the natural
        # height exceeds ~90% of the screen, clamp it — the notebook's internal
        # scrolling handles overflow, and the button row stays visible.
        self.update_idletasks()
        sw = self.winfo_screenwidth(); sh = self.winfo_screenheight()
        w = self.winfo_reqwidth(); h = self.winfo_reqheight()
        max_h = int(sh * 0.88)
        if h > max_h: h = max_h
        # Centre on screen
        x = (sw - w)//2; y = max(0, (sh - h)//2 - 20)
        self.geometry(f"{w}x{h}+{x}+{y}")

    # Distributions that get friendly min/most-likely/max entry instead of
    # raw scipy parameters. Maps dist_name -> (labels, converter -> scipy params).
    _FRIENDLY = {
        "PERT":       (["Min", "Most Likely", "Max"],
                       lambda a,b,c: _pert_params(a,b,c)),
        "Triangular": (["Min", "Peak", "Max"],
                       lambda a,b,c: _triang_params(a,b,c)),
        "Uniform":    (["Min", "Max"],
                       lambda a,b: (a, b-a)),
    }

    def _build_man(self):
        p=self._t_man
        r=tk.Frame(p,bg=CARD); r.pack(fill="x",pady=4)
        _lbl(r,"Distribution:",fg=WHITE).pack(side="left")
        self._dv=tk.StringVar(value=self._inp.dist_name)
        cb=_combo(r,self._dv,DIST_NAMES,width=16); cb.pack(side="left",padx=8)
        cb.bind("<<ComboboxSelected>>",lambda _:self._reparam())
        self._pf=tk.Frame(p,bg=CARD); self._pf.pack(fill="x",pady=2)
        # Live preview canvas — shows the distribution shape as the user types.
        self._prev_canvas = tk.Canvas(p, bg=CARD, height=110,
                                      highlightthickness=1,
                                      highlightbackground=BORDER)
        self._prev_canvas.pack(fill="x", padx=4, pady=(6,2))
        self._pes=[]; self._reparam()

    def _reparam(self):
        for w in self._pf.winfo_children(): w.destroy()
        self._pes.clear()
        dn = self._dv.get()
        friendly = DistParamEditor._FRIENDLY.get(dn)
        if friendly:
            labels, _ = friendly
            ex_vals = self._inp.params if self._inp.dist_name == dn else []
            defaults = self._reverse_friendly(dn, ex_vals)
            hint = tk.Label(self._pf, text=f"Enter the {dn} range:", bg=CARD,
                            fg=TEAL, font=(FONT, 8, "italic"))
            hint.pack(anchor="w", pady=(0,3))
            row = tk.Frame(self._pf, bg=CARD); row.pack(anchor="w")
            for i, lbl in enumerate(labels):
                f=tk.Frame(row,bg=CARD); f.pack(side="left",padx=5)
                _lbl(f,lbl,fg=MUTED).pack(anchor="w")
                dv = defaults[i] if i < len(defaults) else (0.0 if i==0 else 1.0)
                e=_entry(f,10,round(float(dv),4)); e.pack(); self._pes.append(e)
        else:
            _,_,pnames=DISTRIBUTIONS[dn]
            ex=self._inp.params if self._inp.dist_name==dn else []
            row = tk.Frame(self._pf, bg=CARD); row.pack(anchor="w")
            for i,pn in enumerate(pnames):
                f=tk.Frame(row,bg=CARD); f.pack(side="left",padx=5)
                _lbl(f,pn,fg=MUTED).pack(anchor="w")
                dv=ex[i] if i<len(ex) else 1.0
                e=_entry(f,9,round(float(dv),6)); e.pack(); self._pes.append(e)
        # Wire live preview: redraw whenever any param entry changes.
        for e in self._pes:
            e.var.trace_add("write", lambda *_: self._draw_preview())
        self._draw_preview()

    def _reverse_friendly(self, dn, params):
        """Convert stored scipy params back to friendly (min, likely, max)."""
        try:
            if dn == "PERT" and len(params) >= 4:
                a,b,loc,scale = params[:4]
                low=loc; high=loc+scale
                ml = low + (high-low)*a/(a+b)
                return [round(low,4), round(ml,4), round(high,4)]
            if dn == "Triangular" and len(params) >= 3:
                c,loc,scale = params[:3]
                low=loc; high=loc+scale; peak=low+c*scale
                return [round(low,4), round(peak,4), round(high,4)]
            if dn == "Uniform" and len(params) >= 2:
                loc,scale = params[:2]
                return [round(loc,4), round(loc+scale,4)]
        except Exception:
            pass
        return []

    def _current_scipy_params(self):
        """Read the current entry values and convert to scipy params (or None)."""
        dn = self._dv.get()
        try:
            raw = [float(e.var.get()) for e in self._pes]
        except (ValueError, tk.TclError):
            return None
        friendly = DistParamEditor._FRIENDLY.get(dn)
        if friendly:
            _, conv = friendly
            try:
                return list(conv(*raw))
            except Exception:
                return None
        return raw

    def _draw_preview(self):
        """Draw a live thumbnail of the currently-specified distribution."""
        cv = getattr(self, "_prev_canvas", None)
        if cv is None: return
        cv.delete("all")
        W = cv.winfo_width(); H = cv.winfo_height()
        if W < 20: W = 380
        if H < 20: H = 110
        dn = self._dv.get()
        params = self._current_scipy_params()
        if params is None:
            cv.create_text(W//2, H//2, text="Enter valid values to preview",
                           fill=MUTED, font=FSL); return
        try:
            dist_obj, _, _ = DISTRIBUTIONS[dn]
            frozen = dist_obj(*params)
            # For bounded distributions (Uniform, Triangular, PERT) the extreme
            # percentiles collapse to the edges — use the true support instead
            # with a small margin so the shape is visible.
            if dn in ("Uniform", "Triangular", "PERT"):
                lo = float(frozen.ppf(0.0)); hi = float(frozen.ppf(1.0))
                if np.isfinite(lo) and np.isfinite(hi) and hi > lo:
                    m = (hi - lo) * 0.04
                    lo -= m; hi += m
                else:
                    lo = float(frozen.ppf(0.005)); hi = float(frozen.ppf(0.995))
            else:
                lo = float(frozen.ppf(0.005)); hi = float(frozen.ppf(0.995))
            if not (np.isfinite(lo) and np.isfinite(hi)) or hi <= lo:
                raise ValueError
            xs = np.linspace(lo, hi, 120)
            ys = frozen.pdf(xs)
            ymax = float(np.max(ys)) if np.max(ys) > 0 else 1.0
            PAD_B=18; PAD_T=8; PAD_X=10
            def _sx(x): return PAD_X+(x-lo)/(hi-lo)*(W-2*PAD_X)
            def _sy(y): return (H-PAD_B)-(y/ymax)*(H-PAD_B-PAD_T)
            # Filled area under the curve
            pts=[_sx(lo), H-PAD_B]
            for x,y in zip(xs,ys):
                pts += [_sx(x), _sy(y)]
            pts += [_sx(hi), H-PAD_B]
            cv.create_polygon(*pts, fill="#D6E8F7", outline="")
            # Curve line
            line_pts=[]
            for x,y in zip(xs,ys):
                line_pts += [_sx(x), _sy(y)]
            if len(line_pts)>=4:
                cv.create_line(*line_pts, fill=TEAL, width=2, smooth=True)
            # Axis baseline + min/max labels
            cv.create_line(PAD_X, H-PAD_B, W-PAD_X, H-PAD_B, fill=BORDER)
            def _f(v): return f"{v:.3g}"
            cv.create_text(PAD_X, H-8, text=_f(lo), fill=MUTED, font=FSL, anchor="w")
            cv.create_text(W-PAD_X, H-8, text=_f(hi), fill=MUTED, font=FSL, anchor="e")
            # Mark the most-likely / peak for friendly dists
            if dn in ("PERT","Triangular"):
                try:
                    mode_x = float(self._pes[1].var.get())
                    if lo <= mode_x <= hi:
                        mx=_sx(mode_x)
                        cv.create_line(mx, PAD_T, mx, H-PAD_B, fill=PURPLE, dash=(3,2))
                except Exception:
                    pass
        except Exception:
            cv.create_text(W//2, H//2, text="Preview unavailable for these values",
                           fill=MUTED, font=FSL)

    def _build_dat(self):
        p=self._t_dat

        all_cols = list(self._df.columns) if self._df is not None else []
        # Exclude columns already fitted to OTHER inputs, so each data column is
        # only used once. The column for THIS input (if any) stays available.
        used = set()
        try:
            for other in getattr(self._app, "_inputs", []):
                if other is self._inp:
                    continue
                dc = getattr(other, "data_col", "")
                if dc and getattr(other, "source", "") == "data":
                    used.add(dc)
        except Exception:
            used = set()
        my_col = getattr(self._inp, "data_col", "")
        cols = [c for c in all_cols if c not in used or c == my_col]

        self._cv = tk.StringVar(value=my_col or "")
        self._col_rows = {}   # column name -> row frame, for highlight on select

        if self._df is None or not cols:
            tk.Label(p, text="No Excel data loaded — load a file in the "
                              "header bar first, or use Manual / Constant.",
                     bg=CARD, fg=MUTED, font=FSL, wraplength=420,
                     justify="left").pack(anchor="w", pady=10)
            self._ft = None
            self._fst = _lbl(p, "", fg=MUTED); self._fst.pack(anchor="w")
            return

        tk.Label(p, text="Select a column to fit a distribution:",
                 bg=CARD, fg=WHITE, font=(FONT, 9, "bold")).pack(anchor="w", pady=(0,2))
        tk.Label(p, text="Fitting this one input. To fit many columns at once, "
                         "close this and use \u26A1 Fit from Spreadsheet.",
                 bg=CARD, fg=MUTED, font=("Helvetica",8,"italic"),
                 wraplength=440, justify="left").pack(anchor="w", pady=(0,4))

        # Scrollable list of every available column, each with its own
        # one-click Fit button. This replaces the old dropdown-then-Fit
        # ritual — most users are here to fit data, so the columns are
        # right in front of them immediately.
        list_outer = tk.Frame(p, bg=CARD, highlightbackground=BORDER,
                              highlightthickness=1)
        list_outer.pack(fill="x", pady=(0,6))
        canvas_h = min(36 * len(cols) + 4, 200)   # cap height, scroll if many cols
        col_canvas = tk.Canvas(list_outer, bg=CARD, highlightthickness=0,
                               height=canvas_h)
        vsb = ttk.Scrollbar(list_outer, orient="vertical", command=col_canvas.yview)
        col_canvas.configure(yscrollcommand=vsb.set)
        col_canvas.pack(side="left", fill="both", expand=True)
        if canvas_h >= 200:
            vsb.pack(side="right", fill="y")
        inner = tk.Frame(col_canvas, bg=CARD)
        win_id = col_canvas.create_window((0,0), window=inner, anchor="nw")
        inner.bind("<Configure>",
                   lambda e: col_canvas.configure(scrollregion=col_canvas.bbox("all")))
        col_canvas.bind("<Configure>",
                        lambda e: col_canvas.itemconfig(win_id, width=e.width))

        def _quick_stats(col):
            try:
                x = pd.to_numeric(self._df[col], errors="coerce").dropna()
                if len(x) == 0:
                    return "no numeric data", AMBER
                if len(x) < 5:
                    return (f"only {len(x)} value{'s' if len(x)!=1 else ''} — "
                            f"need at least 5 to fit"), AMBER
                return f"n={len(x)}  ·  mean={x.mean():.3g}  ·  std={x.std():.3g}", MUTED
            except Exception:
                return "", MUTED

        def _select_col(col):
            self._cv.set(col)
            for c, row in self._col_rows.items():
                row.config(bg=(SEL if c == col else CARD))
                for w in row.winfo_children():
                    try: w.config(bg=(SEL if c == col else CARD))
                    except Exception: pass
            self._autofill_name_from_col()

        def _select_and_fit(col):
            _select_col(col)
            self._fit()

        for col in cols:
            row = tk.Frame(inner, bg=CARD, cursor="hand2")
            row.pack(fill="x")
            is_sel = (col == my_col)
            if is_sel: row.config(bg=SEL)
            self._col_rows[col] = row

            left = tk.Frame(row, bg=row["bg"], cursor="hand2")
            left.pack(side="left", fill="both", expand=True, padx=(8,4), pady=4)
            name_lbl = tk.Label(left, text=col, bg=row["bg"], fg=WHITE,
                                font=(FONT, 9, "bold"), anchor="w", cursor="hand2")
            name_lbl.pack(anchor="w")
            stat_text, stat_color = _quick_stats(col)
            stat_lbl = tk.Label(left, text=stat_text, bg=row["bg"],
                                fg=stat_color, font=FSL, anchor="w", cursor="hand2")
            stat_lbl.pack(anchor="w")

            fit_btn = Btn(row, "Fit →", cmd=lambda c=col: _select_and_fit(c), sm=True)
            fit_btn.pack(side="right", padx=8, pady=4)

            for w in (row, left, name_lbl, stat_lbl):
                w.bind("<Button-1>", lambda e, c=col: _select_col(c))

        # Auto-populate the Name field from the selected column name (if the
        # name is still empty or the placeholder).
        self._cv.trace("w", self._autofill_name_from_col)
        if my_col:
            self._autofill_name_from_col()

        tcols=("Distribution","AIC","BIC","KS","KS p")
        self._ft=ttk.Treeview(p,columns=tcols,show="headings",style="P.Treeview",height=7)
        for c,w in zip(tcols,[130,80,80,80,80]):
            self._ft.heading(c,text=c); self._ft.column(c,width=w,anchor="center")
        self._ft.column("Distribution",anchor="w"); self._ft.pack(fill="x",pady=4)
        self._ft.bind("<<TreeviewSelect>>",self._ftsel)
        self._fst=_lbl(p,"Click a column above, or its Fit → button.",fg=MUTED)
        self._fst.pack(anchor="w")

    def _autofill_name_from_col(self, *args):
        """Auto-populate the Name field from the selected data column.

        Overwrites the name only if it is empty, the placeholder, or a value
        this method itself previously auto-filled. A name the user typed by
        hand is never touched.
        """
        col = self._cv.get()
        if not col:
            return
        cur = self._ne.get().strip()
        if cur == "e.g. labour_cost":
            cur = ""
        # Was the current value auto-filled by us? (track last autofill)
        last_auto = getattr(self, "_last_autofill_name", "")
        if cur and cur != last_auto:
            return   # user typed their own name — never overwrite
        # Sanitise: remove symbols entirely (spaces mark word breaks), so
        # "Cost ($)" becomes "Cost" rather than "Cost____".
        safe = _sanitize_var_name(col)
        if safe:
            self._ne.delete(0, "end")
            self._ne.config(fg=TEAL)
            self._ne.insert(0, safe)
            self._last_autofill_name = safe

    def _fit(self):
        col=self._cv.get()
        if not col or self._df is None or col not in self._df.columns:
            messagebox.showwarning("No Data","Select a valid column.",parent=self); return
        x=pd.to_numeric(self._df[col],errors="coerce").dropna().values
        if len(x) < 5:
            messagebox.showwarning(
                "Not Enough Data",
                f"The column \"{col}\" has only {len(x)} numeric value"
                f"{'s' if len(x)!=1 else ''} after removing blanks/text.\n\n"
                f"Distribution fitting needs at least 5 numeric data points "
                f"to produce a meaningful result.\n\n"
                f"Try a different column, add more data, or use Manual entry "
                f"instead if you only have a few values.",
                parent=self)
            return
        try: self._fits=fit_distribution(x,top_n=10)
        except ValueError as e: messagebox.showerror("Fit Error",str(e),parent=self); return
        for it in self._ft.get_children(): self._ft.delete(it)
        for i,r in enumerate(self._fits):
            self._ft.insert("","end",iid=str(i),
                values=(r.dist_name,f"{r.aic:.4f}",f"{r.bic:.4f}",
                        f"{r.ks_stat:.4f}",f"{r.ks_pvalue:.4f}"),
                tags=("e" if i%2==0 else "o",))
        self._ft.tag_configure("e",background="#EEF4FF")
        self._ft.tag_configure("o",background="#FFFFFF")
        if self._fits:
            self._ft.selection_set("0")
            self._fst.config(text=f"Best: {self._fits[0].dist_name} (AIC {self._fits[0].aic:.4f})",fg=GREEN)
        self._data_col=col; self._data_arr=x

    def _ftsel(self,_=None):
        sel=self._ft.selection()
        if sel:
            r=self._fits[int(sel[0])]
            self._fst.config(text=f"{r.dist_name}: "+", ".join(
                f"{n}={v:.4g}" for n,v in zip(r.param_names,r.params)),fg=TEAL)

    def _build_con(self):
        p=self._t_con
        r=tk.Frame(p,bg=CARD); r.pack(fill="x",pady=8)
        _lbl(r,"Value:",fg=WHITE).pack(side="left")
        self._ce=_entry(r,16,self._inp.constant if self._inp.source=="constant" else 1.0,fg=AMBER)
        self._ce.pack(side="left",padx=8)
        _lbl(p,"Constants are fixed — no uncertainty across simulations.",fg=MUTED).pack(anchor="w",pady=8)

    def _save(self):
        tab=self._nb.index(self._nb.select())
        src=["manual","data","constant"][tab]
        _raw = self._ne.var.get().strip()
        self._inp.name = "" if _raw == "e.g. labour_cost" else _raw
        self._inp.unit=self._ue.var.get().strip()
        self._inp.description=self._de.var.get().strip()
        _ok, _reason = _validate_var_name(self._inp.name)
        if not _ok:
            messagebox.showwarning("Invalid Name", _reason, parent=self); return
        def _pt(e):
            v=e.var.get().strip()
            if not v: return None
            try: return float(v)
            except: return None
        self._inp.trunc_low=_pt(self._tlo); self._inp.trunc_high=_pt(self._thi)
        if src=="manual":
            dn=self._dv.get()
            try: raw_vals=[float(e.var.get()) for e in self._pes]
            except ValueError: messagebox.showerror("Bad Params","Parameters must be numbers.",parent=self); return
            friendly = DistParamEditor._FRIENDLY.get(dn)
            if friendly:
                _, conv = friendly
                try:
                    params = list(conv(*raw_vals))
                except Exception as ex2:
                    messagebox.showerror("Invalid Range", str(ex2), parent=self); return
            else:
                params = raw_vals
            self._inp.source="manual"; self._inp.dist_name=dn
            self._inp.params=params; self._inp.fit=None; self._inp.data=None
        elif src=="data":
            if not self._fits:
                messagebox.showwarning("No Fit","Run Fit first.",parent=self); return
            sel=self._ft.selection()
            if not sel: messagebox.showwarning("No Selection","Select a distribution.",parent=self); return
            r=self._fits[int(sel[0])]
            self._inp.source="data"; self._inp.dist_name=r.dist_name
            self._inp.params=list(r.params); self._inp.fit=r
            self._inp.data=getattr(self,"_data_arr",None)
            self._inp.data_col=getattr(self,"_data_col","")
        elif src=="constant":
            try: val=float(self._ce.var.get())
            except ValueError: messagebox.showerror("Bad Value","Must be a number.",parent=self); return
            self._inp.source="constant"; self._inp.constant=val
        self._on_save(self._inp); self.destroy()


# ── Bulk Fit From Spreadsheet ────────────────────────────────────────────────
class BulkFitDialog(tk.Toplevel):
    """
    Select multiple columns with checkboxes, then fit them all at once with a
    single click. Every selected column becomes its own fitted input in the
    model. This is the fast path for the common workflow where many columns in
    a sheet each become an input.
    """
    def __init__(self, app):
        super().__init__(app)
        self.title("Fit from Spreadsheet")
        try: _set_app_icon(self)
        except Exception: pass
        self.configure(bg=PANEL)
        self.resizable(False, False)
        self._app = app
        self._df  = app._data
        self.withdraw()

        used_cols = {getattr(i, "data_col", "") for i in app._inputs
                     if getattr(i, "source", "") == "data" and getattr(i, "data_col", "")}
        self._checks = {}   # col -> (BooleanVar, row_frame, status_lbl, fittable)

        hdr = tk.Frame(self, bg=TEAL2, padx=16, pady=12)
        hdr.pack(fill="x")
        tk.Label(hdr, text="Fit from Spreadsheet", bg=TEAL2, fg="#FFFFFF",
                 font=(FONT, 13, "bold")).pack(anchor="w")
        n_cols = len(self._df.columns) if self._df is not None else 0
        tk.Label(hdr, text="Tick every column you want to fit, then click Fit "
                           "Selected — each becomes an input.",
                 bg=TEAL2, fg="#C8E4F8", font=FSL).pack(anchor="w", pady=(2,0))

        # ── Footer packed FIRST (side=bottom) so buttons never fall off ──────
        ftr = tk.Frame(self, bg=PANEL, padx=14, pady=10)
        ftr.pack(side="bottom", fill="x")
        self._status_lbl = tk.Label(ftr, text="", bg=PANEL, fg=GREEN, font=FSL)
        self._status_lbl.pack(side="left")
        Btn(ftr, "Done", cmd=self.destroy).pack(side="right", padx=(6,0))
        self._fit_btn = Btn(ftr, "Fit Selected", cmd=self._fit_selected, accent=True)
        self._fit_btn.pack(side="right")

        # Select-all / clear row (also bottom, above footer)
        selrow = tk.Frame(self, bg=PANEL, padx=14, pady=4)
        selrow.pack(side="bottom", fill="x")
        Btn(selrow, "Select all fittable", cmd=self._select_all, sm=True).pack(side="left")
        Btn(selrow, "Clear", cmd=self._clear_all, sm=True).pack(side="left", padx=(6,0))
        self._sel_count = tk.Label(selrow, text="0 selected", bg=PANEL,
                                   fg=MUTED, font=FSL)
        self._sel_count.pack(side="right")

        body = tk.Frame(self, bg=PANEL, padx=14, pady=10)
        body.pack(fill="both", expand=True)

        canvas_h = min(420, 44 * max(n_cols, 1) + 10)
        outer = tk.Frame(body, bg=PANEL); outer.pack(fill="both", expand=True)
        cnv = tk.Canvas(outer, bg=PANEL, highlightthickness=0,
                        width=560, height=canvas_h)
        vsb = ttk.Scrollbar(outer, orient="vertical", command=cnv.yview)
        cnv.configure(yscrollcommand=vsb.set)
        cnv.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        list_frame = tk.Frame(cnv, bg=PANEL)
        cnv.create_window((0,0), window=list_frame, anchor="nw")
        list_frame.bind("<Configure>",
                        lambda e: cnv.configure(scrollregion=cnv.bbox("all")))

        if self._df is None or n_cols == 0:
            tk.Label(list_frame, text="No spreadsheet loaded.\nLoad a CSV or Excel file first.",
                     bg=PANEL, fg=MUTED, font=FSL, justify="left").pack(anchor="w", pady=20)
        else:
            for col in self._df.columns:
                self._make_col_row(list_frame, col, already_used=(col in used_cols))

        self.bind("<Escape>", lambda _: self.destroy())

        self.update_idletasks()
        px, py = app.winfo_x(), app.winfo_y()
        pw, ph = app.winfo_width(), app.winfo_height()
        dw = 600
        sh = self.winfo_screenheight()
        dh = min(int(sh*0.85), self.winfo_reqheight())
        cx = px + (pw - dw) // 2
        cy = max(0, py + (ph - dh) // 2)
        self.geometry(f"{dw}x{dh}+{cx}+{cy}")
        self.deiconify(); self.grab_set(); self.focus_set()

    def _make_col_row(self, parent, col, already_used):
        row = tk.Frame(parent, bg=CARD, highlightbackground=BORDER,
                       highlightthickness=1, padx=8, pady=6)
        row.pack(fill="x", pady=2)

        # numeric preview
        try:
            x = pd.to_numeric(self._df[col], errors="coerce").dropna()
            n_valid = len(x)
        except Exception:
            n_valid = 0
        fittable = (n_valid >= 5) and (not already_used)

        var = tk.BooleanVar(value=False)
        chk = tk.Checkbutton(row, variable=var, bg=CARD, activebackground=CARD,
                             selectcolor=PANEL, cursor="hand2",
                             command=self._update_count)
        chk.pack(side="left", padx=(0,6))
        if not fittable:
            chk.config(state="disabled")

        left = tk.Frame(row, bg=CARD, cursor="hand2")
        left.pack(side="left", fill="x", expand=True)
        name_lbl = tk.Label(left, text=str(col), bg=CARD,
                            fg=WHITE if fittable else MUTED,
                            font=(FONT, 10, "bold"), anchor="w", cursor="hand2")
        name_lbl.pack(anchor="w")
        if already_used:
            prev = "already added as an input"
            col_fg = TEAL
        elif n_valid == 0:
            prev = "no numeric data"; col_fg = AMBER
        elif n_valid < 5:
            prev = f"only {n_valid} value{'s' if n_valid!=1 else ''} — need at least 5"
            col_fg = AMBER
        else:
            prev = f"{n_valid:,} numeric values — ready to fit"; col_fg = MUTED
        status_lbl = tk.Label(left, text=prev, bg=CARD, fg=col_fg, font=FSL,
                              anchor="w", cursor="hand2")
        status_lbl.pack(anchor="w")

        # clicking the row toggles the checkbox (if fittable)
        def _toggle(_e=None):
            if fittable:
                var.set(not var.get()); self._update_count()
        for w in (left, name_lbl, status_lbl):
            w.bind("<Button-1>", _toggle)

        self._checks[col] = (var, row, status_lbl, fittable)

    def _update_count(self):
        n = sum(1 for v,_,_,f in self._checks.values() if f and v.get())
        self._sel_count.config(text=f"{n} selected")

    def _select_all(self):
        for var,_,_,fittable in self._checks.values():
            if fittable: var.set(True)
        self._update_count()

    def _clear_all(self):
        for var,_,_,_ in self._checks.values():
            var.set(False)
        self._update_count()

    def _fit_selected(self):
        chosen = [c for c,(v,_,_,f) in self._checks.items() if f and v.get()]
        if not chosen:
            self._status_lbl.config(text="Tick at least one column first.", fg=AMBER)
            return

        total = len(chosen)
        fitted = 0; failed = []

        # Disable the button while fitting so it can't be double-clicked,
        # and show an immediate "Fitting…" message before the loop starts.
        self._fit_btn.config(state="disabled", text="Fitting…")
        self._status_lbl.config(
            text=f"Fitting {total} column{'s' if total!=1 else ''}…", fg=TEAL)
        self.update_idletasks()   # force repaint before the first fit starts

        for idx, col in enumerate(chosen, 1):
            var, row, status_lbl, _ = self._checks[col]

            # Live per-column status so the user can see progress
            self._status_lbl.config(
                text=f"Fitting {idx} of {total}:  {col}…", fg=TEAL)
            status_lbl.config(text="Fitting…", fg=TEAL)
            self.update_idletasks()   # repaint before this fit blocks the thread

            x = pd.to_numeric(self._df[col], errors="coerce").dropna().values
            try:
                fits = fit_distribution(x, top_n=1)
                if not fits:
                    raise ValueError("no suitable distribution")
                best = fits[0]
            except Exception as e:
                status_lbl.config(text=f"✘ fit failed: {e}", fg=RED)
                failed.append(col); continue

            safe = _sanitize_var_name(col)
            existing = {i.name for i in self._app._inputs}
            final = safe or "input"; n = 2
            while final in existing:
                final = f"{safe}_{n}"; n += 1

            inp = InputDef(name=final, source="data",
                           dist_name=best.dist_name, params=list(best.params))
            inp.fit = best; inp.data_col = col
            self._app._inputs.append(inp)
            self._app._make_irow(inp)

            status_lbl.config(text=f"✔ {best.dist_name}  →  \"{final}\"", fg=GREEN)
            var.set(False)
            self._checks[col] = (var, row, status_lbl, False)
            fitted += 1
            self.update_idletasks()   # repaint the tick mark immediately

        self._app._on_changed()
        self._update_count()

        # Restore button and show final summary
        self._fit_btn.config(state="normal", text="Fit Selected")
        msg = f"Fitted {fitted} column{'s' if fitted!=1 else ''} \u2192 added as inputs."
        if failed:
            msg += f"  {len(failed)} failed."
        self._status_lbl.config(text=msg, fg=GREEN if fitted else RED)


# ── Input Row 
class InputRow(tk.Frame):

    _SRC_COLORS={"constant":AMBER,"data":TEAL,"manual":PURPLE}
    def __init__(self,master,app,inp):
        super().__init__(master,bg=CARD,highlightbackground=BORDER,highlightthickness=1)
        self._app=app; self.inp=inp; self._build()
    def _build(self):
        self._stripe=tk.Frame(self,bg=self._SRC_COLORS.get(self.inp.source,MUTED),width=4)
        self._stripe.pack(side="left",fill="y")
        body=tk.Frame(self,bg=CARD); body.pack(side="left",fill="x",expand=True,padx=8,pady=4)
        r1=tk.Frame(body,bg=CARD); r1.pack(fill="x")
        _nl_text = self.inp.name if self.inp.name else "⚠ unnamed"
        _nl_fg   = WHITE if self.inp.name else "#F87171"
        _nl_bg   = SEL   if self.inp.name else BORDER
        self._nl=tk.Label(r1,text=_nl_text,bg=_nl_bg,fg=_nl_fg,
                          font=("Courier New",10,"bold"),padx=8,pady=2)
        self._nl.pack(side="left")
        self._dl=tk.Label(r1,text=self._dtxt(),bg=BORDER,fg=MUTED,font=FSL,padx=6,pady=2)
        self._dl.pack(side="left",padx=5)
        if self.inp.unit:
            tk.Label(r1,text=self.inp.unit,bg=CARD,fg=MUTED,font=FSL).pack(side="left")
        Btn(r1,"✎",cmd=self._edit,sm=True).pack(side="right",padx=(3,0))
        Btn(r1,"✕",cmd=self._del,sm=True,danger=True).pack(side="right",padx=2)
        r2=tk.Frame(body,bg=CARD); r2.pack(fill="x",pady=(2,0))
        self._sl=_lbl(r2,self._stxt(),fg=MUTED); self._sl.pack(side="left")
    def _dtxt(self):
        if self.inp.source=="constant": return "CONST"
        if self.inp.source=="data":     return f"DATA·{self.inp.dist_name}"
        return self.inp.dist_name
    def _stxt(self):
        if self.inp.source=="constant": return f"= {self.inp.constant}"
        pnames=DISTRIBUTIONS.get(self.inp.dist_name,(None,None,["p1","p2","p3","p4"]))[2]
        parts=[f"{pnames[i] if i<len(pnames) else 'p'+str(i)}={round(float(p),4)}"
               for i,p in enumerate(self.inp.params[:4])]
        tr=""
        if self.inp.trunc_low is not None or self.inp.trunc_high is not None:
            tr=f"  trunc[{self.inp.trunc_low},{self.inp.trunc_high}]"
        return "  ".join(parts)+tr
    def refresh(self):
        _nl_text = self.inp.name if self.inp.name else "⚠ unnamed"
        _nl_fg   = WHITE if self.inp.name else "#F87171"
        _nl_bg   = SEL   if self.inp.name else BORDER
        self._nl.config(text=_nl_text, fg=_nl_fg, bg=_nl_bg)
        self._dl.config(text=self._dtxt())
        self._sl.config(text=self._stxt())
        self._stripe.config(bg=self._SRC_COLORS.get(self.inp.source,MUTED))
    def _edit(self):
        DistParamEditor(self._app,self.inp,self._app._data,
                        on_save=lambda _:(self.refresh(),self._app._on_changed()))
    def _del(self): self._app._del_input(self)

# ── Output Row 
class OutputRow(tk.Frame):
    def __init__(self,master,app,out):
        super().__init__(master,bg=CARD,highlightbackground=BORDER,highlightthickness=1)
        self._app=app; self.out=out; self._build()
    def _build(self):
        tk.Frame(self,bg=AMBER,width=4).pack(side="left",fill="y")
        body=tk.Frame(self,bg=CARD); body.pack(side="left",fill="x",expand=True,padx=8,pady=4)
        r1=tk.Frame(body,bg=CARD); r1.pack(fill="x")
        _onl_text = self.out.name if self.out.name else "⚠ unnamed"
        _onl_fg   = AMBER  if self.out.name else "#F87171"
        _onl_bg   = SEL    if self.out.name else BORDER
        self._nl=tk.Label(r1,text=_onl_text,bg=_onl_bg,fg=_onl_fg,
                          font=("Courier New",10,"bold"),padx=8,pady=2)
        self._nl.pack(side="left")
        # Fit badge — hidden until simulation runs
        self._fit_badge=tk.Label(r1,text="",bg=CARD,fg=GREEN,font=FSL,padx=4,pady=2)
        self._fit_badge.pack(side="left",padx=4)
        if self.out.unit:
            self._unit_lbl=tk.Label(r1,text=self.out.unit,bg=CARD,fg=MUTED,font=FSL)
            self._unit_lbl.pack(side="left",padx=4)
        else:
            self._unit_lbl=None
        Btn(r1,"✎",cmd=self._edit,sm=True).pack(side="right",padx=(3,0))
        Btn(r1,"✕",cmd=self._del,sm=True,danger=True).pack(side="right",padx=2)
        r2=tk.Frame(body,bg=CARD); r2.pack(fill="x",pady=(2,0))
        self._fl=tk.Label(r2,text=self.out.formula,bg=CARD,fg=TEAL,font=FM,anchor="w")
        self._fl.pack(side="left",fill="x",expand=True)
        # Dist params row — shown after simulation
        r3=tk.Frame(body,bg=CARD); r3.pack(fill="x",pady=(1,0))
        self._pl=tk.Label(r3,text="",bg=CARD,fg=MUTED,font=FSL,anchor="w")
        self._pl.pack(side="left",fill="x",expand=True)
    def refresh(self):
        _onl_text = self.out.name if self.out.name else "⚠ unnamed"
        _onl_fg   = AMBER  if self.out.name else "#F87171"
        _onl_bg   = SEL    if self.out.name else BORDER
        self._nl.config(text=_onl_text, fg=_onl_fg, bg=_onl_bg)
        self._fl.config(text=self.out.formula)
        if self._unit_lbl:
            self._unit_lbl.config(text=self.out.unit)
    def set_fit(self, dist_name: str | None, params=None, param_names=None):
        """Show best-fit distribution badge + params after simulation."""
        if dist_name:
            self._fit_badge.config(text=f"~ {dist_name}", fg=GREEN)
            # Build param string like InputRow
            if params and param_names:
                parts=[f"{param_names[i] if i<len(param_names) else 'p'+str(i)}={round(float(p),4)}"
                       for i,p in enumerate(params[:4])]
                self._pl.config(text="  ".join(parts), fg=MUTED)
            elif params:
                parts=[f"p{i}={round(float(p),4)}" for i,p in enumerate(params[:4])]
                self._pl.config(text="  ".join(parts), fg=MUTED)
            else:
                self._pl.config(text="")
        else:
            self._fit_badge.config(text="")
            self._pl.config(text="")
    def _edit(self):
        my_idx=self._app._outputs.index(self.out) if self.out in self._app._outputs else len(self._app._outputs)
        input_names=[i.name for i in self._app._inputs]
        all_names=input_names+\
                  [o.name for o in self._app._outputs[:my_idx]]
        OutEditDlg(self._app,self.out,all_names,
                   on_save=lambda _:(self.refresh(),self._app._on_changed()),
                   input_names=input_names)
    def _del(self): self._app._del_output(self)

# ── Output Edit Dialog 
class OutEditDlg(tk.Toplevel):
    def __init__(self,master,out,inames,on_save,input_names=None):
        super().__init__(master); self.title("Edit Output")
        try: _set_app_icon(self)
        except Exception: pass
        self.configure(bg=PANEL); self.resizable(True,False); self.grab_set()
        self._out=out; self._names=inames; self._on_save=on_save
        # Names that are model inputs (vs prior outputs) for chip grouping.
        self._input_names=input_names if input_names is not None else list(inames)
        self._build(); self.wait_window()
    def _build(self):
        p=tk.Frame(self,bg=PANEL,padx=14,pady=12); p.pack(fill="both",expand=True)
        r0=tk.Frame(p,bg=PANEL); r0.pack(fill="x",pady=3)
        _lbl(r0,"Variable name:",fg=WHITE).pack(side="left")
        # Single field: serves as both the display name and the formula variable
        init_name=getattr(self._out,"var_name","") or self._out.name
        self._ne=_entry(r0,18,init_name,fg=AMBER); self._ne.pack(side="left",padx=(4,16))
        _lbl(r0,"Unit:").pack(side="left")
        self._ue=_entry(r0,10,self._out.unit); self._ue.pack(side="left",padx=4)
        _lbl(p,"This name is used as the display label and as the variable in formulas.",
             fg=MUTED,font=FSL).pack(anchor="w",pady=(0,6))
        r1=tk.Frame(p,bg=PANEL); r1.pack(fill="x",pady=3)
        _lbl(r1,"Formula:",fg=WHITE).pack(anchor="w")
        self._fe=_entry(r1,54,self._out.formula,mono=True); self._fe.pack(fill="x",pady=(3,0))
        self._fe.var.trace_add("write",lambda *_:self._val())
        # ── Available variables: filter box + wrapping chip flow ──────────────
        # With many inputs and prior outputs this list gets long, so we provide
        # a live filter and wrap the chips across rows (no endless horizontal
        # scroll). Type to narrow; click a chip to insert it into the formula.
        chips_hdr=tk.Frame(p,bg=PANEL); chips_hdr.pack(fill="x",pady=(8,0))
        _lbl(chips_hdr,"Available variables").pack(side="left")
        self._chip_count=_lbl(chips_hdr,"",fg=MUTED,font=FSL)
        self._chip_count.pack(side="left",padx=(8,0))
        _lbl(chips_hdr,"filter:").pack(side="left",padx=(16,4))
        self._chip_filter=_entry(chips_hdr,18,"")
        self._chip_filter.pack(side="left")

        # Scrollable, height-capped area that wraps chips onto multiple rows.
        chip_wrap=tk.Frame(p,bg=PANEL); chip_wrap.pack(fill="x",pady=(4,0))
        chip_canvas=tk.Canvas(chip_wrap,bg=PANEL,height=72,highlightthickness=0)
        vbar=ttk.Scrollbar(chip_wrap,orient="vertical",command=chip_canvas.yview)
        chip_canvas.configure(yscrollcommand=vbar.set)
        chip_canvas.pack(side="left",fill="x",expand=True)
        chips=tk.Frame(chip_canvas,bg=PANEL)
        chips.pack_propagate(False)   # respect the height set by _flow()
        _cwin=chip_canvas.create_window((0,0),window=chips,anchor="nw")

        # Keep the current chip widgets so we can re-flow them on resize.
        self._chip_widgets=[]

        def _render_chips(flt=""):
            for w in chips.winfo_children():
                w.destroy()
            self._chip_widgets=[]
            flt=flt.strip().lower()
            shown=[n for n in self._names if flt in n.lower()]
            # Group inputs first, then outputs, for visual clarity
            input_set=set(getattr(self,"_input_names",self._names))
            ordered=[n for n in shown if n in input_set]+\
                    [n for n in shown if n not in input_set]
            for nm in ordered:
                is_out = nm not in input_set
                c=tk.Label(chips,text=nm,
                           bg=(PANEL if is_out else SEL),
                           fg=(TEAL if is_out else WHITE),
                           font=("Courier New",9,"bold"),padx=6,pady=1,
                           cursor="hand2",
                           highlightbackground=BORDER,highlightthickness=1)
                c.bind("<Button-1>",lambda e,n=nm:self._ins(n))
                self._chip_widgets.append(c)
            self._chip_count.config(text=f"({len(shown)} of {len(self._names)})")
            _flow()

        def _flow(event=None):
            # True wrapping flow layout: position each chip with place(), moving
            # to a new row when the current row is full. pack(side="left") never
            # wraps, which is why chips ran off the edge before.
            avail = chip_canvas.winfo_width()
            if avail <= 1:
                avail = 760   # sensible default before the canvas is mapped
            chips.update_idletasks()
            x = 2; y = 2; row_h = 0; pad = 4
            for c in self._chip_widgets:
                w = c.winfo_reqwidth(); h = c.winfo_reqheight()
                if x + w > avail and x > 2:
                    # wrap to next row
                    x = 2; y += row_h + pad; row_h = 0
                c.place(x=x, y=y)
                x += w + pad
                row_h = max(row_h, h)
            total_h = y + row_h + 2
            # Size the inner frame to the wrapped height so the scrollregion is right
            chips.configure(height=total_h)
            chip_canvas.itemconfig(_cwin, width=avail, height=total_h)
            chip_canvas.configure(scrollregion=(0,0,avail,total_h))
            # Show the vertical scrollbar only if content exceeds the visible height
            if total_h > chip_canvas.winfo_height():
                vbar.pack(side="right",fill="y")
            else:
                vbar.pack_forget()

        def _reflow(event=None):
            _flow()

        chip_canvas.bind("<Configure>", _reflow)
        self._chip_filter.var.trace_add("write",
            lambda *_:( _render_chips(self._chip_filter.var.get())))

        def _wheel(e):
            if e.delta == 0: return "break"
            chip_canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")
            return "break"
        # Bind directly to the canvas and inner frame — NOT bind_all, which would
        # globally wipe the main window's scroll handler when unbound.
        chip_canvas.bind("<MouseWheel>", _wheel)
        chips.bind("<MouseWheel>", _wheel)

        _render_chips()
        self.after(50, _reflow)
        _lbl(p,"Functions: abs sqrt log log10 exp sin cos pi e min max pow",
             fg=MUTED).pack(anchor="w",pady=(6,0))
        self._st=_lbl(p,"",fg=GREEN); self._st.pack(anchor="w",pady=2)
        bot=tk.Frame(p,bg=PANEL); bot.pack(fill="x",pady=(8,0))
        Btn(bot,"Save",cmd=self._save,accent=True).pack(side="right",padx=(6,0))
        Btn(bot,"Cancel",cmd=self.destroy).pack(side="right")
        self._val()
    def _ins(self,n): self._fe.insert(tk.INSERT,n); self._fe.focus()
    def _val(self):
        f=self._fe.var.get().strip()
        if not f: self._st.config(text="",fg=MUTED); return
        ok,msg=validate_formula(f,self._names)
        self._st.config(text="✔  Valid" if ok else f"✘  {msg}",fg=GREEN if ok else RED)
    def _save(self):
        f=self._fe.var.get().strip(); n=self._ne.var.get().strip()
        _ok, _reason = _validate_var_name(n)
        if not _ok:
            messagebox.showwarning("Invalid Name", _reason, parent=self); return
        ok,msg=validate_formula(f,self._names)
        if not ok: messagebox.showerror("Bad Formula",msg,parent=self); return
        # name and var_name are the same single field
        self._out.name=n; self._out.var_name=n
        self._out.formula=f; self._out.unit=self._ue.var.get().strip()
        self._on_save(self._out); self.destroy()

# ── Canvas Histogram 
class Histogram(tk.Canvas):
    def __init__(self,master,**kw):
        super().__init__(master,bg=CARD,highlightthickness=0,**kw)
        self._arr=None; self._color=TEAL; self._title=""
        self._mode="dist"   # "dist" = histogram, "scurve" = cumulative S-curve
        self._yaxis="count" # "count" = raw counts, "relfreq" = relative frequency
        # Delimiters: two draggable markers that split the distribution into
        # left tail / central band / right tail, and report the probability
        # mass in each. This is how a reader asks "what is the chance we come
        # in under X?" by eye, instead of typing a number and reading a percent.
        self._delims_on = False
        self._dlo = None      # x-value of the left delimiter
        self._dhi = None      # x-value of the right delimiter
        self._drag = None     # "lo" | "hi" while dragging
        self._plot = None     # (PAD_L, PAD_R, lo, hi, W) of the last draw
        self._on_delim = None # callback(p_lo, p_hi) so the panel can show text
        # Theoretical overlay: the fitted distribution's PDF drawn on top of the
        # sampled histogram. If the curve and the bars disagree, the fit is poor
        # or the run is under-converged — this is how a user CHECKS the fit
        # rather than trusting it.
        self._fit = None      # a FitResult, or None
        self._overlay = False
        self.bind("<Button-1>",        self._delim_press)
        self.bind("<B1-Motion>",       self._delim_drag)
        self.bind("<ButtonRelease-1>", self._delim_release)
        self.bind("<Motion>",          self._delim_hover)
        _bind_debounced_redraw(self, self._draw)
    def load(self,arr,color=TEAL,title="",fit=None):
        self._arr=arr; self._color=color; self._title=title; self._fit=fit
        # Reset delimiters to the 5% / 95% convention on new data.
        self._dlo=self._dhi=None
        self._draw()
    def set_overlay(self, on):
        """Draw the fitted distribution's PDF over the sampled histogram."""
        self._overlay = bool(on); self._draw()
    def has_fit(self):
        return self._fit is not None
    def set_mode(self, mode):
        self._mode = mode; self._draw()
    def set_yaxis(self, mode):
        """'count' or 'relfreq'. Relative frequency reads as a percentage."""
        self._yaxis = mode; self._draw()
    def set_delimiters(self, on, callback=None):
        self._delims_on = bool(on)
        if callback is not None:
            self._on_delim = callback
        self._draw()

    # ── delimiter helpers ───────────────────────────────────────────────────
    def _ensure_delims(self, arr):
        """Default to the 5th and 95th percentiles, as @RISK users expect."""
        if self._dlo is None or self._dhi is None:
            self._dlo = float(np.percentile(arr, 5))
            self._dhi = float(np.percentile(arr, 95))

    def _px_to_val(self, x):
        if not self._plot: return None
        PAD_L, PAD_R, lo, hi, W = self._plot
        span = (W - PAD_L - PAD_R)
        if span <= 0 or hi == lo: return lo
        frac = (x - PAD_L) / span
        return lo + max(0.0, min(1.0, frac)) * (hi - lo)

    def _val_to_px(self, v):
        if not self._plot: return 0
        PAD_L, PAD_R, lo, hi, W = self._plot
        if hi == lo: return PAD_L
        return PAD_L + (v - lo) / (hi - lo) * (W - PAD_L - PAD_R)

    def _delim_press(self, ev):
        if not self._delims_on or self._arr is None or not self._plot: return
        # Grab whichever marker is nearest, if the click is close enough.
        d_lo = abs(ev.x - self._val_to_px(self._dlo))
        d_hi = abs(ev.x - self._val_to_px(self._dhi))
        if min(d_lo, d_hi) <= 12:
            self._drag = "lo" if d_lo <= d_hi else "hi"

    def _delim_drag(self, ev):
        if not self._drag: return
        v = self._px_to_val(ev.x)
        if v is None: return
        if self._drag == "lo":
            self._dlo = min(v, self._dhi)   # never cross over
        else:
            self._dhi = max(v, self._dlo)
        self._draw()

    def _delim_release(self, ev):
        self._drag = None

    def _delim_hover(self, ev):
        if not self._delims_on or not self._plot:
            return
        near = (abs(ev.x - self._val_to_px(self._dlo)) <= 12 or
                abs(ev.x - self._val_to_px(self._dhi)) <= 12)
        self.config(cursor="sb_h_double_arrow" if near else "")

    def _draw_delims(self, arr, W, H, PAD_L, PAD_R, top, bottom):
        """Draw the two markers plus the three probability labels."""
        self._ensure_delims(arr)
        n = len(arr)
        p_lo  = float((arr <  self._dlo).sum()) / n * 100.0
        p_hi  = float((arr >  self._dhi).sum()) / n * 100.0
        p_mid = max(0.0, 100.0 - p_lo - p_hi)

        x_lo = self._val_to_px(self._dlo)
        x_hi = self._val_to_px(self._dhi)

        # Shade the central band so the "90%" region reads at a glance.
        self.create_rectangle(x_lo, top, x_hi, bottom,
                              fill=self._color, outline="", stipple="gray12")
        for x in (x_lo, x_hi):
            self.create_line(x, top, x, bottom, fill=AMBER, width=2)
            self.create_polygon(x-5, top-1, x+5, top-1, x, top+7,
                                fill=AMBER, outline="")

        def _f(v):
            return f"{v:.3e}" if (v != 0 and (abs(v) < 1e-2 or abs(v) > 1e5)) else f"{v:.4g}"

        # The percentages sit on their own row just under the title, and the
        # values sit under the plot. Nothing shares a line with anything else.
        self.create_text((PAD_L + x_lo)/2, top - 9, text=f"{p_lo:.1f}%",
                         fill=MUTED, font=FSL)
        self.create_text((x_lo + x_hi)/2, top - 9, text=f"{p_mid:.1f}%",
                         fill=AMBER, font=("Helvetica", 9, "bold"))
        self.create_text((x_hi + (W-PAD_R))/2, top - 9, text=f"{p_hi:.1f}%",
                         fill=MUTED, font=FSL)
        # The delimiter values themselves, under the markers.
        self.create_text(x_lo, bottom+11, text=_f(self._dlo), fill=AMBER, font=FSL)
        self.create_text(x_hi, bottom+11, text=_f(self._dhi), fill=AMBER, font=FSL)

        if self._on_delim:
            try: self._on_delim(self._dlo, self._dhi, p_lo, p_mid, p_hi)
            except Exception: pass

    def _draw(self):
        self.delete("all")
        W=self.winfo_width(); H=self.winfo_height()
        if W<20 or H<20:
            self.config(bg=CARD); return
        if self._arr is None or len(self._arr)==0:
            self.create_text(W//2,H//2,text="Run simulation",fill=MUTED,font=FSL); return
        arr=self._arr[np.isfinite(self._arr)]
        if len(arr)==0: return
        if self._mode == "scurve":
            self._draw_scurve(arr, W, H); return
        PAD=36; bins=min(60,max(20,len(arr)//300))
        counts,edges=np.histogram(arr,bins=bins)
        # Y-axis mode. "count" plots raw counts (how many iterations landed in
        # each bin); "relfreq" plots relative frequency, i.e. the PROPORTION of
        # outcomes in each bin. Relative frequency is what a reader actually
        # wants: a bar of 0.05 means "5% of outcomes fell here", whereas a raw
        # count of 13,000 means nothing without knowing the iteration count.
        rel = (getattr(self, "_yaxis", "count") == "relfreq")
        total = int(counts.sum()) or 1
        vals = (counts / total) if rel else counts
        mc = float(vals.max()) if len(vals) and vals.max() > 0 else 1.0
        # Header height. The title needs a row; with delimiters on, their
        # percentages need a second row. Everything below is the plot area, so
        # bars and gridlines must be scaled to THAT, not to the whole canvas.
        top = 46 if self._delims_on else 20
        plot_h = (H - PAD) - top
        bw=(W-PAD*2)/bins
        for i,c in enumerate(vals):
            x0=PAD+i*bw; x1=x0+bw-1
            bh=(c/mc)*plot_h; y0=H-PAD; y1=H-PAD-bh
            self.create_rectangle(x0,y1,x1,y0,fill=self._color,outline="")
        # Y-axis ticks. Without these the bars are just relative heights and
        # the reader cannot tell 5% from 50%.
        for frac in (0.0, 0.5, 1.0):
            yy = (H-PAD) - frac*plot_h
            v  = mc*frac
            lab = (f"{v*100:.1f}%" if rel else f"{int(round(v))}")
            self.create_text(PAD-4, yy, text=lab, fill=MUTED, font=FSL, anchor="e")
            if frac > 0:
                self.create_line(PAD, yy, W-PAD, yy, fill=BORDER, dash=(2,3))
        lo=float(edges[0]); hi=float(edges[-1])
        def _x(v): return PAD+(v-lo)/(hi-lo)*(W-PAD*2) if hi!=lo else PAD
        # Remember the plot geometry so delimiter drags can map pixels <-> values.
        self._plot = (PAD, PAD, lo, hi, W)
        mean=float(np.mean(arr)); p5=float(np.percentile(arr,5)); p95=float(np.percentile(arr,95))
        if self._delims_on:
            self._draw_delims(arr, W, H, PAD, PAD, top, H-PAD)
        else:
            self.create_rectangle(_x(p5),top,_x(p95),H-PAD,fill=self._color,outline="",stipple="gray25")
        mx=_x(mean)
        self.create_line(mx,top,mx,H-PAD,fill=AMBER,width=2,dash=(4,3))

        # Theoretical overlay: the PDF of the distribution that was FITTED to
        # the data, drawn over the histogram of what was actually SAMPLED.
        # The bars are drawn as a density (bar height / bin width), so the PDF
        # must be put on the same scale to be comparable.
        if self._overlay and self._fit is not None and hi > lo:
            try:
                bin_w = (hi - lo) / bins
                total = int(counts.sum()) or 1
                # Peak of the sampled density, in the same units as pdf()
                dens_max = (counts.max() / total) / bin_w if bin_w > 0 else 1.0
                xs_c = np.linspace(lo, hi, 240)
                pdf = self._fit.dist.pdf(xs_c, *self._fit.params)
                pdf = np.nan_to_num(pdf, nan=0.0, posinf=0.0, neginf=0.0)
                pdf = np.clip(pdf, 0.0, None)
                if np.any(pdf > 0) and dens_max > 0:
                    # Bars are drawn at (v / vals.max()) of the plot height, and
                    # vals.max() corresponds to dens_max in density units. So the
                    # same mapping applied to the PDF puts both on one scale.
                    pts = []
                    for xv, pv in zip(xs_c, pdf):
                        yv = (pv / dens_max) * plot_h
                        yv = min(yv, plot_h)   # do not escape into the header
                        pts.extend([_x(float(xv)), (H - PAD) - yv])
                    if len(pts) >= 4:
                        self.create_line(*pts, fill=RED, width=2, smooth=True)
                    self.create_text(
                        W - PAD, 6,
                        text=f"Fitted: {self._fit.dist_name}",
                        fill=RED, font=FSL, anchor="ne")
            except Exception:
                pass  # a pathological fit must never break the chart
        def _f(v): return f"{v:.3e}" if (abs(v)<1e-2 or abs(v)>1e5) and v!=0 else f"{v:.4g}"
        self.create_text(PAD,H-16,text=_f(lo),fill=MUTED,font=FSL,anchor="w")
        self.create_text(W-PAD,H-16,text=_f(hi),fill=MUTED,font=FSL,anchor="e")
        # The mean label hangs just below the top of its own dashed line, so it
        # never fights the title or the delimiter percentages for space.
        self.create_text(mx,top+3,text=f"mean={_f(mean)}",fill=AMBER,font=FSL,anchor="n")
        if self._title:
            self.create_text(W//2,4,text=self._title,fill=WHITE,font=FS,anchor="n")

    def _draw_scurve(self, arr, W, H):
        """Cumulative distribution (S-curve): P(X <= x) on the y-axis."""
        PAD_L=44; PAD_R=20; PAD_B=36; PAD_T=24
        xs = np.sort(arr)
        ys = np.linspace(0, 1, len(xs))
        lo=float(xs[0]); hi=float(xs[-1])
        def _x(v): return PAD_L+(v-lo)/(hi-lo)*(W-PAD_L-PAD_R) if hi!=lo else PAD_L
        def _y(p): return (H-PAD_B)-p*(H-PAD_B-PAD_T)
        self._plot = (PAD_L, PAD_R, lo, hi, W)
        # Gridlines + y labels at 0/25/50/75/100%
        for p in (0,0.25,0.5,0.75,1.0):
            yy=_y(p)
            self.create_line(PAD_L,yy,W-PAD_R,yy,fill=BORDER,dash=(2,3))
            self.create_text(PAD_L-6,yy,text=f"{int(p*100)}%",fill=MUTED,font=FSL,anchor="e")
        # The S-curve itself — sample down for performance
        step=max(1,len(xs)//600)
        pts=[]
        for i in range(0,len(xs),step):
            pts.append(_x(float(xs[i]))); pts.append(_y(float(ys[i])))
        pts.append(_x(hi)); pts.append(_y(1.0))
        if len(pts)>=4:
            self.create_line(*pts,fill=self._color,width=2,smooth=True)
        # P50 / P80 markers with drop lines — hidden while delimiters are on,
        # so the user's own markers are not competing with fixed ones.
        if not self._delims_on:
            for pct,col,lab in [(50,TEAL,"P50"),(80,PURPLE,"P80"),(95,AMBER,"P95")]:
                v=float(np.percentile(arr,pct)); xx=_x(v); yy=_y(pct/100)
                self.create_line(xx,_y(0),xx,yy,fill=col,dash=(3,2))
                self.create_line(PAD_L,yy,xx,yy,fill=col,dash=(3,2))
                self.create_oval(xx-3,yy-3,xx+3,yy+3,fill=col,outline="")
                self.create_text(xx,yy-8,text=lab,fill=col,font=FSL,anchor="s")
        else:
            self._draw_delims(arr, W, H, PAD_L, PAD_R, PAD_T, H-PAD_B)
        def _f(v): return f"{v:.3e}" if (abs(v)<1e-2 or abs(v)>1e5) and v!=0 else f"{v:.4g}"
        self.create_text(PAD_L,H-16,text=_f(lo),fill=MUTED,font=FSL,anchor="w")
        self.create_text(W-PAD_R,H-16,text=_f(hi),fill=MUTED,font=FSL,anchor="e")
        ttl=(self._title+"  —  S-Curve") if self._title else "S-Curve (cumulative)"
        self.create_text(W//2,12,text=ttl,fill=WHITE,font=FS,anchor="n")

# ── Tornado Chart 
class TornadoChart(tk.Canvas):
    def __init__(self,master,**kw):
        super().__init__(master,bg=CARD,highlightthickness=0,**kw)
        self._data=None; self._title="Sensitivity"
        _bind_debounced_redraw(self, self._draw)
    def load(self,tornado,title="Sensitivity"):
        self._data=tornado; self._title=title; self._draw()
    def _draw(self):
        self.delete("all")
        W=self.winfo_width(); H=self.winfo_height()
        if W<40 or H<40:
            self.config(bg=CARD); return
        if not self._data:
            self.create_text(W//2,H//2,text="Run simulation",fill=MUTED,font=FSL); return
        items=list(self._data.items())[:12]
        n=len(items); LPAD=130; RPAD=24; TPAD=30
        BH=max(14,min(26,(H-TPAD-10)//(n+1))); GAP=4
        self.create_text(W//2,12,text=self._title,fill=WHITE,font=FS,anchor="n")
        zx=LPAD+(W-LPAD-RPAD)//2
        self.create_line(zx,TPAD,zx,H-10,fill=BORDER,width=1,dash=(3,3))
        maxr=max(abs(r) for _,r in items) if items else 1
        half=(W-LPAD-RPAD)/2
        for i,(name,r) in enumerate(items):
            y=TPAD+i*(BH+GAP); bw=abs(r)/maxr*half if maxr>0 else 0
            col=GREEN if r>=0 else RED
            if r>=0: self.create_rectangle(zx,y,zx+bw,y+BH,fill=col,outline="")
            else:    self.create_rectangle(zx-bw,y,zx,y+BH,fill=col,outline="")
            self.create_text(LPAD-6,y+BH//2,text=name[:18],fill=WHITE,font=FSL,anchor="e")
            # Place the value label just past the bar's end. If that position
            # would collide with the name column (i.e. the bar is so long the
            # label lands left of LPAD), draw the label INSIDE the bar end in
            # white instead, so it never overlaps the variable name.
            txt=f"{r:+.3f}"
            if r>=0:
                lx=zx+bw+4
                if lx > W-RPAD-2:          # would spill off the right edge
                    self.create_text(zx+bw-4,y+BH//2,text=txt,fill=WHITE,
                                     font=FSL,anchor="e")
                else:
                    self.create_text(lx,y+BH//2,text=txt,fill=col,
                                     font=FSL,anchor="w")
            else:
                lx=zx-bw-4
                if lx < LPAD+2:            # would collide with the name column
                    self.create_text(zx-bw+4,y+BH//2,text=txt,fill=WHITE,
                                     font=FSL,anchor="w")
                else:
                    self.create_text(lx,y+BH//2,text=txt,fill=col,
                                     font=FSL,anchor="e")

# ── Results Panel 

# ═══════════════════════════════════════════════════════════════════════════════
#  TIME SERIES  —  data import, exploration, ARIMA/ETS modelling, forecasting
#  and Monte Carlo bridge (forecast unProRisk → InputDef)
# ═══════════════════════════════════════════════════════════════════════════════

# ── Tiny canvas line-chart used inside the TS tab ────────────────────────────
class TSCanvas(tk.Canvas):
    """Lightweight multi-series canvas chart (no matplotlib dependency)."""
    def __init__(self, master, height=180, **kw):
        super().__init__(master, bg=CARD, bd=0, highlightthickness=1,
                         highlightbackground=BORDER, height=height, **kw)
        self._series = []   # list of (values, color, label, style)
        self._title  = ""
        self._xlabel = ""
        self._ylabel = ""
        self._x_labels = []   # optional x-axis tick labels
        _bind_debounced_redraw(self, self._draw)

    def clear(self):
        self._series = []; self._title = ""; self._x_labels = []
        self.delete("all")

    def set_meta(self, title="", xlabel="", ylabel="", x_labels=None):
        self._title  = title
        self._xlabel = xlabel
        self._ylabel = ylabel
        self._x_labels = x_labels or []

    def add_series(self, values, color=TEAL, label="", style="line",
                   fill=False, dash=None):
        """style: 'line' | 'bar' | 'scatter'"""
        self._series.append(dict(values=values, color=color, label=label,
                                  style=style, fill=fill, dash=dash or ()))
        self._draw()

    def _draw(self):
        self.delete("all")
        W = self.winfo_width(); H = self.winfo_height()
        if W < 20 or H < 20:
            self.config(bg=CARD); return
        if not self._series: return

        PAD_L=52; PAD_R=20; PAD_T=28; PAD_B=36

        # Gather all y-values (band series store (lo,hi) tuples — flatten them)
        all_y = []
        for s in self._series:
            for v in s["values"]:
                if v is None:
                    continue
                if isinstance(v, (list, tuple)):
                    all_y.extend(float(u) for u in v if u is not None
                                 and np.isfinite(float(u)))
                elif np.isfinite(float(v)):
                    all_y.append(float(v))
        if not all_y: return
        y_min, y_max = min(all_y), max(all_y)
        if y_min == y_max: y_min -= 1; y_max += 1
        y_rng = y_max - y_min

        max_n = max(len(s["values"]) for s in self._series)

        def px(i): return PAD_L + i/(max_n-1)*(W-PAD_L-PAD_R) if max_n>1 else W//2
        def py(v): return PAD_T + (1-(v-y_min)/y_rng)*(H-PAD_T-PAD_B)

        # Grid lines
        for frac in [0, 0.25, 0.5, 0.75, 1.0]:
            yv = y_min + frac*y_rng; yp = py(yv)
            self.create_line(PAD_L, yp, W-PAD_R, yp, fill=BORDER, width=1)
            label = f"{yv:.3g}"
            self.create_text(PAD_L-4, yp, text=label, fill=MUTED, font=FSL, anchor="e")

        # Axes
        self.create_line(PAD_L, PAD_T, PAD_L, H-PAD_B, fill=BORDER, width=1)
        self.create_line(PAD_L, H-PAD_B, W-PAD_R, H-PAD_B, fill=BORDER, width=1)

        # Title
        if self._title:
            self.create_text(PAD_L+(W-PAD_L-PAD_R)//2, 8, text=self._title,
                             fill=WHITE, font=FSL, anchor="n")

        # X labels (sparse)
        if self._x_labels and max_n > 1:
            step = max(1, len(self._x_labels)//6)
            for i in range(0, len(self._x_labels), step):
                xp = px(i)
                self.create_text(xp, H-PAD_B+4, text=str(self._x_labels[i]),
                                 fill=MUTED, font=FSL, anchor="n")

        # Confidence band (series with fill=True drawn first)
        for s in self._series:
            if not s["fill"] or len(s["values"]) < 2: continue
            pts = []
            n = len(s["values"])
            # Expect values to be (lo, hi) tuples for band
            for i, v in enumerate(s["values"]):
                if isinstance(v, (list, tuple)) and len(v) == 2:
                    pts.append((px(i), py(v[1])))
            for i, v in enumerate(reversed(s["values"])):
                if isinstance(v, (list, tuple)) and len(v) == 2:
                    pts.append((px(n-1-i), py(v[0])))
            if len(pts) >= 3:
                flat = [c for p in pts for c in p]
                self.create_polygon(flat, fill=s["color"], outline="",
                                    stipple="gray25")

        # ── Decimation ────────────────────────────────────────────────────
        # Canvas item count must stay bounded no matter how long the series
        # is: more than ~2 points per pixel of plot width is invisible but
        # makes resizes and redraws crawl. Keep min+max per bucket so peaks
        # and troughs survive the thinning.
        plot_w  = max(1, W - PAD_L - PAD_R)
        max_pts = max(50, plot_w * 2)

        def _decimate(idx_vals):
            """idx_vals: list of (i, float v). Returns thinned list, order kept."""
            n_iv = len(idx_vals)
            if n_iv <= max_pts:
                return idx_vals
            n_buckets = max_pts // 2
            bucket = max(1, n_iv // n_buckets)
            out = []
            for b in range(0, n_iv, bucket):
                chunk = idx_vals[b:b+bucket]
                lo = min(chunk, key=lambda t: t[1])
                hi = max(chunk, key=lambda t: t[1])
                pair = sorted({lo, hi}, key=lambda t: t[0])
                out.extend(pair)
            return out

        # Series lines / bars / scatter
        for s in self._series:
            if s["fill"]: continue   # already drawn as band
            vals = s["values"]
            n    = len(vals)
            col  = s["color"]
            finite = [(i, float(v)) for i, v in enumerate(vals)
                      if v is not None and not isinstance(v, (list, tuple))
                      and np.isfinite(float(v))]
            if s["style"] == "bar":
                if n == 0 or not finite: continue
                if n > plot_w // 3:
                    # Too many bars to render individually — a line through
                    # the bar tops conveys the same information.
                    pts = [(px(i), py(v)) for i, v in _decimate(finite)]
                    if len(pts) >= 2:
                        flat = [c for p in pts for c in p]
                        self.create_line(*flat, fill=col, width=1)
                    continue
                bw = max(2, (W-PAD_L-PAD_R)//n - 2)
                ybase = py(y_min)
                for i, v in finite:
                    xp = px(i); yp_ = py(v)
                    self.create_rectangle(xp-bw//2, yp_, xp+bw//2, ybase,
                                         fill=col, outline="", stipple="gray50")
            elif s["style"] == "scatter":
                for i, v in _decimate(finite):
                    xp = px(i); yp_ = py(v)
                    self.create_oval(xp-3, yp_-3, xp+3, yp_+3,
                                     fill=col, outline="")
            else:  # line
                pts = [(px(i), py(v)) for i, v in _decimate(finite)]
                if len(pts) >= 2:
                    flat = [c for p in pts for c in p]
                    self.create_line(*flat, fill=col, width=2,
                                     smooth=True, dash=s["dash"])

        # Legend
        lx = PAD_L + 6; ly = PAD_T + 4
        for s in [s for s in self._series if s["label"]]:
            self.create_line(lx, ly+4, lx+16, ly+4, fill=s["color"], width=2)
            self.create_text(lx+20, ly, text=s["label"],
                             fill=s["color"], font=FSL, anchor="nw")
            ly += 14


# ── TimeSeriesDef 
class TimeSeriesDef:
    """Holds a loaded time series + fitted model + forecast state."""
    def __init__(self, name=""):
        self.name       = name
        self.var_name   = name          # used in output formulas
        self.unit       = ""
        self.raw_dates  = []            # list of str/datetime
        self.raw_values = []            # list of float
        self.file_path  = ""
        self.col_date   = ""
        self.col_value  = ""
        self.freq       = "M"           # M / Q / A / D / W
        # Model settings
        self.model_type = "ARIMA"       # ARIMA | ETS | Trend
        self.arima_p    = 1
        self.arima_d    = 1
        self.arima_q    = 1
        self.arima_P    = 0
        self.arima_D    = 0
        self.arima_Q    = 0
        self.arima_s    = 12
        self.ets_trend  = "add"         # add | mul | None
        self.ets_season = "add"         # add | mul | None
        self.ets_s      = 12
        self.horizon    = 12            # steps ahead to forecast
        self.ci         = 0.90         # confidence interval level
        # Results (populated after fit)
        self.fitted_values  = []
        self.forecast_mean  = []
        self.forecast_lo    = []
        self.forecast_hi    = []
        self.model_summary  = ""
        self.aic            = None
        self.rmse           = None
        # MC bridge
        self.mc_dist_name   = None      # best-fit dist name for MC
        self.mc_dist_params = None      # params
        self.mc_inp         = None      # InputDef added to _inputs


# ── TimeSeriesDialog — load data + configure model 
class TimeSeriesDialog(tk.Toplevel):
    def __init__(self, master, tsdef=None, on_save=None):
        super().__init__(master)
        self.title("Time Series — Load & Configure")
        try: _set_app_icon(self)
        except Exception: pass
        self.configure(bg=PANEL)
        self.geometry("820x620")
        self.resizable(True, True)
        self.grab_set()
        self._ts   = tsdef or TimeSeriesDef()
        self._on_save = on_save
        self._df   = None      # loaded dataframe
        self._build()
        if self._ts.raw_values:
            self._restore()
        self.wait_window()

    # ── UI 
    def _build(self):
        top = tk.Frame(self, bg=PANEL, padx=14, pady=10)
        top.pack(fill="both", expand=True)

        # ── Row 0: name + unit 
        r0 = tk.Frame(top, bg=PANEL); r0.pack(fill="x", pady=(0,6))
        _lbl(r0, "Variable name:").pack(side="left")
        self._ne = _entry(r0, 18, self._ts.name, fg=AMBER)
        self._ne.pack(side="left", padx=(4,16))
        _lbl(r0, "Unit:").pack(side="left")
        self._ue = _entry(r0, 10, self._ts.unit)
        self._ue.pack(side="left", padx=4)

        # ── File loader 
        fbox = tk.Frame(top, bg=CARD, highlightbackground=BORDER,
                         highlightthickness=1, padx=8, pady=8)
        fbox.pack(fill="x", pady=(0,8))
        _lbl(fbox, "Data source", fg=WHITE, font=FS).pack(anchor="w", pady=(0,4))

        fr = tk.Frame(fbox, bg=CARD); fr.pack(fill="x")
        self._fv = tk.StringVar(value=self._ts.file_path)
        tk.Entry(fr, textvariable=self._fv, width=42, bg=INPUT_BG, fg=TEAL,
                 relief="flat", font=FSL, bd=2).pack(side="left", padx=(0,6))
        Btn(fr, "Browse…", sm=True, cmd=self._browse).pack(side="left")

        cr = tk.Frame(fbox, bg=CARD); cr.pack(fill="x", pady=(6,0))
        _lbl(cr, "Date column:").pack(side="left")
        self._dcv = tk.StringVar(value=self._ts.col_date)
        self._dc_cb = _combo(cr, self._dcv, [], width=16)
        self._dc_cb.pack(side="left", padx=(4,16))
        _lbl(cr, "Value column:").pack(side="left")
        self._vcv = tk.StringVar(value=self._ts.col_value)
        self._vc_cb = _combo(cr, self._vcv, [], width=16)
        self._vc_cb.pack(side="left", padx=(4,16))
        # When value column changes, auto-update the variable name if empty.
        # Bind BOTH the StringVar trace (fires on programmatic set in _on_load_done)
        # AND <<ComboboxSelected>> (fires when user manually picks from dropdown).
        self._vcv.trace("w", self._on_value_col_changed)
        self._vc_cb.bind("<<ComboboxSelected>>", self._on_value_col_changed)
        _lbl(cr, "Frequency:").pack(side="left")
        self._fqv = tk.StringVar(value=self._ts.freq)
        _combo(cr, self._fqv, ["D","W","M","Q","A"], width=5).pack(side="left", padx=4)
        self._load_btn = Btn(cr, "Load", sm=True, cmd=self._load_data, accent=True)
        self._load_btn.pack(side="left", padx=(12,0))
        self._load_running = False

        # ── Preview chart 
        _lbl(top, "Data preview:", fg=MUTED, font=FSL).pack(anchor="w", pady=(0,2))
        self._preview = TSCanvas(top, height=140)
        self._preview.pack(fill="x", pady=(0,8))
        self._prev_lbl = _lbl(top, "", fg=MUTED, font=FSL)
        self._prev_lbl.pack(anchor="w")

        # ── Model config 
        mbox = tk.Frame(top, bg=CARD, highlightbackground=BORDER,
                         highlightthickness=1, padx=8, pady=8)
        mbox.pack(fill="x", pady=(0,8))
        _lbl(mbox, "Model", fg=WHITE, font=FS).pack(anchor="w", pady=(0,6))

        mr = tk.Frame(mbox, bg=CARD); mr.pack(fill="x")
        _lbl(mr, "Type:").pack(side="left")
        self._mt = tk.StringVar(value=self._ts.model_type)
        mt_cb = _combo(mr, self._mt, ["ARIMA","ETS","Trend+Season"], width=14)
        mt_cb.pack(side="left", padx=(4,16))
        mt_cb.bind("<<ComboboxSelected>>", lambda _: self._toggle_model_params())

        _lbl(mr, "Horizon:").pack(side="left")
        self._hv = _entry(mr, 5, str(self._ts.horizon)); self._hv.pack(side="left", padx=(4,16))
        _lbl(mr, f"CI ({int(self._ts.ci*100)}%):").pack(side="left")
        self._civ = _entry(mr, 5, str(int(self._ts.ci*100))); self._civ.pack(side="left", padx=4)

        # ARIMA params
        self._arima_f = tk.Frame(mbox, bg=CARD); self._arima_f.pack(fill="x", pady=(6,0))
        _lbl(self._arima_f, "ARIMA (p,d,q):").pack(side="left")
        self._ap = _entry(self._arima_f, 3, str(self._ts.arima_p)); self._ap.pack(side="left", padx=3)
        self._ad = _entry(self._arima_f, 3, str(self._ts.arima_d)); self._ad.pack(side="left", padx=3)
        self._aq = _entry(self._arima_f, 3, str(self._ts.arima_q)); self._aq.pack(side="left", padx=3)
        _lbl(self._arima_f, "  Seasonal (P,D,Q,s):").pack(side="left")
        self._aP = _entry(self._arima_f, 3, str(self._ts.arima_P)); self._aP.pack(side="left", padx=3)
        self._aD = _entry(self._arima_f, 3, str(self._ts.arima_D)); self._aD.pack(side="left", padx=3)
        self._aQ = _entry(self._arima_f, 3, str(self._ts.arima_Q)); self._aQ.pack(side="left", padx=3)
        self._as = _entry(self._arima_f, 3, str(self._ts.arima_s)); self._as.pack(side="left", padx=3)

        # ETS params
        self._ets_f = tk.Frame(mbox, bg=CARD); self._ets_f.pack(fill="x", pady=(6,0))
        _lbl(self._ets_f, "ETS trend:").pack(side="left")
        self._ett = tk.StringVar(value=self._ts.ets_trend or "None")
        _combo(self._ets_f, self._ett, ["add","mul","None"], width=7).pack(side="left", padx=(4,16))
        _lbl(self._ets_f, "Seasonal:").pack(side="left")
        self._ets = tk.StringVar(value=self._ts.ets_season or "None")
        _combo(self._ets_f, self._ets, ["add","mul","None"], width=7).pack(side="left", padx=(4,16))
        _lbl(self._ets_f, "Period s:").pack(side="left")
        self._ess = _entry(self._ets_f, 4, str(self._ts.ets_s)); self._ess.pack(side="left", padx=4)

        self._toggle_model_params()

        # ── Buttons 
        bot = tk.Frame(top, bg=PANEL); bot.pack(fill="x", pady=(6,0))
        self._status_lbl = _lbl(bot, "", fg=GREEN, font=FSL); self._status_lbl.pack(side="left")
        self._fit_btn = Btn(bot, "Fit & Forecast", cmd=self._fit, accent=True)
        self._fit_btn.pack(side="right", padx=(6,0))
        self._fit_running = False
        Btn(bot, "Cancel", cmd=self.destroy).pack(side="right")

    def _toggle_model_params(self):
        mt = self._mt.get()
        if mt == "ARIMA":
            self._arima_f.pack(fill="x", pady=(6,0))
            self._ets_f.pack_forget()
        elif mt == "ETS":
            self._ets_f.pack(fill="x", pady=(6,0))
            self._arima_f.pack_forget()
        else:
            self._arima_f.pack_forget()
            self._ets_f.pack_forget()

    # ── Data loading 
    def _browse(self):
        p = filedialog.askopenfilename(
            title="Select data file",
            filetypes=[("CSV/Excel","*.csv *.xlsx *.xls"),("All","*.*")])
        if p:
            self._fv.set(p)
            self._load_data()

    def _load_data(self):
        path = self._fv.get().strip()
        if not path or not os.path.exists(path):
            self._status("File not found", err=True); return
        # Disable Load button and show spinner — reading large files can be slow
        self._load_btn.config(state="disabled", text="Loading…")
        self._status("⏳  Loading file — please wait…")
        self.update_idletasks()
        self._load_running = True
        self._load_q = queue.Queue()
        self._load_spin()

        def _worker():
            # Tkinter calls are forbidden in this thread (Windows crash) —
            # post the result to a queue read by the main thread.
            try:
                if path.endswith((".xlsx", ".xls")):
                    df = pd.read_excel(path)
                else:
                    df = pd.read_csv(path)
                self._load_q.put(("ok", df))
            except Exception as e:
                self._load_q.put(("err", str(e)))

        threading.Thread(target=_worker, daemon=True).start()
        self._poll_load()

    def _poll_load(self):
        """Main-thread poll loop for the file-read worker."""
        try:
            status, payload = self._load_q.get_nowait()
        except queue.Empty:
            if self._load_running:
                self.after(120, self._poll_load)
            return
        if status == "ok":
            self._on_load_done(payload)
        else:
            self._on_load_err(payload)

    def _load_spin(self, dots=0):
        if not self._load_running:
            return
        frames = ["○●●●", "●○●●", "●●○●", "●●●○"]
        self._status(f"{frames[dots % 4]}  Reading file…")
        self.after(250, lambda: self._load_spin(dots + 1))

    def _on_load_done(self, df):
        self._load_running = False
        self._load_btn.config(state="normal", text="Load")
        self._df = df
        cols = list(df.columns)
        self._dc_cb["values"] = cols
        self._vc_cb["values"] = cols
        # Auto-detect date & numeric columns
        date_cols = [c for c in cols
                     if (not pd.api.types.is_numeric_dtype(df[c]))
                     or "date" in str(c).lower() or "time" in str(c).lower()]
        num_cols  = [c for c in cols if pd.api.types.is_numeric_dtype(df[c])]
        if date_cols and not self._dcv.get():
            self._dcv.set(date_cols[0])
        if num_cols and not self._vcv.get():
            self._vcv.set(num_cols[-1])
        self._preview_data()
        self._status(f"✔  Loaded {len(df):,} rows × {len(cols)} columns")

    def _on_load_err(self, msg):
        self._load_running = False
        self._load_btn.config(state="normal", text="Load")
        self._status(f"Load error: {msg}", err=True)

    def _preview_data(self):
        if self._df is None: return
        dc = self._dcv.get(); vc = self._vcv.get()
        if not vc or vc not in self._df.columns: return
        try:
            vals = pd.to_numeric(self._df[vc], errors="coerce").dropna().tolist()
            dates = (self._df[dc].astype(str).tolist()[:len(vals)]
                     if dc and dc in self._df.columns else [])
            self._preview.clear()
            self._preview.set_meta(title=vc, x_labels=[d[:7] for d in dates])
            self._preview.add_series(vals, color=TEAL, label=vc)
            n = len(vals)
            mu = np.mean(vals); sd = np.std(vals)
            self._prev_lbl.config(
                text=f"n={n}   mean={mu:.4g}   std={sd:.4g}   "
                     f"min={min(vals):.4g}   max={max(vals):.4g}",
                fg=MUTED)
        except Exception as e:
            self._status(f"Preview error: {e}", err=True)

    def _on_value_col_changed(self, *args):
        """Auto-populate variable name from selected value column name.

        Fills when the name is empty, a generic TS placeholder, or a value this
        method previously auto-filled — so changing the column updates the name.
        A name the user typed by hand is never overwritten.
        """
        col_name = self._vcv.get()
        if not col_name:
            return
        current_name = self._ne.var.get().strip()
        last_auto = getattr(self, "_last_autofill_name", "")
        is_default = (not current_name or
                      (current_name.upper().startswith("TS") and
                       current_name[2:].isdigit()) or
                      current_name == last_auto)
        if is_default:
            safe_name = _sanitize_var_name(col_name)
            if safe_name:
                self._ne.var.set(safe_name)
                self._last_autofill_name = safe_name

    # ── Model fitting 
    def _fit(self):
        if self._df is None and not self._ts.raw_values:
            self._status("Load data first", err=True); return
        # Check statsmodels is available before starting
        try:
            import statsmodels  # noqa
        except ImportError:
            self._status(
                "statsmodels not installed. Run:  pip install statsmodels",
                err=True)
            return
        try:
            self._collect_settings()
        except Exception as e:
            self._status(f"Settings error: {e}", err=True); return

        # Disable button and show spinner so UI stays responsive
        self._fit_btn.config(state="disabled", text="Fitting…")
        self._status("Fitting model — please wait…")
        self.update_idletasks()
        self._fit_running = True
        self._fit_q = queue.Queue()

        def _worker():
            # NOTE: never touch Tkinter from this thread — on Windows that
            # crashes with "main thread is not in main loop". Results are
            # posted to a queue polled by the main thread instead.
            try:
                self._run_fit()
                self._fit_q.put(("ok", None))
            except Exception as e:
                tb = traceback.format_exc()
                print(tb, file=sys.stderr, flush=True)
                self._fit_q.put(("err", str(e)))

        threading.Thread(target=_worker, daemon=True).start()
        self._fit_spin()    # animated status dots (main thread)
        self._poll_fit()    # main-thread poller for worker result

    def _poll_fit(self):
        """Main-thread poll loop — receives the worker result safely."""
        try:
            status, payload = self._fit_q.get_nowait()
        except queue.Empty:
            if self._fit_running:
                self.after(120, self._poll_fit)
            return
        if status == "ok":
            self._on_fit_done()
        else:
            self._on_fit_err(payload)

    def _fit_spin(self, dots=0):
        """Animate the status label while fitting runs."""
        if not self._fit_running:
            return
        self._status("Fitting model" + "." * (dots % 4 + 1))
        self.after(400, lambda: self._fit_spin(dots + 1))

    def _on_fit_done(self):
        self._fit_running = False
        try:
            self._fit_btn.config(state="normal", text="Fit & Forecast")
        except Exception:
            pass
        self._on_save(self._ts)
        try:
            self.destroy()
        except Exception:
            pass

    def _on_fit_err(self, msg):
        self._fit_running = False
        try:
            self._fit_btn.config(state="normal", text="Fit & Forecast")
            self._status(f"Fit error: {msg}", err=True)
        except Exception:
            pass

    def _collect_settings(self):
        ts = self._ts
        _nm = self._ne.var.get().strip() or ts.name
        _ok, _reason = _validate_var_name(_nm)
        if not _ok:
            raise ValueError(f"Variable name '{_nm}': {_reason}")
        ts.name     = _nm
        ts.var_name = ts.name
        ts.unit     = self._ue.var.get().strip()
        ts.model_type = self._mt.get()
        ts.horizon    = int(self._hv.var.get() or 12)
        ci_pct        = float(self._civ.var.get() or 90)
        ts.ci         = ci_pct / 100
        ts.freq       = self._fqv.get()
        ts.file_path  = self._fv.get().strip()
        if self._df is not None:
            dc = self._dcv.get(); vc = self._vcv.get()
            ts.col_date  = dc; ts.col_value = vc
            series = pd.to_numeric(self._df[vc], errors="coerce").dropna()
            ts.raw_values = series.tolist()
            ts.raw_dates  = (self._df[dc].astype(str).tolist()[:len(ts.raw_values)]
                             if dc and dc in self._df.columns else [])
        # ARIMA
        ts.arima_p = int(self._ap.var.get() or 1)
        ts.arima_d = int(self._ad.var.get() or 1)
        ts.arima_q = int(self._aq.var.get() or 1)
        ts.arima_P = int(self._aP.var.get() or 0)
        ts.arima_D = int(self._aD.var.get() or 0)
        ts.arima_Q = int(self._aQ.var.get() or 0)
        ts.arima_s = int(self._as.var.get() or 12)
        # ETS
        ts.ets_trend  = None if self._ett.get()=="None" else self._ett.get()
        ts.ets_season = None if self._ets.get()=="None" else self._ets.get()
        ts.ets_s      = int(self._ess.var.get() or 12)

    def _run_fit(self):
        ts = self._ts
        vals = np.array(ts.raw_values, dtype=float)
        vals = vals[np.isfinite(vals)]
        alpha = 1 - ts.ci

        # ── Pre-flight checks — clear messages instead of cryptic statsmodels errors
        if len(vals) < 5:
            raise ValueError(
                f"Only {len(vals)} usable data points found. "
                "At least 5 are required — check that the Value column "
                "contains numbers, not text or blanks.")
        if ts.model_type == "ETS" and ts.ets_season and len(vals) < 2 * ts.ets_s:
            raise ValueError(
                f"ETS with seasonal period s={ts.ets_s} needs at least "
                f"{2*ts.ets_s} data points (two full cycles); you have {len(vals)}. "
                "Either load more data, reduce Period s, or set Seasonal to None.")
        if ts.model_type == "ETS" and (
                ts.ets_trend == "mul" or ts.ets_season == "mul") and np.any(vals <= 0):
            raise ValueError(
                "Multiplicative ETS components require strictly positive data, "
                "but your series contains zero or negative values. "
                "Use additive ('add') trend/seasonal instead.")
        if ts.model_type == "ARIMA" and ts.arima_s > 1 and \
                (ts.arima_P or ts.arima_D or ts.arima_Q) and len(vals) < 2 * ts.arima_s:
            raise ValueError(
                f"Seasonal ARIMA with s={ts.arima_s} needs at least "
                f"{2*ts.arima_s} data points; you have {len(vals)}. "
                "Load more data or set the seasonal terms (P,D,Q) to 0.")

        if ts.model_type == "ARIMA":
            from statsmodels.tsa.statespace.sarimax import SARIMAX
            seasonal = ((ts.arima_P, ts.arima_D, ts.arima_Q, ts.arima_s)
                        if ts.arima_s > 1 else None)
            model = SARIMAX(vals,
                            order=(ts.arima_p, ts.arima_d, ts.arima_q),
                            seasonal_order=seasonal,
                            enforce_stationarity=False,
                            enforce_invertibility=False)
            result = model.fit(disp=False)
            ts.fitted_values = result.fittedvalues.tolist()
            fc = result.get_forecast(steps=ts.horizon)
            ts.forecast_mean = fc.predicted_mean.tolist()
            ci_df = fc.conf_int(alpha=alpha)
            ci_arr = np.asarray(ci_df)   # works whether DataFrame or ndarray
            ts.forecast_lo   = ci_arr[:,0].tolist()
            ts.forecast_hi   = ci_arr[:,1].tolist()
            ts.aic           = result.aic
            ts.model_summary = str(result.summary())

        elif ts.model_type == "ETS":
            from statsmodels.tsa.holtwinters import ExponentialSmoothing
            model = ExponentialSmoothing(
                vals,
                trend=ts.ets_trend,
                seasonal=ts.ets_season,
                seasonal_periods=ts.ets_s if ts.ets_season else None)
            result = model.fit(optimized=True)
            ts.fitted_values = result.fittedvalues.tolist()
            fc_vals = result.forecast(ts.horizon)
            ts.forecast_mean = fc_vals.tolist()
            # Bootstrap CI for ETS
            resid = vals - np.array(ts.fitted_values[:len(vals)])
            resid = resid[np.isfinite(resid)]
            z = float(np.percentile(np.abs(resid), (0.5 + ts.ci / 2) * 100))
            ts.forecast_lo = [m - z for m in ts.forecast_mean]
            ts.forecast_hi = [m + z for m in ts.forecast_mean]
            ts.aic         = result.aic
            ts.model_summary = f"ETS({ts.ets_trend},{ts.ets_season},{ts.ets_s})\nAIC={result.aic:.4f}"

        else:  # Trend+Season (linear regression decomposition)
            n = len(vals)
            t = np.arange(n)
            X = np.column_stack([np.ones(n), t,
                                 np.sin(2*np.pi*t/12), np.cos(2*np.pi*t/12)])
            coef, *_ = np.linalg.lstsq(X, vals, rcond=None)
            ts.fitted_values = (X @ coef).tolist()
            t_fc = np.arange(n, n + ts.horizon)
            X_fc = np.column_stack([np.ones(ts.horizon), t_fc,
                                    np.sin(2*np.pi*t_fc/12),
                                    np.cos(2*np.pi*t_fc/12)])
            fc_vals = (X_fc @ coef).tolist()
            ts.forecast_mean = fc_vals
            resid = vals - np.array(ts.fitted_values[:n])
            resid = resid[np.isfinite(resid)]
            z = float(np.percentile(np.abs(resid), (0.5 + ts.ci / 2) * 100))
            ts.forecast_lo = [m - z for m in fc_vals]
            ts.forecast_hi = [m + z for m in fc_vals]
            ts.aic = None
            ts.model_summary = f"Trend+Seasonal (sin/cos, period=12)\ncoef={np.round(coef,4)}"

        # RMSE
        fv = np.array(ts.fitted_values[:len(vals)])
        valid = np.isfinite(fv)
        ts.rmse = float(np.sqrt(np.mean((vals[valid]-fv[valid])**2))) if valid.any() else None

        # MC bridge — fit a distribution to forecast values (uncertainty over horizon)
        fc_arr = np.array(ts.forecast_mean)
        lo_arr = np.array(ts.forecast_lo)
        hi_arr = np.array(ts.forecast_hi)
        # Use the CI half-width to back-calculate a per-step std dev
        half_width = (hi_arr - lo_arr) / 2
        z_norm = float(stats.norm.ppf(0.5 + ts.ci / 2))
        if z_norm < 0.01: z_norm = 1.645
        samples = []
        rng = np.random.default_rng(42)
        for mu_i, hw_i in zip(fc_arr, half_width):
            sd_i = hw_i / z_norm if z_norm > 0 else 1
            samples.extend(rng.normal(mu_i, max(sd_i, 1e-9), 80).tolist())
        samples = np.array(samples)
        # Fit best distribution to samples
        best_dist, best_params = "Normal", [float(np.mean(samples)), float(np.std(samples))]
        try:
            fits = fit_distribution(samples)   # returns top-N list ranked by AIC
            if fits:
                best        = fits[0]
                best_dist   = best.dist_name
                best_params = list(best.params)
        except Exception:
            pass   # keep the Normal fallback
        ts.mc_dist_name   = best_dist
        ts.mc_dist_params = best_params

    def _status(self, msg, err=False):
        self._status_lbl.config(text=msg, fg=RED if err else GREEN)

    def _restore(self):
        """Re-populate UI from existing tsdef when editing."""
        if self._ts.raw_values:
            vals = self._ts.raw_values
            dates = self._ts.raw_dates
            self._preview.clear()
            self._preview.set_meta(title=self._ts.col_value,
                                   x_labels=[d[:7] for d in dates])
            self._preview.add_series(vals, color=TEAL)
            mu = np.mean(vals); sd = np.std(vals)
            self._prev_lbl.config(
                text=f"n={len(vals)}  mean={mu:.4g}  std={sd:.4g}",
                fg=MUTED)


# ── TimeSeriesRow (left panel) 
class TimeSeriesRow(tk.Frame):
    def __init__(self, master, app, tsdef):
        super().__init__(master, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        self._app = app; self.ts = tsdef; self._build()

    def _build(self):
        tk.Frame(self, bg=GREEN, width=4).pack(side="left", fill="y")
        body = tk.Frame(self, bg=CARD); body.pack(side="left", fill="x", expand=True, padx=8, pady=4)
        r1 = tk.Frame(body, bg=CARD); r1.pack(fill="x")
        self._nl = tk.Label(r1, text=self.ts.name, bg=SEL, fg=GREEN,
                            font=("Courier New", 10, "bold"), padx=8, pady=2)
        self._nl.pack(side="left")
        tk.Label(r1, text="TS", bg=CARD, fg=MUTED, font=FSL, padx=4).pack(side="left")
        self._info = tk.Label(r1, text=self._info_txt(), bg=CARD, fg=MUTED, font=FSL)
        self._info.pack(side="left", padx=4)
        Btn(r1, "✎", cmd=self._edit, sm=True).pack(side="right", padx=(3,0))
        Btn(r1, "✕", cmd=self._del, sm=True, danger=True).pack(side="right", padx=2)
        r2 = tk.Frame(body, bg=CARD); r2.pack(fill="x", pady=(2,0))
        self._diag = tk.Label(r2, text=self._diag_txt(), bg=CARD, fg=MUTED, font=FSL, anchor="w")
        self._diag.pack(fill="x")

    def _info_txt(self):
        ts = self.ts
        n  = len(ts.raw_values)
        return f"n={n}  {ts.model_type}  horizon={ts.horizon}" if n else "no data"

    def _diag_txt(self):
        ts = self.ts
        parts = []
        if ts.aic  is not None: parts.append(f"AIC={ts.aic:.4f}")
        if ts.rmse is not None: parts.append(f"RMSE={ts.rmse:.4g}")
        if ts.mc_dist_name:     parts.append(f"MC~{ts.mc_dist_name}")
        return "  ".join(parts)

    def refresh(self):
        self._nl.config(text=self.ts.name)
        self._info.config(text=self._info_txt())
        self._diag.config(text=self._diag_txt())

    def _edit(self):
        TimeSeriesDialog(self._app, self.ts,
                         on_save=lambda _: (self.refresh(),
                                            self._app._ts_on_saved(self.ts)))
    def _del(self):
        self._app._del_ts(self)


# ── Time Series Results Tab (inside ResultsPanel) 
class TimeSeriesTab(tk.Frame):
    def __init__(self, master):
        super().__init__(master, bg=CARD)
        self._ts_list = []   # list of TimeSeriesDef
        self._build()

    def _build(self):
        # Selector
        top = tk.Frame(self, bg=CARD, padx=10, pady=8); top.pack(fill="x")
        _lbl(top, "Series:", fg=MUTED).pack(side="left")
        self._sv = tk.StringVar()
        self._scb = _combo(top, self._sv, [], width=24)
        self._scb.pack(side="left", padx=8)
        self._scb.bind("<<ComboboxSelected>>", lambda _: self._refresh())

        # Sub-notebook: Raw | Fitted | Forecast | Diagnostics
        nb = ttk.Notebook(self, style="P.TNotebook")
        nb.pack(fill="both", expand=True, padx=6, pady=(0,6))
        self._tab_raw  = tk.Frame(nb, bg=CARD)
        self._tab_fit  = tk.Frame(nb, bg=CARD)
        self._tab_fc   = tk.Frame(nb, bg=CARD)
        self._tab_diag = tk.Frame(nb, bg=CARD)
        nb.add(self._tab_raw,  text="Raw Data")
        nb.add(self._tab_fit,  text="Fitted")
        nb.add(self._tab_fc,   text="Forecast")
        nb.add(self._tab_diag, text="Diagnostics")

        # ── Raw 
        _lbl(self._tab_raw, "Observed series", fg=MUTED, font=FSL).pack(anchor="w", padx=8, pady=(6,2))
        self._c_raw = TSCanvas(self._tab_raw, height=200)
        self._c_raw.pack(fill="x", padx=8, pady=(0,6))
        self._raw_stats = _lbl(self._tab_raw, "", fg=MUTED, font=FSL)
        self._raw_stats.pack(anchor="w", padx=8)

        # ── Fitted 
        _lbl(self._tab_fit, "Observed vs fitted", fg=MUTED, font=FSL).pack(anchor="w", padx=8, pady=(6,2))
        self._c_fit = TSCanvas(self._tab_fit, height=200)
        self._c_fit.pack(fill="x", padx=8, pady=(0,6))
        _lbl(self._tab_fit, "Residuals", fg=MUTED, font=FSL).pack(anchor="w", padx=8, pady=(4,2))
        self._c_resid = TSCanvas(self._tab_fit, height=120)
        self._c_resid.pack(fill="x", padx=8)

        # ── Forecast 
        _lbl(self._tab_fc, "Forecast with confidence interval", fg=MUTED, font=FSL).pack(anchor="w", padx=8, pady=(6,2))
        self._c_fc = TSCanvas(self._tab_fc, height=240)
        self._c_fc.pack(fill="x", padx=8, pady=(0,6))
        self._fc_stats = _lbl(self._tab_fc, "", fg=MUTED, font=FSL)
        self._fc_stats.pack(anchor="w", padx=8)
        _lbl(self._tab_fc, "MC bridge distribution:", fg=MUTED, font=FSL).pack(anchor="w", padx=8, pady=(8,2))
        self._mc_info = _lbl(self._tab_fc, "", fg=GREEN, font=FSL)
        self._mc_info.pack(anchor="w", padx=8)

        # ── Diagnostics 
        diag_scroll = tk.Frame(self._tab_diag, bg=CARD)
        diag_scroll.pack(fill="both", expand=True)
        self._diag_txt = tk.Text(diag_scroll, bg=PANEL, fg=WHITE, font=FM,
                                  relief="flat", wrap="none", state="disabled",
                                  height=20)
        dsb = ttk.Scrollbar(diag_scroll, orient="vertical",
                             command=self._diag_txt.yview)
        dsbh = ttk.Scrollbar(diag_scroll, orient="horizontal",
                              command=self._diag_txt.xview)
        self._diag_txt.configure(yscrollcommand=dsb.set, xscrollcommand=dsbh.set)
        dsb.pack(side="right", fill="y"); dsbh.pack(side="bottom", fill="x")
        self._diag_txt.pack(fill="both", expand=True)

        self._placeholder = _lbl(self, "No time series fitted yet. Add one from the left panel.",
                                  fg=MUTED)
        self._placeholder.place(relx=0.5, rely=0.5, anchor="center")

    def load_series(self, ts_list):
        self._ts_list = ts_list
        names = [t.name for t in ts_list]
        self._scb["values"] = names
        if names:
            self._sv.set(names[0])
            self._placeholder.place_forget()
            self._refresh()
        else:
            self._placeholder.place(relx=0.5, rely=0.5, anchor="center")

    def _current(self):
        name = self._sv.get()
        for t in self._ts_list:
            if t.name == name: return t
        return self._ts_list[0] if self._ts_list else None

    def _refresh(self):
        ts = self._current()
        if not ts or not ts.raw_values: return

        vals   = ts.raw_values
        dates  = [d[:7] for d in ts.raw_dates] if ts.raw_dates else list(range(len(vals)))
        fitted = ts.fitted_values
        fc     = ts.forecast_mean
        lo     = ts.forecast_lo
        hi     = ts.forecast_hi

        # ── Raw 
        self._c_raw.clear()
        self._c_raw.set_meta(title=f"{ts.name} — Observed", x_labels=dates)
        self._c_raw.add_series(vals, color=TEAL, label="Observed")
        n = len(vals)
        self._raw_stats.config(
            text=f"n={n}  mean={np.mean(vals):.4g}  std={np.std(vals):.4g}  "
                 f"min={min(vals):.4g}  max={max(vals):.4g}")

        # ── Fitted 
        self._c_fit.clear()
        self._c_fit.set_meta(title="Observed vs Fitted", x_labels=dates)
        self._c_fit.add_series(vals, color=TEAL, label="Observed")
        if fitted:
            fv_trim = fitted[:len(vals)]
            self._c_fit.add_series(fv_trim, color=AMBER, label="Fitted")
            resid = [v - f for v, f in zip(vals, fv_trim) if f is not None]
            self._c_resid.clear()
            self._c_resid.set_meta(title="Residuals")
            self._c_resid.add_series(resid, color=RED, label="Residuals", style="bar")

        # ── Forecast 
        self._c_fc.clear()
        # Combine history tail + forecast
        tail_n = min(24, len(vals))
        tail   = vals[-tail_n:]
        all_y  = tail + fc
        total  = len(all_y)
        self._c_fc.set_meta(title=f"Forecast ({ts.horizon} steps, {int(ts.ci*100)}% CI)")
        self._c_fc.add_series(tail + fc, color=TEAL, label="Series+Forecast")
        # Draw CI as dashed bounds
        if lo and hi:
            self._c_fc.add_series([None]*tail_n + lo, color=BORDER, label="", dash=(4,3))
            self._c_fc.add_series([None]*tail_n + hi, color=BORDER, label="", dash=(4,3))
        # Divider at history/forecast boundary drawn via scatter dot
        self._c_fc.add_series([None]*(tail_n-1) + [vals[-1]] + [None]*len(fc),
                               color=AMBER, label="", style="scatter")

        if fc:
            self._fc_stats.config(
                text=f"Horizon={ts.horizon}  "
                     f"Mean forecast={np.mean(fc):.4g}  "
                     f"Range=[{min(lo):.4g}, {max(hi):.4g}]" if lo and hi else "")
        if ts.mc_dist_name:
            params_str = ", ".join(f"{p:.4g}" for p in (ts.mc_dist_params or []))
            self._mc_info.config(
                text=f"Forecast uncertainty fitted as:  {ts.mc_dist_name}({params_str})\n"
                     f"→ Available as input '{ts.name}' in output formulas")

        # ── Diagnostics 
        self._diag_txt.config(state="normal")
        self._diag_txt.delete("1.0","end")
        diag = []
        diag.append(f"═══ {ts.name} ═══")
        diag.append(f"Model : {ts.model_type}")
        diag.append(f"n     : {len(vals)}")
        if ts.aic  is not None: diag.append(f"AIC   : {ts.aic:.4f}")
        if ts.rmse is not None: diag.append(f"RMSE  : {ts.rmse:.6g}")
        diag.append("")
        if ts.model_summary:
            diag.append(ts.model_summary)
        self._diag_txt.insert("end", "\n".join(diag))
        self._diag_txt.config(state="disabled")

class ResultsPanel(tk.Frame):
    def __init__(self,master,app=None):
        super().__init__(master,bg=BG)
        self._app=app          # reference to ProRiskApp for callbacks
        self._result=None; self._outs=[]; self._inps=[]
        self._build()

    def _build(self):
        # ── Progress section (hidden until simulation runs) 
        self._prog_frame=tk.Frame(self,bg=BG)
        # Don't pack yet — only shown during/after run

        prog_inner=tk.Frame(self._prog_frame,bg=TEAL2,pady=6)
        prog_inner.pack(fill="x")
        prog_row=tk.Frame(prog_inner,bg=TEAL2); prog_row.pack(fill="x",padx=12,pady=(0,2))
        self._prog_lbl=tk.Label(prog_row,text="Running simulation…",
                                 bg=TEAL2,fg="#FFFFFF",font=FS,anchor="w")
        self._prog_lbl.pack(side="left")
        self._prog_pct=tk.Label(prog_row,text="0%",
                                 bg=TEAL2,fg="#FFFFFF",font=FS,anchor="e")
        self._prog_pct.pack(side="right")
        # Canvas-drawn percentage bar (no ttk needed, pure colour)
        self._prog_canvas=tk.Canvas(prog_inner,bg="#004070",
                                     height=8,highlightthickness=0)
        self._prog_canvas.pack(fill="x",padx=12,pady=(0,4))
        self._prog_canvas.bind("<Configure>",lambda _:self._draw_prog_bar())
        self._prog_pct_val=0

        # ── Output selector 
        top=tk.Frame(self,bg=BG); top.pack(fill="x",padx=10,pady=(8,3))
        _lbl(top,"Output:",fg=MUTED).pack(side="left")
        self._ov=tk.StringVar()
        self._ocb=_combo(top,self._ov,[],width=24); self._ocb.pack(side="left",padx=8)
        self._ocb.bind("<<ComboboxSelected>>",lambda _:self._refresh())

        nb=ttk.Notebook(self,style="P.TNotebook"); nb.pack(fill="both",expand=True,padx=8,pady=3)
        self._nb=nb
        self._ts=tk.Frame(nb,bg=CARD)
        self._th=tk.Frame(nb,bg=CARD)
        self._tt=tk.Frame(nb,bg=CARD)
        self._td=tk.Frame(nb,bg=CARD)
        self._tf=tk.Frame(nb,bg=CARD)
        self._ti=tk.Frame(nb,bg=CARD)
        self._tsc=tk.Frame(nb,bg=CARD)
        self._tst=tk.Frame(nb,bg=CARD)
        self._tcv=tk.Frame(nb,bg=CARD)
        nb.add(self._ts,text="Statistics")
        nb.add(self._th,text="Distribution")
        nb.add(self._tt,text="Tornado")
        nb.add(self._td,text="All Inputs")
        nb.add(self._tf,text="Fit Results")
        nb.add(self._ti,text="Input Viewer")
        nb.add(self._tsc,text="Scenarios")
        nb.add(self._tst,text="Stress Test")
        self._tts=TimeSeriesTab(nb)
        nb.add(self._tcv,text="Convergence")
        nb.add(self._tts,text="Time Series")
        self._build_stats(); self._build_hist()
        self._build_tornado(); self._build_detail()
        self._build_fit_tab()
        self._build_input_viewer()
        self._build_scenarios_tab()
        self._build_stress_tab()
        self._build_convergence_tab()

    def _build_stats(self):
        p=self._ts
        cards=tk.Frame(p,bg=CARD); cards.pack(fill="x",padx=10,pady=(10,6))
        for i in range(6): cards.columnconfigure(i,weight=1)
        def _card(col,lbl,col_):
            f=tk.Frame(cards,bg=PANEL,highlightbackground=BORDER,highlightthickness=1)
            f.grid(row=0,column=col,padx=3,sticky="ew")
            vl=tk.Label(f,text="-",bg=PANEL,fg=col_,font=FST); vl.pack(pady=(8,2))
            tk.Label(f,text=lbl,bg=PANEL,fg=MUTED,font=FSL).pack(pady=(0,8))
            return vl
        self._cm  =_card(0,"Mean",WHITE)
        self._cp50=_card(1,"Median (P50)",TEAL)
        self._cp5 =_card(2,"P5",MUTED)
        self._cp95=_card(3,"P95",AMBER)
        self._cmod=_card(4,"Mode",PURPLE)
        self._csd =_card(5,"Std Dev",MUTED)
        _shdr(p,"Percentile Table")
        tf=tk.Frame(p,bg=CARD); tf.pack(fill="x",padx=10)
        cols=("Percentile","Value")
        self._pt=ttk.Treeview(tf,columns=cols,show="headings",style="P.Treeview",height=11)
        self._pt.heading("Percentile",text="Percentile"); self._pt.column("Percentile",width=180,anchor="center")
        self._pt.heading("Value",text="Value");           self._pt.column("Value",width=220,anchor="center")
        self._pt.pack(fill="x")
        self._pt.tag_configure("e",background="#EEF4FF")
        self._pt.tag_configure("o",background="#FFFFFF")

    def _build_fit_tab(self):
        p=self._tf
        _lbl(p,
             "Best-fit distribution selected by lowest AIC from 20 candidate families.\n"
             "KS p-value > 0.05 indicates an acceptable fit.",
             fg=MUTED,font=FSL).pack(anchor="w",padx=12,pady=(8,4))

        # Distribution fit table
        fit_cols=("Output","Unit","Best Fit",
                  "Param 1","Val 1","Param 2","Val 2","Param 3","Val 3",
                  "AIC","BIC","KS Stat","KS p-val","N Valid")
        fit_w=[130,60,120,72,92,72,92,72,92,82,82,72,72,72]
        fo=tk.Frame(p,bg=CARD,highlightbackground=BORDER,highlightthickness=1)
        fo.pack(fill="both",expand=True,padx=10,pady=(0,6))
        self._oft=ttk.Treeview(fo,columns=fit_cols,show="headings",style="P.Treeview")
        for col,w in zip(fit_cols,fit_w):
            self._oft.heading(col,text=col)
            self._oft.column(col,width=w,anchor="center",minwidth=50)
        self._oft.column("Output",anchor="w"); self._oft.column("Best Fit",anchor="w")
        fv=ttk.Scrollbar(fo,orient="vertical",command=self._oft.yview)
        fh=ttk.Scrollbar(fo,orient="horizontal",command=self._oft.xview)
        self._oft.configure(yscrollcommand=fv.set,xscrollcommand=fh.set)
        fv.pack(side="right",fill="y"); fh.pack(side="bottom",fill="x")
        self._oft.pack(fill="both",expand=True)
        self._oft.tag_configure("e",background="#EEF4FF")
        self._oft.tag_configure("o",background="#FFFFFF")

        # Empirical statistics table
        _lbl(p,"Empirical statistics from simulation samples:",
             fg=MUTED,font=FSL).pack(anchor="w",padx=12,pady=(4,4))
        emp_cols=("Output","Min","P5","P10","P25","P50","P75","P90","P95","P99.9",
                  "Max","Mean","Mode","Std Dev")
        eo=tk.Frame(p,bg=CARD,highlightbackground=BORDER,highlightthickness=1)
        eo.pack(fill="both",expand=True,padx=10,pady=(0,10))
        self._oet=ttk.Treeview(eo,columns=emp_cols,show="headings",style="P.Treeview")
        for col in emp_cols:
            self._oet.heading(col,text=col)
            self._oet.column(col,width=130 if col=="Output" else 88,
                             anchor="center",minwidth=60)
        self._oet.column("Output",anchor="w")
        ev=ttk.Scrollbar(eo,orient="vertical",command=self._oet.yview)
        eh=ttk.Scrollbar(eo,orient="horizontal",command=self._oet.xview)
        self._oet.configure(yscrollcommand=ev.set,xscrollcommand=eh.set)
        ev.pack(side="right",fill="y"); eh.pack(side="bottom",fill="x")
        self._oet.pack(fill="both",expand=True)
        self._oet.tag_configure("e",background="#EEF4FF")
        self._oet.tag_configure("o",background="#FFFFFF")

    def _build_hist(self):
        # Toggle row: Distribution (histogram) vs S-Curve (cumulative).
        # Styled as a segmented control so both options are always visible,
        # with the active one clearly highlighted.
        bar = tk.Frame(self._th, bg=CARD); bar.pack(fill="x", padx=10, pady=(8,0))
        tk.Label(bar, text="View:", bg=CARD, fg=MUTED, font=FSL).pack(side="left")
        self._hist_mode = tk.StringVar(value="dist")

        seg = tk.Frame(bar, bg=BORDER, highlightbackground=BORDER,
                       highlightthickness=1); seg.pack(side="left", padx=(8,0))

        def _mk(label, mode):
            b = tk.Label(seg, text=label, font=("Helvetica",9,"bold"),
                         padx=14, pady=4, cursor="hand2")
            b.pack(side="left", padx=0)
            b.bind("<Button-1>", lambda e, m=mode: _set(m))
            return b

        def _set(mode):
            self._hist_mode.set(mode)
            self._hist.set_mode(mode)
            # The y-axis toggle only means something for the histogram. An
            # S-curve's y-axis is already a cumulative probability.
            if mode == "scurve":
                yfrm.pack_forget()
            else:
                yfrm.pack(side="left", padx=(14,0))
            _restyle()

        def _restyle():
            active = self._hist_mode.get()
            for b, m in [(b_dist,"dist"), (b_scv,"scurve")]:
                if m == active:
                    b.config(bg=TEAL2, fg="#FFFFFF")
                else:
                    b.config(bg=PANEL, fg=WHITE)

        b_dist = _mk("Distribution", "dist")
        b_scv  = _mk("S-Curve",      "scurve")

        # Y-axis: raw counts vs relative frequency. Counts depend on how many
        # iterations you ran, so "13,000" tells the reader nothing. Relative
        # frequency reads directly as "5% of outcomes fell in this bin", which
        # is what belongs in a report.
        yfrm = tk.Frame(bar, bg=CARD)
        yfrm.pack(side="left", padx=(14,0))
        self._yaxis_rel = tk.BooleanVar(value=False)

        def _set_yaxis():
            self._hist.set_yaxis("relfreq" if self._yaxis_rel.get() else "count")

        tk.Checkbutton(
            yfrm, text="Relative frequency (%)", variable=self._yaxis_rel,
            command=_set_yaxis, bg=CARD, fg=WHITE, selectcolor=PANEL,
            activebackground=CARD, activeforeground=WHITE,
            font=FSL, bd=0, highlightthickness=0, cursor="hand2",
            takefocus=0,   # no dotted focus ring after clicking
        ).pack(side="left")

        # Delimiters: two draggable markers that split the chart into
        # left tail / central band / right tail and report the probability in
        # each. Lets a reader answer "what is the chance we exceed X?" by
        # dragging, rather than typing a number and reading back a percentage.
        self._delims_on = tk.BooleanVar(value=False)

        def _set_delims():
            self._hist.set_delimiters(self._delims_on.get())

        tk.Checkbutton(
            bar, text="Delimiters", variable=self._delims_on,
            command=_set_delims, bg=CARD, fg=WHITE, selectcolor=PANEL,
            activebackground=CARD, activeforeground=WHITE,
            font=FSL, bd=0, highlightthickness=0, cursor="hand2",
            takefocus=0,   # no dotted focus ring after clicking
        ).pack(side="left", padx=(12,0))

        # Export: copy to clipboard, or save as a publication-quality image.
        # Researchers put these charts straight into papers and reports, so
        # both actions render a clean 300 DPI figure (white background),
        # watermarked with the licensed user's name, organisation and date.
        Btn(bar, "Copy image", cmd=lambda: self._export_chart(to_clipboard=True),
            sm=True).pack(side="right", padx=(6,0))
        Btn(bar, "Save image", cmd=lambda: self._export_chart(to_clipboard=False),
            sm=True).pack(side="right")

        # Hover feedback that doesn't clobber the active state
        def _hover(b, m, on):
            if self._hist_mode.get() == m:
                return  # active button keeps its highlight
            b.config(bg=SEL if on else PANEL)
        for b, m in [(b_dist,"dist"), (b_scv,"scurve")]:
            b.bind("<Enter>", lambda e, bb=b, mm=m: _hover(bb, mm, True))
            b.bind("<Leave>", lambda e, bb=b, mm=m: _hover(bb, mm, False))

        self._hist=Histogram(self._th,height=320)
        self._hist.pack(fill="both",expand=True,padx=10,pady=10)
        _restyle()

    def _build_tornado(self):
        p=self._tt
        tbar=tk.Frame(p,bg=CARD); tbar.pack(fill="x",padx=10,pady=(8,2))
        _lbl(tbar,"Spearman rank correlation - longer bar = more influence on output.",
             fg=MUTED).pack(side="left")
        Btn(tbar,"Copy image",cmd=lambda:self._export_tornado_chart(to_clipboard=True),
            sm=True).pack(side="right",padx=(6,0))
        Btn(tbar,"Save image",cmd=lambda:self._export_tornado_chart(to_clipboard=False),
            sm=True).pack(side="right")
        self._torn=TornadoChart(p)
        self._torn.pack(fill="both",expand=True,padx=10,pady=(0,10))

    def _build_detail(self):
        p=self._td
        cols=("Input","Source","Distribution","Mean","P5","P50","P95","Std Dev")
        self._dt=ttk.Treeview(p,columns=cols,show="headings",style="P.Treeview")
        wids=[130,80,140,110,110,110,110,110]
        for c,w in zip(cols,wids):
            self._dt.heading(c,text=c); self._dt.column(c,width=w,anchor="center")
        self._dt.column("Input",anchor="w"); self._dt.column("Distribution",anchor="w")
        vsb=ttk.Scrollbar(p,orient="vertical",command=self._dt.yview)
        hsb=ttk.Scrollbar(p,orient="horizontal",command=self._dt.xview)
        self._dt.configure(yscrollcommand=vsb.set,xscrollcommand=hsb.set)
        vsb.pack(side="right",fill="y"); hsb.pack(side="bottom",fill="x")
        self._dt.pack(fill="both",expand=True,padx=6,pady=6)
        self._dt.tag_configure("e",background="#EEF4FF"); self._dt.tag_configure("o",background="#FFFFFF")

    def _build_input_viewer(self):
        """Tab showing distribution histogram + stats for each input variable."""
        p=self._ti

        # ── Input selector (fixed, outside scroll) 
        sel_row=tk.Frame(p,bg=CARD); sel_row.pack(fill="x",padx=12,pady=(10,4))
        _lbl(sel_row,"Input variable:",fg=MUTED).pack(side="left")
        self._iv_var=tk.StringVar()
        self._iv_cb=_combo(sel_row,self._iv_var,[],width=26)
        self._iv_cb.pack(side="left",padx=8)
        self._iv_cb.bind("<<ComboboxSelected>>",lambda _:self._refresh_input_viewer())
        self._iv_badge=tk.Label(sel_row,text="",bg=CARD,fg=MUTED,font=FSL)
        self._iv_badge.pack(side="left",padx=4)

        # ── Scrollable body (stat cards + histogram + percentile table) 
        iv_outer=tk.Frame(p,bg=CARD); iv_outer.pack(fill="both",expand=True)
        iv_vsb=ttk.Scrollbar(iv_outer,orient="vertical"); iv_vsb.pack(side="right",fill="y")
        iv_canvas=tk.Canvas(iv_outer,bg=CARD,bd=0,highlightthickness=0,
                            yscrollcommand=iv_vsb.set)
        iv_canvas.pack(side="left",fill="both",expand=True)
        iv_vsb.config(command=iv_canvas.yview)
        scroll_f=tk.Frame(iv_canvas,bg=CARD)
        _wid=iv_canvas.create_window((0,0),window=scroll_f,anchor="nw")
        scroll_f.bind("<Configure>",lambda e:iv_canvas.configure(
            scrollregion=iv_canvas.bbox("all")))
        iv_canvas.bind("<Configure>",lambda e:iv_canvas.itemconfig(_wid,width=e.width))
        # Route mousewheel to this canvas when hovering over it
        def _iv_scroll(e):
            if str(e.widget).startswith(str(iv_canvas)) or e.widget is iv_canvas or                str(e.widget).startswith(str(scroll_f)):
                if e.num==4: iv_canvas.yview_scroll(-1,"units")
                elif e.num==5: iv_canvas.yview_scroll(1,"units")
                else:
                    _st = -e.delta/120.0
                    iv_canvas.yview_scroll(int(_st) if abs(_st)>=1 else (-1 if e.delta>0 else 1),"units")
        # Bind to the canvas and its scroll frame directly (not bind_all), so this
        # never disturbs the main window's global scroll handler.
        for _w in (iv_canvas, scroll_f):
            _w.bind("<MouseWheel>", _iv_scroll)
            _w.bind("<Button-4>", _iv_scroll)
            _w.bind("<Button-5>", _iv_scroll)

        # Stat cards
        icards=tk.Frame(scroll_f,bg=CARD); icards.pack(fill="x",padx=12,pady=(8,6))
        for i in range(4): icards.columnconfigure(i,weight=1)
        def _icard(col,lbl,col_):
            f=tk.Frame(icards,bg=PANEL,highlightbackground=BORDER,highlightthickness=1)
            f.grid(row=0,column=col,padx=3,sticky="ew")
            vl=tk.Label(f,text="-",bg=PANEL,fg=col_,font=("Helvetica",14,"bold"))
            vl.pack(pady=(8,2))
            tk.Label(f,text=lbl,bg=PANEL,fg=MUTED,font=FSL).pack(pady=(0,8))
            return vl
        self._icard_mean=_icard(0,"Mean",WHITE)
        self._icard_p50 =_icard(1,"Median",TEAL)
        self._icard_sd  =_icard(2,"Std Dev",MUTED)
        self._icard_mode=_icard(3,"Mode",PURPLE)

        # Histogram
        ivhrow=tk.Frame(scroll_f,bg=CARD)
        ivhrow.pack(fill="x",padx=12,pady=(4,2))
        _lbl(ivhrow,"Sample distribution:",fg=MUTED,font=FSL).pack(side="left")
        Btn(ivhrow,"Copy image",cmd=lambda:self._export_input_chart(to_clipboard=True),
            sm=True).pack(side="right",padx=(6,0))
        Btn(ivhrow,"Save image",cmd=lambda:self._export_input_chart(to_clipboard=False),
            sm=True).pack(side="right")
        # Theoretical overlay toggle. Sits directly above the chart because it
        # changes what the chart shows: the fitted PDF drawn over the sampled
        # bars, so a user can SEE whether the fit actually matches the data.
        ovrow = tk.Frame(scroll_f, bg=CARD)
        ovrow.pack(fill="x", padx=12, pady=(4,0))
        self._iv_overlay = tk.BooleanVar(value=False)
        self._iv_ov_cb = tk.Checkbutton(
            ovrow, text="Show fitted distribution over sampled data",
            variable=self._iv_overlay,
            command=lambda: self._iv_hist.set_overlay(self._iv_overlay.get()),
            bg=CARD, fg=WHITE, selectcolor=PANEL,
            activebackground=CARD, activeforeground=WHITE,
            font=FSL, bd=0, highlightthickness=0, cursor="hand2",
            disabledforeground=MUTED, state="disabled",
            takefocus=0,   # no dotted focus ring after clicking
        )
        self._iv_ov_cb.pack(side="left")
        tk.Label(ovrow, text="(only for inputs fitted from data)",
                 bg=CARD, fg=MUTED, font=FSL).pack(side="left", padx=(8,0))

        self._iv_hist=Histogram(scroll_f,height=200)
        self._iv_hist.pack(fill="x",padx=12,pady=(0,8))

        # Percentile table (full height — no internal scrollbar needed since outer scrolls)
        _lbl(scroll_f,"Percentile table:",fg=MUTED,font=FSL).pack(anchor="w",padx=12,pady=(0,2))
        pt_outer=tk.Frame(scroll_f,bg=CARD,highlightbackground=BORDER,highlightthickness=1)
        pt_outer.pack(fill="x",padx=12,pady=(0,16))
        self._iv_pt=ttk.Treeview(pt_outer,columns=("Percentile","Value"),
                                   show="headings",style="P.Treeview",
                                   height=14)
        self._iv_pt.heading("Percentile",text="Percentile")
        self._iv_pt.heading("Value",text="Value")
        self._iv_pt.column("Percentile",width=180,anchor="center")
        self._iv_pt.column("Value",width=200,anchor="center")
        self._iv_pt.pack(fill="x")
        self._iv_pt.tag_configure("e",background="#EEF4FF")
        self._iv_pt.tag_configure("o",background="#FFFFFF")

    def _refresh_input_viewer(self):
        """Update Input Viewer tab for the selected input."""
        if not self._result: return
        name=self._iv_var.get()
        if not name: return

        # Find input def
        inp=next((i for i in self._inps if i.name==name),None)
        if inp is None: return

        # Badge
        src_colors={"constant":AMBER,"data":GREEN,"manual":PURPLE}
        src_lbl={"constant":"CONSTANT","data":"DATA FIT","manual":"MANUAL"}
        self._iv_badge.config(
            text=f"{src_lbl.get(inp.source,'?')}  ·  {inp.dist_name if inp.source!='constant' else str(inp.constant)}",
            fg=src_colors.get(inp.source,MUTED))

        s=self._result.input_stats.get(name,{})
        arr=self._result.inputs.get(name,None)

        def _fv(v):
            if v is None: return "-"
            try:
                import math; fv=float(v)
                if not math.isfinite(fv): return "-"
                return f"{fv:.4e}" if (abs(fv)<1e-2 or abs(fv)>1e4) and fv!=0 else f"{fv:.5g}"
            except: return "-"

        self._icard_mean.config(text=_fv(s.get("Mean")))
        self._icard_p50.config( text=_fv(s.get("P50")))
        self._icard_sd.config(  text=_fv(s.get("StdDev")))
        self._icard_mode.config( text=_fv(s.get("Mode")))

        if arr is not None and len(arr)>0:
            col=src_colors.get(inp.source,TEAL)
            # Pass the fit so the theoretical PDF can be overlaid on the sampled
            # histogram. Only data-fitted inputs have one.
            self._iv_hist.load(arr, color=col, title=name,
                               fit=getattr(inp, "fit", None))
            # The overlay checkbox is only meaningful when there IS a fit.
            if hasattr(self, "_iv_ov_cb"):
                if self._iv_hist.has_fit():
                    self._iv_ov_cb.config(state="normal")
                else:
                    self._iv_overlay.set(False)
                    self._iv_hist.set_overlay(False)
                    self._iv_ov_cb.config(state="disabled")
        else:
            self._iv_hist.load(None)

        for it in self._iv_pt.get_children(): self._iv_pt.delete(it)
        for i,(lbl,k) in enumerate([
            ("Minimum","Min"),("0.1%","P0_1"),("5%","P5"),("10%","P10"),
            ("25%","P25"),("50% Median","P50"),("75%","P75"),("90%","P90"),
            ("95%","P95"),("99.9%","P99_9"),("Maximum","Max"),
            ("Mean","Mean"),("Mode","Mode"),("Std Dev","StdDev"),
        ]):
            self._iv_pt.insert("","end",
                values=(lbl,_fv(s.get(k))),
                tags=("e" if i%2==0 else "o",))
        children=self._iv_pt.get_children()
        if children: self._iv_pt.see(children[0])

    def _build_stress_tab(self):
        """Stress Test tab — fix one input, see how outputs respond."""
        p = self._tst
        ctrl = tk.Frame(p, bg=CARD, padx=10, pady=8)
        ctrl.pack(fill="x", padx=10, pady=(8,4))
        ctrl.columnconfigure(1, weight=1)

        _lbl(ctrl,"Fix input:",fg=MUTED).grid(row=0,column=0,sticky="w",padx=(0,6))
        self._st_inp_var = tk.StringVar()
        self._st_inp_cb  = _combo(ctrl, self._st_inp_var, [], width=20)
        self._st_inp_cb.grid(row=0, column=1, sticky="ew", padx=(0,10))

        _lbl(ctrl,"Values (comma-separated):",fg=MUTED).grid(row=1,column=0,sticky="w",pady=(4,0))
        self._st_vals_e = _entry(ctrl, 30, "")
        self._st_vals_e.grid(row=1, column=1, sticky="ew", pady=(4,0))

        _lbl(ctrl,"(Leave blank to auto-generate 10 values across P5–P95 range)",
             fg=MUTED, font=FSL).grid(row=2,column=0,columnspan=2,sticky="w",pady=(2,0))

        self._st_run_btn = Btn(ctrl,"▶  Run Stress Test",
                                cmd=lambda: self._app._run_stress_test()
                                    if self._app else None,
                                sm=True, accent=True)
        self._st_run_btn.grid(row=3, column=0, columnspan=2, sticky="w", pady=(8,0))
        self._st_run_btn.config(state="disabled")

        # Results table
        _lbl(p,"Results — each column = one fixed value of the input:",
             fg=MUTED,font=FSL).pack(anchor="w",padx=12,pady=(8,2))

        st_outer = tk.Frame(p,bg=CARD,highlightbackground=BORDER,highlightthickness=1)
        st_outer.pack(fill="both",expand=True,padx=10,pady=(0,10))
        self._st_tree = ttk.Treeview(st_outer, show="headings", style="P.Treeview")
        st_vsb = ttk.Scrollbar(st_outer,orient="vertical",  command=self._st_tree.yview)
        st_hsb = ttk.Scrollbar(st_outer,orient="horizontal",command=self._st_tree.xview)
        self._st_tree.configure(yscrollcommand=st_vsb.set,xscrollcommand=st_hsb.set)
        st_vsb.pack(side="right",fill="y"); st_hsb.pack(side="bottom",fill="x")
        self._st_tree.pack(fill="both",expand=True)
        self._st_tree.tag_configure("e",background="#EEF4FF")
        self._st_tree.tag_configure("o",background="#FFFFFF")
        self._st_result = None

    def _build_convergence_tab(self):
        """Convergence tab — shows P5/P50/P95 stabilisation vs n_mc."""
        p = self._tcv
        ctrl = tk.Frame(p,bg=CARD,padx=10,pady=8)
        ctrl.pack(fill="x",padx=10,pady=(8,4))
        ctrl.columnconfigure(1,weight=1)

        _lbl(ctrl,"Stop when change <",fg=MUTED).grid(row=0,column=0,sticky="w",padx=(0,6))
        self._cv_tol_e = _entry(ctrl,5,"1.0")
        self._cv_tol_e.grid(row=0,column=1,sticky="w")
        _lbl(ctrl,"%",fg=MUTED).grid(row=0,column=2,sticky="w",padx=(2,12))

        _lbl(ctrl,"Safety cap:",fg=MUTED).grid(row=0,column=3,sticky="w",padx=(0,6))
        self._cv_cap_e = _entry(ctrl,9,"200000")
        self._cv_cap_e.grid(row=0,column=4,sticky="w")

        self._cv_run_btn = Btn(ctrl,"▶  Run Convergence Analysis",
                                cmd=lambda: self._app._run_convergence()
                                    if self._app else None,
                                sm=True, accent=True)
        self._cv_run_btn.grid(row=1,column=0,columnspan=5,sticky="w",pady=(8,0))
        self._cv_run_btn.config(state="disabled")

        # Verdict banner — filled in after the run
        self._cv_verdict = _lbl(p,"",fg=MUTED,font=FS)
        self._cv_verdict.pack(anchor="w",padx=12,pady=(8,0))

        _lbl(p,"Runs independently — you do NOT need to Run Simulation first. The "
               "sample size grows automatically until P5, Median and P95 stop moving; "
               "convergence is detected and the run stops itself. The safety cap only "
               "prevents runaway runs.",
             fg=MUTED,font=FSL).pack(anchor="w",padx=12,pady=(4,2))

        cv_outer = tk.Frame(p,bg=CARD,highlightbackground=BORDER,highlightthickness=1)
        cv_outer.pack(fill="both",expand=True,padx=10,pady=(0,10))
        self._cv_tree = ttk.Treeview(cv_outer,show="headings",style="P.Treeview")
        cv_vsb = ttk.Scrollbar(cv_outer,orient="vertical",  command=self._cv_tree.yview)
        cv_hsb = ttk.Scrollbar(cv_outer,orient="horizontal",command=self._cv_tree.xview)
        self._cv_tree.configure(yscrollcommand=cv_vsb.set,xscrollcommand=cv_hsb.set)
        cv_vsb.pack(side="right",fill="y"); cv_hsb.pack(side="bottom",fill="x")
        self._cv_tree.pack(fill="both",expand=True)
        self._cv_tree.tag_configure("e",background="#EEF4FF")
        self._cv_tree.tag_configure("o",background="#FFFFFF")

    def _build_scenarios_tab(self):
        p=self._tsc
        _lbl(p,"Run scenarios from the left panel, then view comparisons here.",
             fg=MUTED).pack(anchor="w",padx=10,pady=(8,4))

        # Output selector for scenarios
        sr=tk.Frame(p,bg=CARD); sr.pack(fill="x",padx=10,pady=(0,4))
        _lbl(sr,"Output:",fg=MUTED).pack(side="left")
        self._sc_out_var=tk.StringVar()
        self._sc_out_cb=_combo(sr,self._sc_out_var,[],width=22)
        self._sc_out_cb.pack(side="left",padx=8)
        self._sc_out_cb.bind("<<ComboboxSelected>>",lambda _:self._refresh_scenario_view())
        Btn(sr,"Copy image",cmd=lambda:self._export_scenario_chart(to_clipboard=True),
            sm=True).pack(side="right",padx=(6,0))
        Btn(sr,"Save image",cmd=lambda:self._export_scenario_chart(to_clipboard=False),
            sm=True).pack(side="right")

        self._sc_table_frame=tk.Frame(p,bg=CARD)
        self._sc_table_frame.pack(fill="both",expand=True,padx=10,pady=4)

        # Bar chart canvas
        self._sc_chart=ScenarioChart(p,height=180)
        self._sc_chart.pack(fill="x",padx=10,pady=(0,8))

        self._sc_data=None   # {output_name: {scenario_label: stat_dict}}

    def load_scenarios(self,sc_data,out_names):
        self._sc_data=sc_data
        self._sc_out_cb["values"]=out_names
        if out_names: self._sc_out_var.set(out_names[0])
        self._refresh_scenario_view()

    def _refresh_scenario_view(self):
        if not self._sc_data: return
        out=self._sc_out_var.get()
        if not out or out not in self._sc_data: return
        sc_stats=self._sc_data[out]   # {label: stat_dict}

        # Rebuild table
        for w in self._sc_table_frame.winfo_children():
            w.destroy()

        stat_keys=[("P5","P5"),("P50","Median"),("P95","P95"),
                   ("Mean","Mean"),("StdDev","Std Dev")]
        labels=list(sc_stats.keys())

        # Style
        style=ttk.Style()
        style.configure("SC.Treeview",
                        background=CARD,foreground=WHITE,
                        fieldbackground=CARD,rowheight=22,font=FB)
        style.configure("SC.Treeview.Heading",
                        background=TEAL2,foreground=WHITE,
                        font=("Helvetica",9,"bold"),relief="flat")
        style.map("SC.Treeview",
                  background=[("selected",SEL)],
                  foreground=[("selected",WHITE)])

        cols=("Statistic",)+tuple(labels)
        tree=ttk.Treeview(self._sc_table_frame,columns=cols,
                           show="headings",style="SC.Treeview",
                           height=len(stat_keys))
        tree.heading("Statistic",text="Statistic")
        tree.column("Statistic",width=120,anchor="w")
        for lbl in labels:
            tree.heading(lbl,text=lbl)
            tree.column(lbl,width=max(100,120//max(1,len(labels))),anchor="center")
        tree.tag_configure("e",background=CARD)
        tree.tag_configure("o",background=PANEL)

        def _f(v):
            if v is None or(isinstance(v,float) and not np.isfinite(v)): return "-"
            try:
                fv=float(v)
                return f"{fv:.4e}" if(abs(fv)<1e-3 or abs(fv)>1e5) and fv!=0 else f"{fv:.5g}"
            except: return str(v)

        for i,(sk,slbl) in enumerate(stat_keys):
            vals=(slbl,)+tuple(_f(sc_stats[lbl].get(sk)) for lbl in labels)
            tree.insert("","end",values=vals,tags=("e" if i%2==0 else "o",))

        hsb=ttk.Scrollbar(self._sc_table_frame,orient="horizontal",
                           command=tree.xview)
        tree.configure(xscrollcommand=hsb.set)
        hsb.pack(side="bottom",fill="x")
        tree.pack(fill="x")

        # Update bar chart
        self._sc_chart.load(sc_stats, out)

    def show_progress(self):
        """Make progress bar visible above output selector."""
        self._prog_frame.pack(fill="x",before=self.winfo_children()[1])
        self._set_progress(0,"Starting…")

    def hide_progress(self):
        """Hide progress bar."""
        self._prog_frame.pack_forget()

    def set_progress(self, pct: int, label: str = ""):
        """Thread-safe — call via after()."""
        self._set_progress(pct, label)

    def _set_progress(self, pct: int, label: str = ""):
        self._prog_pct_val = max(0, min(100, pct))
        self._prog_pct.config(text=f"{self._prog_pct_val}%")
        if label:
            self._prog_lbl.config(text=label)
        self._draw_prog_bar()

    def _draw_prog_bar(self):
        c = self._prog_canvas
        c.delete("all")
        W = c.winfo_width()
        H = c.winfo_height()
        if W < 2 or H < 2:
            return
        filled = int(W * self._prog_pct_val / 100)
        if filled > 0:
            c.create_rectangle(0, 0, filled, H, fill=TEAL, outline="")

    def begin_stream(self, outs, inps, n_mc):
        """
        Start a streaming run. Creates an empty SimResult that fills in as
        each output arrives via add_output(). The output selector starts empty
        and grows one entry at a time.
        """
        import ProRisk_engine as _eng
        self._outs=outs; self._inps=inps
        self._result=_eng.SimResult(
            outputs={}, inputs={}, output_stats={}, output_fits={},
            input_stats={}, tornado={}, n_mc=n_mc, n_valid={}, warnings=[])
        self._streamed_names=[]
        self._ocb["values"]=[]
        self._ov.set("")

    def add_output(self, name, partial):
        """Add one finished output to the in-progress result and show it."""
        if self._result is None:
            return
        self._result.outputs[name]      = partial["samples"]
        self._result.output_stats[name] = partial["stats"]
        self._result.output_fits[name]  = partial["fit"]
        self._result.tornado[name]      = partial["tornado"]
        self._result.n_valid[name]      = partial["n_valid"]
        if name not in self._streamed_names:
            self._streamed_names.append(name)
        self._ocb["values"]=list(self._streamed_names)
        # Auto-select and display the FIRST output the moment it lands, so the
        # user has something to read while the rest compute.
        if len(self._streamed_names)==1:
            self._ov.set(name)
            self._refresh()

    def finalize_stream(self, result, outs, inps):
        """Replace the partial result with the complete one once the run ends."""
        self.load(result, outs, inps)

    def load(self,result,outs,inps):
        self._result=result; self._outs=outs; self._inps=inps
        self._ocb["values"]=[o.name for o in outs]
        if outs: self._ov.set(outs[0].name)
        self._fill_detail(); self._fill_fit_tab(); self._refresh()
        # Populate input viewer selector
        inp_names=[i.name for i in inps]
        self._iv_cb["values"]=inp_names
        if inp_names:
            self._iv_var.set(inp_names[0])
            self._refresh_input_viewer()
        # Populate stress test input selector
        self._st_inp_cb["values"] = inp_names
        if inp_names: self._st_inp_var.set(inp_names[0])
        self._st_run_btn.config(state="normal")
        self._cv_run_btn.config(state="normal")

    def _fill_fit_tab(self):
        """Populate both tables on the Fit Results tab."""
        import math
        for it in self._oft.get_children(): self._oft.delete(it)
        for it in self._oet.get_children(): self._oet.delete(it)
        if not self._result: return

        def _fv(v):
            if v is None: return "-"
            try:
                fv=float(v)
                if not math.isfinite(fv): return "-"
                return f"{fv:.4e}" if (abs(fv)<1e-2 or abs(fv)>1e4) and fv!=0 else f"{fv:.5g}"
            except Exception: return str(v)

        fits_dict=getattr(self._result,"output_fits",{}) or {}

        for i,out in enumerate(self._outs):
            tag="e" if i%2==0 else "o"
            n_valid=self._result.n_valid.get(out.name,0)
            fit=fits_dict.get(out.name)
            if fit is None:
                self._oft.insert("","end",
                    values=(out.name,out.unit or "-","No fit",
                            "-","-","-","-","-","-",
                            "-","-","-","-",f"{n_valid:,}"),
                    tags=(tag,))
            else:
                pn=list(fit.param_names) if fit.param_names else []
                pv=list(fit.params)      if fit.params      else []
                def _pn(j,_pn=pn): return _pn[j] if j<len(_pn) else "-"
                def _pv(j,_pv=pv): return _fv(_pv[j]) if j<len(_pv) else "-"
                def _fs(attr):
                    try: return f"{float(getattr(fit,attr)):.4f}"
                    except: return "-"
                def _fks(attr):
                    try: return f"{float(getattr(fit,attr)):.4f}"
                    except: return "-"
                self._oft.insert("","end",values=(
                    out.name,out.unit or "-",fit.dist_name,
                    _pn(0),_pv(0),_pn(1),_pv(1),_pn(2),_pv(2),
                    _fs("aic"),_fs("bic"),_fks("ks_stat"),_fks("ks_pvalue"),
                    f"{n_valid:,}",
                ),tags=(tag,))

            s=self._result.output_stats.get(out.name,{})
            self._oet.insert("","end",values=(
                out.name,
                _fv(s.get("Min")),  _fv(s.get("P5")),
                _fv(s.get("P10")),  _fv(s.get("P25")),
                _fv(s.get("P50")),  _fv(s.get("P75")),
                _fv(s.get("P90")),  _fv(s.get("P95")),
                _fv(s.get("P99_9")),_fv(s.get("Max")),
                _fv(s.get("Mean")), _fv(s.get("Mode")),
                _fv(s.get("StdDev")),
            ),tags=(tag,))


    def _refresh(self):
        if not self._result: return
        name=self._ov.get()
        if not name: return
        s=self._result.output_stats.get(name,{})
        arr=self._result.outputs.get(name,np.array([]))
        def _f(v):
            if v is None or(isinstance(v,float) and not np.isfinite(v)): return "-"
            try:
                fv=float(v)
                return f"{fv:.4e}" if(abs(fv)<1e-3 or abs(fv)>1e5) and fv!=0 else f"{fv:.5g}"
            except: return str(v)
        self._cm.config(text=_f(s.get("Mean")))
        self._cp50.config(text=_f(s.get("P50")))
        self._cp5.config(text=_f(s.get("P5")))
        self._cp95.config(text=_f(s.get("P95")))
        self._cmod.config(text=_f(s.get("Mode")))
        self._csd.config(text=_f(s.get("StdDev")))
        for it in self._pt.get_children(): self._pt.delete(it)
        for i,(lbl,k) in enumerate([
            ("Minimum","Min"),("0.1%","P0_1"),("5%","P5"),("10%","P10"),
            ("25%","P25"),("50% Median","P50"),("75%","P75"),("90%","P90"),
            ("95%","P95"),("99.9%","P99_9"),("Maximum","Max"),
            ("Mean","Mean"),("Mode","Mode"),("Std Dev","StdDev"),
        ]):
            self._pt.insert("","end",values=(lbl,_f(s.get(k))),tags=("e" if i%2==0 else "o",))
        children=self._pt.get_children()
        if children: self._pt.see(children[0])
        self._hist.load(arr,color=TEAL,title=name)
        self._torn.load(self._result.tornado.get(name,{}),title=f"Sensitivity - {name}")

    def _export_profile(self) -> dict:
        """Load the signed-in user's profile for watermarking exported charts.

        Shared by every chart export so images carry consistent provenance
        (name, organisation, date). Failure is non-fatal — an unwatermarked
        chart is better than a failed export.
        """
        try:
            from license_client import get_user_profile
            return get_user_profile() or {}
        except Exception:
            return {}

    def _export_figure_common(self, build_fn, to_clipboard: bool,
                              default_name: str, suffix: str):
        """Shared save/clipboard plumbing for the non-distribution charts.

        `build_fn(path)` receives the chosen path (None => clipboard) and
        returns the exporter's (ok, msg). Centralising this keeps the tornado,
        input-viewer and scenario handlers to just their data-gathering step.
        """
        path = None
        if not to_clipboard:
            safe = _sanitize_var_name(default_name) or "chart"
            path = filedialog.asksaveasfilename(
                title="Save chart image",
                defaultextension=".png",
                initialfile=f"{safe}_{suffix}.png",
                filetypes=[("PNG image", "*.png"),
                           ("PDF (vector)", "*.pdf"),
                           ("SVG (vector)", "*.svg")],
                parent=self)
            if not path:
                return
        try:
            ok, msg = build_fn(path)
        except Exception as e:
            messagebox.showerror(
                "Export unavailable",
                f"The chart exporter could not be loaded.\n\n{e}",
                parent=self)
            return
        if ok:
            messagebox.showinfo("Chart exported", msg, parent=self)
        else:
            messagebox.showerror("Export failed", msg, parent=self)

    def _export_tornado_chart(self, to_clipboard: bool = False):
        """Export the tornado (sensitivity) chart as a publication image."""
        data = getattr(self._torn, "_data", None)
        if not data:
            messagebox.showinfo(
                "Nothing to export",
                "Run a simulation first, then export the tornado chart.",
                parent=self)
            return
        name = getattr(self._torn, "_title", "") or "Sensitivity"
        profile = self._export_profile()

        def _build(path):
            from chart_export import export_tornado
            return export_tornado(dict(data), name=name,
                                  profile=profile, path=path)

        self._export_figure_common(_build, to_clipboard, name, "tornado")

    def _export_input_chart(self, to_clipboard: bool = False):
        """Export the currently-selected Input Viewer histogram."""
        arr = getattr(self._iv_hist, "_arr", None)
        if arr is None or len(arr) == 0:
            messagebox.showinfo(
                "Nothing to export",
                "Select an input variable with sampled data first.",
                parent=self)
            return
        name = getattr(self._iv_hist, "_title", "") or "Input"
        fit = getattr(self._iv_hist, "_fit", None)
        profile = self._export_profile()

        def _build(path):
            from chart_export import export_chart
            return export_chart(samples=arr, name=name, mode="dist",
                                fit=fit, profile=profile, path=path)

        self._export_figure_common(_build, to_clipboard, name, "input")

    def _export_scenario_chart(self, to_clipboard: bool = False):
        """Export the scenario comparison chart (P5-P50-P95 range bars)."""
        out = self._sc_out_var.get() if hasattr(self, "_sc_out_var") else ""
        sc_stats = (self._sc_data or {}).get(out) if self._sc_data else None
        if not sc_stats:
            messagebox.showinfo(
                "Nothing to export",
                "Run scenarios first, then export the comparison chart.",
                parent=self)
            return
        rows = []
        for label, s in sc_stats.items():
            try:
                rows.append((label, float(s.get("P5")),
                             float(s.get("P50")), float(s.get("P95"))))
            except (TypeError, ValueError):
                continue
        if not rows:
            messagebox.showinfo(
                "Nothing to export",
                "The selected scenarios have no percentile values to plot.",
                parent=self)
            return
        profile = self._export_profile()

        def _build(path):
            from chart_export import export_scenarios
            return export_scenarios(rows, name=f"Scenarios - {out}",
                                    profile=profile, path=path)

        self._export_figure_common(_build, to_clipboard,
                                   f"scenarios_{out}", "scenarios")

    def _export_chart(self, to_clipboard: bool = False):
        """Export the chart currently on screen as a publication-quality image.

        Renders with matplotlib rather than grabbing the Tkinter canvas: the
        on-screen chart is drawn on a dark card, which looks wrong in a paper.
        The exported figure is white-background, 300 DPI, and watermarked with
        the licensed user's name, organisation and the date.
        """
        arr = getattr(self._hist, "_arr", None)
        if arr is None or len(arr) == 0:
            messagebox.showinfo(
                "Nothing to export",
                "Run a simulation first, then export the chart.",
                parent=self)
            return

        name = getattr(self._hist, "_title", "") or "Output"
        mode = self._hist_mode.get()   # "dist" or "scurve"

        # Stamp the image with the signed-in user so a chart in a paper can be
        # attributed, and so one licence's charts are not passed around freely.
        profile = self._export_profile()

        try:
            from chart_export import export_chart
        except Exception as e:
            messagebox.showerror(
                "Export unavailable",
                f"The chart exporter could not be loaded.\n\n{e}",
                parent=self)
            return

        path = None
        if not to_clipboard:
            safe = _sanitize_var_name(name) or "chart"
            suffix = "scurve" if mode == "scurve" else "distribution"
            path = filedialog.asksaveasfilename(
                title="Save chart image",
                defaultextension=".png",
                initialfile=f"{safe}_{suffix}.png",
                filetypes=[("PNG image", "*.png"),
                           ("PDF (vector)", "*.pdf"),
                           ("SVG (vector)", "*.svg")],
                parent=self)
            if not path:
                return

        ok, msg = export_chart(
            samples=arr, name=name, mode=mode,
            profile=profile, path=path,
        )
        if ok:
            messagebox.showinfo("Chart exported", msg, parent=self)
        else:
            messagebox.showerror("Export failed", msg, parent=self)

    def _fill_detail(self):
        """Populate the All Inputs tab: one row per input with its source,
        distribution and key summary statistics."""
        if not self._result:
            return
        for it in self._dt.get_children(): self._dt.delete(it)
        def _f(v):
            if v is None or(isinstance(v,float) and not np.isfinite(v)): return "-"
            try:
                fv=float(v)
                return f"{fv:.4e}" if(abs(fv)<1e-3 or abs(fv)>1e5) and fv!=0 else f"{fv:.5g}"
            except: return str(v)
        for i,inp in enumerate(self._inps):
            s=self._result.input_stats.get(inp.name,{})
            ds=("-" if inp.source=="constant" else
                inp.dist_name if inp.source=="manual" else
                (inp.fit.dist_name if inp.fit else "fitted"))
            self._dt.insert("","end",
                values=(inp.name,inp.source,ds,
                        _f(s.get("Mean")),_f(s.get("P5")),
                        _f(s.get("P50")),_f(s.get("P95")),_f(s.get("StdDev"))),
                tags=("e" if i%2==0 else "o",))

# ════════════════════════════════════════════════════════════════════════════
def _resource_path(filename):
    """Resolve a bundled data file, whether running from source or a PyInstaller build."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    candidate = os.path.join(base, filename)
    if os.path.exists(candidate):
        return candidate
    # one-folder builds may place data next to the exe
    alt = os.path.join(os.path.dirname(sys.executable), filename)
    return alt if os.path.exists(alt) else candidate


def _set_app_icon(window):
    """Set the ProRisk icon on the window and make Windows show it on the taskbar."""
    # 1. Tell Windows this is its own application (not generic Python/Tkinter),
    #    so the taskbar uses our icon and groups windows under ProRisk.
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ProRisk.App.1")
    except Exception:
        pass
    # 2. Set the actual window icon from the bundled multi-size .ico. This drives
    #    the title-bar and taskbar icon; the .ico now embeds 16/32/48/256 so
    #    Windows uses a crisp pre-rendered size instead of downscaling 256.
    try:
        ico = _resource_path("icon.ico")
        # .ico is Windows/Linux-Tk only. On macOS iconbitmap rejects it and the
        # dock icon comes from the .app bundle's .icns, so skip it there and let
        # the PhotoImage fallback below handle the in-window icon.
        if sys.platform != "darwin" and os.path.exists(ico):
            window.iconbitmap(default=ico)
    except Exception:
        try:
            if os.path.exists(ico):
                window.iconbitmap(ico)
        except Exception:
            pass
    # 3. Also set a high-res PhotoImage icon as a fallback (helps some window
    #    managers and the Alt-Tab switcher render a sharp icon).
    try:
        png = _resource_path("icon_256px_preview.png")
        if os.path.exists(png):
            _img = tk.PhotoImage(file=png)
            window.iconphoto(True, _img)
            # Keep a reference so it is not garbage-collected.
            window._icon_img_ref = _img
    except Exception:
        pass


class ProRiskApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("ProRisk  ·  Monte Carlo Simulation")
        # Default restored size (used if the user un-maximises the window)
        self.geometry("1340x840"); self.minsize(1100,720); self.configure(bg=BG)
        _set_app_icon(self)
        # Suppress the window until the UI is fully built to prevent any
        # intermediate blank/black frame from flashing on screen.
        self.withdraw()
        # Build the UI while the window is hidden.
        _style()
        self._data=None; self._inputs=[]; self._outputs=[]; self._tseries=[]
        self._xl_file=None
        self._xl_fname=""
        self._result=None; self._running=False
        self._irows=[]; self._orows=[]; self._tsrows=[]
        self._sc_result=None; self._st_result=None; self._cv_result=None
        self._scenarios=[]; self._sc_bars=[]
        self._scenario_results=None
        # Unsaved-changes tracking. _model_path remembers where the model came
        # from (or was last saved to) so "Save" on exit does not have to drag
        # the user through a file dialog. _dirty flips to True whenever the
        # model is edited and back to False on save/load/new.
        self._model_path = None
        self._dirty      = False
        self._load_prefs()
        self._sb_expanded = False
        self._sb_current  = "sim"
        self._sb_labels   = {}
        self._left_width  = 395
        self._model_name_value = ""
        self._sim_n_value = None      # live simulations count across rebuilds
        self._sim_seed_value = None   # live seed across rebuilds
        self._sim_method_value = "Spearman (rank)"
        self._build(); self._quickstart(); self._on_changed()
        self._maybe_show_first_run_tour()
        # Process all pending events so widgets have real sizes before we show.
        self.update_idletasks()
        # Now maximise and reveal — single atomic operation, no intermediate flash.
        try:
            self.state("zoomed")
        except Exception:
            try:
                self.attributes("-zoomed", True)
            except Exception:
                sw = self.winfo_screenwidth(); sh = self.winfo_screenheight()
                self.geometry(f"{sw}x{sh}+0+0")
        self.deiconify()
        # Route the window's X button through our handler so an unsaved model
        # is never lost to a stray click.
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._refresh_title()
        # Enforce subscription expiry during the session, not only at startup.
        self._licence_warned_days = None
        self.after(60_000, self._licence_watchdog)

    # ── Settings persistence ────────────────────────────────────────────────────
    def _prefs_path(self):
        import os, sys
        from pathlib import Path
        # Match license_client's per-OS app-data location so settings live
        # alongside the licence files rather than as loose dotfiles in $HOME
        # on macOS/Linux.
        if sys.platform == "win32":
            base = os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming")
        elif sys.platform == "darwin":
            base = Path.home() / "Library" / "Application Support"
        else:
            base = os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")
        d = Path(base) / "ProRisk"
        try:
            d.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        return d / "settings.json"

    def _load_prefs(self):
        """Load saved preferences; fall back to defaults if none exist."""
        import json
        defaults = {"default_n": 10000, "custom_seed": 42,
                    "result_decimals": 2, "thousands_sep": True,
                    "tour_seen": False}
        try:
            p = self._prefs_path()
            if p.exists():
                saved = json.loads(p.read_text())
                defaults.update({k: saved[k] for k in defaults if k in saved})
        except Exception:
            pass
        self._default_n       = int(defaults["default_n"])
        self._custom_seed     = int(defaults["custom_seed"])
        self._result_decimals = int(defaults["result_decimals"])
        self._thousands_sep   = bool(defaults["thousands_sep"])
        self._tour_seen       = bool(defaults["tour_seen"])

    def _save_prefs(self):
        """Persist current preferences to disk."""
        import json
        try:
            data = {
                "default_n":       getattr(self, "_default_n", 10000),
                "custom_seed":     getattr(self, "_custom_seed", 42),
                "result_decimals": getattr(self, "_result_decimals", 2),
                "thousands_sep":   getattr(self, "_thousands_sep", True),
                "tour_seen":       getattr(self, "_tour_seen", False),
            }
            self._prefs_path().write_text(json.dumps(data))
        except Exception:
            pass

    def _build(self):
        self._hdr()
        self._statusbar()
        # Main area: sidebar + content
        main=tk.Frame(self,bg=BG); main.pack(fill="both",expand=True)
        self._sidebar(main)
        # Content frame holds the current "page"
        self._content=tk.Frame(main,bg=BG); self._content.pack(side="left",fill="both",expand=True)
        # Start on the simulation page
        self._show_simulation()

    def _show_simulation(self):
        """Show the main simulation workspace (model + results side by side)."""
        self._kill_tips()
        for w in self._content.winfo_children(): w.destroy()
        # 3-column grid: left panel | drag sash | right panel.
        # _left() grids into column 0, _right() into column 1 — we shift _right
        # to column 2 and place the sash in column 1.
        body = tk.Frame(self._content, bg=BG)
        body.pack(fill="both", expand=True, padx=10, pady=(0,0))
        lw = getattr(self, "_left_width", 395)
        body.columnconfigure(0, weight=0, minsize=lw)   # left panel
        body.columnconfigure(1, weight=0, minsize=6)    # sash
        body.columnconfigure(2, weight=1)               # right panel
        body.rowconfigure(0, weight=1)

        self._left(body)            # grids into column 0
        self._right(body, col=2)    # grids into column 2

        # Drag sash in column 1
        sash = tk.Frame(body, bg=BORDER, cursor="sb_h_double_arrow")
        sash.grid(row=0, column=1, sticky="ns", padx=1)
        def _enter(e): sash.config(bg=TEAL)
        def _leave(e): sash.config(bg=BORDER)
        sash.bind("<Enter>", _enter)
        sash.bind("<Leave>", _leave)
        def _do_drag(e):
            # new left width = mouse x relative to the body's left edge
            new_w = max(260, e.x_root - body.winfo_rootx())
            body.columnconfigure(0, minsize=new_w)
            self._left_width = new_w
        sash.bind("<B1-Motion>", _do_drag)
        self._sb_set_active("sim")
        # Rebuild the input/output/time-series rows from the stored model so the
        # user's work survives navigating away to Settings/Account and back.
        self._repopulate_model_rows()

    def _repopulate_model_rows(self):
        """Recreate the visual input/output/TS rows from the stored model data.
        Called when the Simulation page is (re)built, e.g. after switching back
        from Settings or Account. The data objects (self._inputs, self._outputs,
        self._tseries) persist; only their on-screen rows need rebuilding."""
        # Inputs
        if getattr(self, "_inputs", None):
            try:
                if self._nil.winfo_ismapped(): self._nil.pack_forget()
            except Exception: pass
            for inp in self._inputs:
                try:
                    r = InputRow(self._if, self, inp)
                    r.pack(fill="x", pady=2); self._irows.append(r)
                except Exception: pass
        # Outputs
        if getattr(self, "_outputs", None):
            try:
                if self._nol.winfo_ismapped(): self._nol.pack_forget()
            except Exception: pass
            for out in self._outputs:
                try:
                    r = OutputRow(self._of, self, out)
                    r.pack(fill="x", pady=2); self._orows.append(r)
                except Exception: pass
        # Time series
        if getattr(self, "_tseries", None):
            try:
                if self._nts.winfo_ismapped(): self._nts.pack_forget()
            except Exception: pass
            for ts in self._tseries:
                try:
                    r = TimeSeriesRow(self._tsf, self, ts)
                    r.pack(fill="x", pady=2); self._tsrows.append(r)
                except Exception: pass
        # Refresh enable-states (e.g. convergence button)
        try: self._on_changed()
        except Exception: pass
        # Re-display the simulation results in the freshly-built results panel.
        # The result data persists on self._result; the new panel starts empty,
        # so we must re-load it after navigating back from Settings/Account.
        # If a simulation is currently running, reflect that on the freshly-built
        # Run button and make sure the queue poller is still alive — switching
        # pages must not kill an in-progress run.
        try:
            if getattr(self, "_running", False):
                try: self._br.config(state="disabled", text="Running…")
                except Exception: pass
                # Re-arm the poller only if one is not already scheduled, to
                # avoid two concurrent pollers draining the same queue.
                if hasattr(self, "_run_q") and not getattr(self, "_poll_active", False):
                    self._poll_active = True
                    self.after(100, self._poll_run)
                # Re-stream whatever outputs have ALREADY finished into the fresh
                # panel, so returning mid-run shows partial results immediately
                # instead of a blank panel. New outputs continue to stream in.
                try:
                    pr = getattr(self, "_partial_result", None)
                    names = getattr(self, "_partial_names", [])
                    if pr is not None and names and hasattr(self, "_rp"):
                        self._rp.show_progress()
                        self._rp.begin_stream(self._outputs, self._inputs, pr.n_mc)
                        for nm in names:
                            self._rp.add_output(nm, {
                                "samples":  pr.outputs.get(nm),
                                "stats":    pr.output_stats.get(nm),
                                "fit":      pr.output_fits.get(nm),
                                "tornado":  pr.tornado.get(nm, {}),
                                "n_valid":  pr.n_valid.get(nm, 0),
                            })
                except Exception:
                    pass
        except Exception:
            pass
        try:
            if getattr(self, "_result", None) is not None and hasattr(self, "_rp"):
                self._rp.load(self._result, self._outputs, self._inputs)
                # Re-enable the export/report buttons — they are created disabled
                # when the page rebuilds, but a valid result means they should be
                # active (this mirrors what _on_result does after a run).
                for _btn_attr in ("_be", "_be2", "_be3", "_be4"):
                    try:
                        getattr(self, _btn_attr).config(state="normal")
                    except Exception:
                        pass
                # Restore scenario comparison too (it has a clean reload method).
                if getattr(self, "_sc_result", None) is not None:
                    try:
                        out_names = [o.name for o in self._outputs]
                        self._rp.load_scenarios(self._sc_result["comparison"], out_names)
                    except Exception:
                        pass
        except Exception:
            pass

    def _show_settings(self):
        """Show the Settings page."""
        self._kill_tips()
        for w in self._content.winfo_children(): w.destroy()
        self._build_settings_page(self._content)
        self._sb_set_active("settings")

    def _show_account(self):
        """Show the Account page."""
        self._kill_tips()
        for w in self._content.winfo_children(): w.destroy()
        self._build_account_page(self._content)
        self._sb_set_active("account")

    # ══════════════════════════════════════════════════════════════════════════
    #  LEARN / TUTORIAL SECTION
    # ══════════════════════════════════════════════════════════════════════════
    def _show_learn(self):
        """Show the Learn page — concept lessons + example model + guided tour."""
        self._kill_tips()
        for w in self._content.winfo_children(): w.destroy()
        self._build_learn_page(self._content)
        self._sb_set_active("learn")

    # Concept lessons — plain-language explanations of the ideas a new user
    # needs. This is what @Risk offloads to a separate PDF manual; ProRisk
    # keeps the answers inside the app, next to where the questions arise.
    LEARN_LESSONS = [
        ("What is a Monte Carlo simulation?",
         "Instead of calculating your model once with single 'best guess' numbers, "
         "ProRisk runs it thousands of times. Each run, it draws a slightly "
         "different value for every uncertain input. The result is not one number "
         "but a whole range of possible outcomes, each with a probability. That "
         "range is a far more honest answer than a single figure."),
        ("What is a distribution?",
         "A distribution describes how likely each possible value of an uncertain "
         "quantity is. Think of it as the 'rules' for a value: a Normal "
         "distribution clusters around a central value; a Uniform distribution "
         "makes every value in a range equally likely; a Triangular or PERT "
         "distribution is defined by a minimum, most-likely, and maximum. You "
         "give each input a distribution, and ProRisk samples from it."),
        ("Fitting data vs entering estimates",
         "If you have real measured data (a column of numbers), let ProRisk fit a "
         "distribution to it automatically — it finds the shape that best matches "
         "your data. If you only have expert judgement ('somewhere between 10 and "
         "50, most likely 20'), enter a Triangular or PERT distribution manually "
         "with those three numbers. Both are valid; use whichever matches what "
         "you actually know."),
        ("What do P50, P80, and P95 mean?",
         "These are percentiles. P50 (the median) is the middle: half the outcomes "
         "fall below it, half above. P80 means there is an 80% chance the true "
         "value is at or below it — engineers budget to P80 for a safety margin. "
         "P95 is the precautionary figure regulators focus on, because it protects "
         "against the bad tail. The single number you usually present hides all of "
         "this; a distribution shows it."),
        ("How do I read a tornado chart?",
         "A tornado chart ranks your inputs by how much they drive the uncertainty "
         "in your result. The longest bar at the top is the input that matters "
         "most. This tells you where to focus: if one input dominates, that is "
         "where reducing uncertainty (better data, tighter control) will most "
         "improve your result."),
        ("What is the probability query?",
         "Below your output chart you can ask two kinds of question directly. "
         "'What is the probability the result exceeds X?' gives you a percentage — "
         "e.g. the chance a project exceeds its budget. And 'what value am I N% "
         "confident of?' gives you the figure for any percentile — e.g. the P80 "
         "cost to budget for. This turns the simulation into a specific answer."),
        ("How many iterations should I run?",
         "More iterations means smoother, more reliable results, but slower runs. "
         "For most work, 10,000 iterations is plenty. Use more (50,000+) when you "
         "care about the extreme tails (P99 and beyond), where you need more "
         "samples to estimate rare outcomes accurately. ProRisk's convergence "
         "check can tell you when you have run enough."),
        ("What is an S-curve?",
         "An S-curve (cumulative distribution) shows, for any value on the "
         "horizontal axis, the probability of being at or below it on the "
         "vertical axis. It is the standard deliverable in cost and infrastructure "
         "risk: you can read straight off it, for example, that there is a 70% "
         "chance the project costs less than a given amount. Toggle it on any "
         "output chart."),
        ("When have I run enough iterations? (Convergence)",
         "The Convergence tab answers this for you. Instead of guessing an iteration "
         "count, it grows the sample size automatically and watches your key "
         "percentiles (P5, P50, P95). When they stop moving by more than your chosen "
         "tolerance, the results have 'converged' and it stops. This gives you a "
         "defensible iteration count you can cite, rather than an arbitrary number. "
         "It runs on its own — you don't need to run a simulation first."),
    ]

    def _build_learn_page(self, parent):
        wrap = tk.Frame(parent, bg=BG); wrap.pack(fill="both", expand=True)

        # Header band
        hdr = tk.Frame(wrap, bg=BG); hdr.pack(fill="x", padx=24, pady=(20,8))
        tk.Label(hdr, text="Learn ProRisk", bg=BG, fg=WHITE,
                 font=("Helvetica",18,"bold")).pack(anchor="w")
        tk.Label(hdr, text="Everything you need to go from a blank model to a "
                           "finished risk analysis — no statistics background required.",
                 bg=BG, fg=MUTED, font=("Helvetica",10), wraplength=760,
                 justify="left").pack(anchor="w", pady=(2,0))

        # Action cards row: Take the tour  |  Load example model
        cards = tk.Frame(wrap, bg=BG); cards.pack(fill="x", padx=24, pady=(6,10))

        def _action_card(parent, title, desc, btn_text, cmd, accent=False):
            c = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER,
                         highlightthickness=1)
            c.pack(side="left", fill="both", expand=True, padx=(0,10))
            inner = tk.Frame(c, bg=PANEL, padx=16, pady=14); inner.pack(fill="both", expand=True)
            tk.Label(inner, text=title, bg=PANEL, fg=WHITE,
                     font=("Helvetica",11,"bold")).pack(anchor="w")
            tk.Label(inner, text=desc, bg=PANEL, fg=MUTED, font=("Helvetica",9),
                     wraplength=320, justify="left").pack(anchor="w", pady=(3,8))
            Btn(inner, btn_text, cmd=cmd, accent=accent, sm=True).pack(anchor="w")
            return c

        _action_card(cards,
            "Take the guided tour",
            "A 6-step walkthrough of the ProRisk workspace — where inputs go, how "
            "to run a simulation, and how to read your results.",
            "Start tour", self._start_guided_tour, accent=True)
        _action_card(cards,
            "Load an example model",
            "Open a complete, ready-to-run worked example so you can see a finished "
            "analysis before building your own. Runs in one click.",
            "Load example", self._load_example_model)

        # Scrollable lessons list
        tk.Label(wrap, text="Concepts", bg=BG, fg=TEAL,
                 font=("Helvetica",11,"bold")).pack(anchor="w", padx=24, pady=(8,4))

        lessons_outer = tk.Frame(wrap, bg=BG); lessons_outer.pack(fill="both", expand=True,
                                                                  padx=24, pady=(0,16))
        lcanvas = tk.Canvas(lessons_outer, bg=BG, highlightthickness=0)
        lvsb = ttk.Scrollbar(lessons_outer, orient="vertical", command=lcanvas.yview)
        lcanvas.configure(yscrollcommand=lvsb.set)
        lcanvas.pack(side="left", fill="both", expand=True)
        lvsb.pack(side="right", fill="y")
        linner = tk.Frame(lcanvas, bg=BG)
        lwin = lcanvas.create_window((0,0), window=linner, anchor="nw")
        linner.bind("<Configure>", lambda e: lcanvas.configure(scrollregion=lcanvas.bbox("all")))
        lcanvas.bind("<Configure>", lambda e: lcanvas.itemconfig(lwin, width=e.width))
        # Mouse wheel scrolling
        def _wheel(e):
            lcanvas.yview_scroll(int(-1*(e.delta/120)), "units")
        lcanvas.bind_all("<MouseWheel>", _wheel)

        self._lesson_open = {}   # index -> body frame (for expand/collapse)
        for i, (q, a) in enumerate(ProRiskApp.LEARN_LESSONS):
            card = tk.Frame(linner, bg=PANEL, highlightbackground=BORDER,
                            highlightthickness=1)
            card.pack(fill="x", pady=4)
            head = tk.Frame(card, bg=PANEL, cursor="hand2"); head.pack(fill="x")
            arrow = tk.Label(head, text="\u203A", bg=PANEL, fg=TEAL,
                             font=("Helvetica",12,"bold"), width=2)
            arrow.pack(side="left", padx=(10,0), pady=8)
            qlbl = tk.Label(head, text=q, bg=PANEL, fg=WHITE,
                            font=("Helvetica",10,"bold"), cursor="hand2", anchor="w")
            qlbl.pack(side="left", fill="x", expand=True, pady=8)
            body = tk.Frame(card, bg=PANEL)
            albl = tk.Label(body, text=a, bg=PANEL, fg=MUTED, font=("Helvetica",9),
                            wraplength=720, justify="left")
            albl.pack(anchor="w", padx=34, pady=(0,10))

            def _toggle(idx=i, bdy=body, arw=arrow):
                if bdy.winfo_ismapped():
                    bdy.pack_forget(); arw.config(text="\u203A")
                else:
                    bdy.pack(fill="x"); arw.config(text="\u02C5")
            for w in (head, arrow, qlbl):
                w.bind("<Button-1>", lambda e, t=_toggle: t())

    def _load_example_model(self):
        """Load a worked example model. Wrapped so any failure is visible."""
        try:
            self._load_example_model_impl()
        except Exception as e:
            import traceback
            print("[ProRisk] Load example failed:", file=_sys.stderr)
            traceback.print_exc()
            try:
                messagebox.showerror("Example Error",
                    f"Could not load the example model:\n\n{e}")
            except Exception:
                pass

    def _load_example_model_impl(self):
        """Load a complete worked example model so a new user can run something real."""
        if (self._inputs or self._outputs):
            if not messagebox.askyesno("Load Example",
                "This will replace your current model with the example. Continue?"):
                return

        # Navigate to the simulation page FIRST so _if / _of / _model_name are
        # the current, live widgets. _left() creates fresh empty frames, so we
        # must build our rows AFTER this call, not before.
        self._show_simulation()

        # Clear any rows the fresh page may hold, and reset the data model.
        for row in list(self._irows):
            try: row.destroy()
            except Exception: pass
        for row in list(self._orows):
            try: row.set_fit(None)
            except Exception: pass
            try: row.destroy()
            except Exception: pass
        self._inputs.clear(); self._outputs.clear()
        self._irows.clear();  self._orows.clear()
        self._result = None

        # A simple, realistic project-cost example — three uncertain cost items
        # plus a contingency rate, combined into one total-cost output. Uses
        # friendly PERT/Triangular/Uniform so it also demonstrates three-point
        # estimate entry.
        self._model_name.var.set("Example - Project Cost Estimate")
        examples = [
            InputDef("Labour_cost", "manual", "PERT",
                     list(_pert_params(80_000, 100_000, 150_000)),
                     unit="GHS", description="Uncertain labour cost (min/likely/max)"),
            InputDef("Materials_cost", "manual", "PERT",
                     list(_pert_params(120_000, 140_000, 180_000)),
                     unit="GHS", description="Uncertain materials cost"),
            InputDef("Equipment_cost", "manual", "Triangular",
                     list(_triang_params(30_000, 45_000, 70_000)),
                     unit="GHS", description="Equipment hire cost"),
            InputDef("Contingency_rate", "manual", "Uniform",
                     [0.05, 0.05], unit="fraction",
                     description="Contingency as a fraction of base cost"),
        ]
        for inp in examples:
            self._inputs.append(inp)
            self._make_irow(inp)

        out = OutputDef(
            "Total_project_cost",
            "(Labour_cost + Materials_cost + Equipment_cost) * (1 + Contingency_rate)",
            "GHS", "Total project cost including contingency")
        if not hasattr(out, "var_name"): out.var_name = ""
        self._outputs.append(out)
        if self._nol.winfo_ismapped(): self._nol.pack_forget()
        r = OutputRow(self._of, self, out); r.pack(fill="x", pady=2); self._orows.append(r)

        # Hide the empty-state placeholders now that we have real content.
        try:
            if self._nil.winfo_ismapped(): self._nil.pack_forget()
        except Exception: pass

        self._on_changed()
        self._status("Example model loaded - click Run Simulation to see the results.")
        messagebox.showinfo("Example Loaded",
            "A project-cost example is loaded.\n\n"
            "It has 4 uncertain inputs and totals them into a project cost with "
            "contingency.\n\nClick Run Simulation to see the full distribution of "
            "possible costs, then explore the P80, the probability query, and the "
            "S-curve.")

    def _start_guided_tour(self):
        """Show a lightweight step-by-step overlay tour of the workspace."""
        # Ensure we're on the simulation page so the tour targets exist.
        self._show_simulation()
        steps = [
            ("Welcome to ProRisk",
             "This quick tour shows you the workspace in 6 steps. You can skip "
             "anytime. Let's build a risk model together."),
            ("1 · Inputs",
             "On the left, under Inputs, you define your uncertain values. Click "
             "'+ Add Input' to enter an estimate, or '⚡ Fit from Spreadsheet' to "
             "fit distributions to your data automatically."),
            ("2 · Outputs",
             "Under Outputs, you write what you want to calculate — a formula that "
             "combines your inputs. For example: Labour_cost + Materials_cost. "
             "This is the result ProRisk analyses."),
            ("3 · Run Simulation",
             "Click the blue ▶ Run Simulation button. ProRisk runs your model "
             "thousands of times, each time drawing different values for your "
             "uncertain inputs."),
            ("4 · Read your results",
             "On the right you'll see the distribution of outcomes, key percentiles "
             "(P50, P80, P95), a tornado chart showing which inputs matter most, "
             "and a probability query to ask 'what's the chance we exceed X?'."),
            ("5 · Report & Learn",
             "Click 'Generate Report' for a client-ready PDF. And anytime you're "
             "unsure about a concept, come back to the Learn tab. That's it — "
             "you're ready to build your first model!"),
        ]
        self._tour_steps = steps
        self._tour_idx = 0
        self._show_tour_step()

    def _show_tour_step(self):
        if getattr(self, "_tour_overlay", None):
            try: self._tour_overlay.destroy()
            except Exception: pass
        idx = self._tour_idx
        steps = self._tour_steps
        title, body = steps[idx]

        ov = tk.Toplevel(self)
        ov.withdraw()
        ov.transient(self)
        ov.title("")
        ov.configure(bg=PANEL)
        ov.resizable(False, False)
        ov.overrideredirect(False)
        self._tour_overlay = ov

        # Header
        hdr = tk.Frame(ov, bg=TEAL2, padx=18, pady=12); hdr.pack(fill="x")
        tk.Label(hdr, text=title, bg=TEAL2, fg="#FFFFFF",
                 font=("Helvetica",13,"bold")).pack(anchor="w")
        tk.Label(hdr, text=f"Step {idx+1} of {len(steps)}", bg=TEAL2, fg="#C8E4F8",
                 font=("Helvetica",8)).pack(anchor="w", pady=(1,0))

        # Body
        bd = tk.Frame(ov, bg=PANEL, padx=18, pady=14); bd.pack(fill="both", expand=True)
        tk.Label(bd, text=body, bg=PANEL, fg=WHITE, font=("Helvetica",10),
                 wraplength=340, justify="left").pack(anchor="w")

        # Progress dots
        dots = tk.Frame(bd, bg=PANEL); dots.pack(anchor="w", pady=(12,0))
        for i in range(len(steps)):
            tk.Label(dots, text="\u25CF" if i == idx else "\u25CB",
                     bg=PANEL, fg=(TEAL if i == idx else BORDER),
                     font=("Helvetica",8)).pack(side="left", padx=1)

        # Buttons
        btns = tk.Frame(ov, bg=PANEL, padx=18, pady=12); btns.pack(fill="x")
        def _close():
            try: ov.destroy()
            except Exception: pass
            self._tour_overlay = None
            self._mark_tour_seen()
        def _next():
            if self._tour_idx < len(steps) - 1:
                self._tour_idx += 1
                self._show_tour_step()
            else:
                _close()
        def _prev():
            if self._tour_idx > 0:
                self._tour_idx -= 1
                self._show_tour_step()

        Btn(btns, "Skip tour", cmd=_close).pack(side="left")
        nxt_text = "Finish" if idx == len(steps)-1 else "Next  \u2192"
        Btn(btns, nxt_text, cmd=_next, accent=True).pack(side="right")
        if idx > 0:
            Btn(btns, "\u2190  Back", cmd=_prev).pack(side="right", padx=(0,6))

        # Position: centre-right of the main window so it doesn't cover the
        # left panel the early steps refer to.
        ov.update_idletasks()
        self.update_idletasks()
        pw = self.winfo_width(); ph = self.winfo_height()
        px = self.winfo_x();     py = self.winfo_y()
        ow = 400; oh = ov.winfo_reqheight()
        ox = px + pw - ow - 60
        oy = py + (ph - oh)//2
        ov.geometry(f"{ow}x{oh}+{ox}+{oy}")
        ov.deiconify(); ov.lift(); ov.focus_set()

    def _mark_tour_seen(self):
        """Persist that the user has seen the tour so it doesn't auto-show again."""
        try:
            self._tour_seen = True
            self._save_prefs()
        except Exception:
            pass

    def _maybe_show_first_run_tour(self):
        """On first ever launch, offer the guided tour automatically."""
        try:
            if getattr(self, "_tour_seen", False):
                return
        except Exception:
            return
        # Ask, don't force.
        def _ask():
            if messagebox.askyesno("Welcome to ProRisk",
                "Welcome! Would you like a quick 6-step tour of how ProRisk works?\n\n"
                "(You can always find it later under the Learn tab.)"):
                self._start_guided_tour()
            else:
                self._mark_tour_seen()
        self.after(600, _ask)

    def _sidebar(self, parent):
        """Collapsible icon sidebar — stores parent so it can be rebuilt."""
        self._sb_parent_frame = parent
        self._sb_frame = tk.Frame(parent, bg=SIDEBAR, width=52)
        self._sb_frame.pack(side="left", fill="y")
        self._sb_frame.pack_propagate(False)
        self._sb_build_contents()

    def _sb_build_contents(self):
        """Build or rebuild sidebar contents (called on toggle and theme change)."""
        sb = self._sb_frame
        for w in sb.winfo_children():
            w.destroy()
        self._sb_btns   = {}
        self._sb_labels = {}
        exp = self._sb_expanded
        sb.configure(width=170 if exp else 52)

        # ── Top row: logo + toggle chevron ────────────────────────────────────
        top = tk.Frame(sb, bg=SIDEBAR)
        top.pack(fill="x", padx=6, pady=(10,6))

        # Home button — a drawn house icon that toggles the sidebar open/closed.
        # Replaces the old static hexagon logo; clicking it opens the sidebar.
        home = tk.Canvas(top, width=24, height=24, bg=SIDEBAR,
                         highlightthickness=0, cursor="hand2")
        def _draw_home(col):
            home.delete("all")
            # roof
            home.create_line(4,12, 12,4, 20,12, fill=col, width=2,
                             joinstyle="round", capstyle="round")
            # walls
            home.create_rectangle(7,12, 17,19, outline=col, width=2)
            # door
            home.create_rectangle(10,15, 14,19, outline=col, width=1)
        _draw_home(SIDEBAR_ACTIVE)
        home.pack(side="left", padx=(2,0))
        home.bind("<Button-1>", lambda e: self._sb_toggle())
        home.bind("<Enter>",    lambda e: _draw_home(SIDEBAR_ACTIVE))
        home.bind("<Leave>",    lambda e: _draw_home(SIDEBAR_ACTIVE))

        if exp:
            lbl = tk.Label(top, text="ProRisk", bg=SIDEBAR, fg=SIDEBAR_ACTIVE,
                     font=("Helvetica",10,"bold"), cursor="hand2")
            lbl.pack(side="left", padx=5)
            lbl.bind("<Button-1>", lambda e: self._sb_toggle())

        # Chevron toggle (kept on the right as a secondary affordance)
        tog = tk.Label(top, text="‹" if exp else "›", bg=SIDEBAR, fg=SIDEBAR_ICON,
                       font=("Helvetica",13,"bold"), cursor="hand2", padx=2)
        tog.pack(side="right")
        tog.bind("<Button-1>", lambda e: self._sb_toggle())
        tog.bind("<Enter>",    lambda e: tog.config(fg=SIDEBAR_ACTIVE))
        tog.bind("<Leave>",    lambda e: tog.config(fg=SIDEBAR_ICON))

        tk.Frame(sb, bg=BORDER, height=1).pack(fill="x", padx=8, pady=(0,6))

        # ── Nav items ─────────────────────────────────────────────────────────
        for key, icon, label in [("sim","\u25C9","Simulation"),
                                 ("learn","\u2606","Learn"),
                                 ("settings","\u2699","Settings")]:
            self._sb_btn(sb, key, icon, label)

        # Account pinned to bottom
        tk.Frame(sb, bg=BORDER, height=1).pack(fill="x", padx=8, pady=6, side="bottom")
        self._sb_btn(sb, "account", "\u25CB", "Account", bottom=True)

        # Restore active highlight
        self._sb_set_active(getattr(self, "_sb_current", "sim"))

    def _sb_toggle(self):
        """Toggle sidebar expanded/collapsed."""
        self._sb_expanded = not self._sb_expanded
        self._kill_tips()
        self._sb_build_contents()

    def _kill_tips(self):
        """Destroy any lingering sidebar tooltips (they're Toplevel windows)."""
        for t in getattr(self, "_sb_tips", []):
            try: t.destroy()
            except: pass
        self._sb_tips = []

    def _draw_nav_icon(self, canvas, key, colour):
        """Draw a consistent 22x22 vector icon for a sidebar nav item."""
        canvas.delete("all")
        c = colour
        if key == "sim":
            # Simulation — a bell-curve / activity glyph in a rounded square
            canvas.create_oval(4, 4, 18, 18, outline=c, width=2)
            canvas.create_line(7, 13, 9, 9, 11, 11, 13, 7, 15, 12,
                               fill=c, width=2, smooth=True)
        elif key == "settings":
            # Settings — a gear (circle + spokes)
            canvas.create_oval(6, 6, 16, 16, outline=c, width=2)
            canvas.create_oval(9, 9, 13, 13, outline=c, width=2)
            for ang in range(0, 360, 45):
                import math
                a = math.radians(ang)
                x1 = 11 + 7*math.cos(a); y1 = 11 + 7*math.sin(a)
                x2 = 11 + 9*math.cos(a); y2 = 11 + 9*math.sin(a)
                canvas.create_line(x1, y1, x2, y2, fill=c, width=2)
        elif key == "learn":
            # Learn — an open book glyph
            canvas.create_line(11, 6, 11, 17, fill=c, width=2)
            canvas.create_arc(3, 5, 11, 9, start=0, extent=180,
                              outline=c, width=2, style="arc")
            canvas.create_arc(11, 5, 19, 9, start=0, extent=180,
                              outline=c, width=2, style="arc")
            canvas.create_line(4, 7, 4, 17, fill=c, width=2)
            canvas.create_line(18, 7, 18, 17, fill=c, width=2)
            canvas.create_arc(3, 15, 11, 19, start=0, extent=180,
                              outline=c, width=2, style="arc")
            canvas.create_arc(11, 15, 19, 19, start=0, extent=180,
                              outline=c, width=2, style="arc")
        elif key == "account":
            # Account — a person (head + shoulders)
            canvas.create_oval(8, 4, 14, 10, outline=c, width=2)
            canvas.create_arc(5, 11, 17, 22, start=0, extent=180,
                              outline=c, width=2, style="arc")
        else:
            canvas.create_oval(6, 6, 16, 16, outline=c, width=2)

    def _sb_btn(self, parent, key, icon, label, bottom=False):
        """Sidebar button: icon-only when collapsed, icon+label when expanded."""
        exp = self._sb_expanded
        f = tk.Frame(parent, bg=SIDEBAR, cursor="hand2")
        if bottom:
            f.pack(side="bottom", fill="x", pady=(0,2))
        else:
            f.pack(fill="x", pady=1)

        inner = tk.Frame(f, bg=SIDEBAR, cursor="hand2")
        inner.pack(fill="x", padx=4, pady=4)

        # Draw the icon as a vector on a fixed-size canvas so every nav icon is
        # exactly the same size and weight (text glyphs render inconsistently).
        icon_lbl = tk.Canvas(inner, width=22, height=22, bg=SIDEBAR,
                             highlightthickness=0, cursor="hand2")
        self._draw_nav_icon(icon_lbl, key, SIDEBAR_ICON)
        icon_lbl.pack(side="left", padx=4)
        self._sb_btns[key] = icon_lbl

        txt_lbl = None
        if exp:
            txt_lbl = tk.Label(inner, text=label, bg=SIDEBAR, fg=SIDEBAR_ICON,
                               font=("Helvetica", 10), cursor="hand2")
            txt_lbl.pack(side="left", padx=(2,0))
            self._sb_labels[key] = txt_lbl

        # Tooltip only when collapsed — tracked globally so we can clear leaks
        if not hasattr(self, "_sb_tips"): self._sb_tips = []
        tip = None
        def _show_tip(e):
            nonlocal tip
            if self._sb_expanded: return
            self._kill_tips()   # never allow more than one at a time
            tip = tk.Toplevel(f); tip.overrideredirect(True)
            tip.configure(bg="#1E3252")
            tk.Label(tip, text=label, bg="#1E3252", fg="#E8EEF6",
                     font=("Helvetica",9), padx=10, pady=5).pack()
            x = f.winfo_rootx() + 58
            y = f.winfo_rooty() + (f.winfo_height()//2) - 10
            tip.geometry(f"+{x}+{y}"); tip.lift()
            self._sb_tips.append(tip)
        def _hide_tip(e):
            nonlocal tip
            if tip:
                try: tip.destroy()
                except: pass
                try: self._sb_tips.remove(tip)
                except: pass
                tip = None

        all_w = [f, inner, icon_lbl] + ([txt_lbl] if txt_lbl else [])

        def _is_active():
            return icon_lbl.cget("fg") == SIDEBAR_ACTIVE

        def _enter(e):
            if not _is_active():
                for w in all_w:
                    try: w.config(bg=SIDEBAR_HOVER)
                    except: pass
                icon_lbl.config(fg=TEAL)
                if txt_lbl: txt_lbl.config(fg=WHITE)
            _show_tip(e)
        def _leave(e):
            if not _is_active():
                for w in all_w:
                    try: w.config(bg=SIDEBAR)
                    except: pass
                icon_lbl.config(fg=SIDEBAR_ICON)
                if txt_lbl: txt_lbl.config(fg=SIDEBAR_ICON)
            _hide_tip(e)

        cmds = {"sim": self._show_simulation,
                "learn": self._show_learn,
                "settings": self._show_settings,
                "account":  self._show_account}
        def _click(e, k=key): cmds[k]()

        for w in all_w:
            w.bind("<Enter>",   _enter)
            w.bind("<Leave>",   _leave)
            w.bind("<Button-1>",_click)

    def _sb_set_active(self, key):
        """Highlight the active sidebar icon and text label."""
        self._sb_current = key
        for k, lbl in self._sb_btns.items():
            active = (k == key)
            colour = SIDEBAR_ACTIVE if active else SIDEBAR_ICON
            # Icons are Canvas widgets — redraw them in the active/inactive colour
            try:
                self._draw_nav_icon(lbl, k, colour)
                lbl.config(bg=SIDEBAR)
            except Exception:
                pass
            try: lbl.master.config(bg=SIDEBAR)
            except: pass
            try: lbl.master.master.config(bg=SIDEBAR)
            except: pass
            if k in self._sb_labels:
                self._sb_labels[k].config(
                    fg=SIDEBAR_ACTIVE if active else SIDEBAR_ICON, bg=SIDEBAR)

    def _hdr(self):
        h=tk.Frame(self,bg=TEAL2,height=50); h.pack(fill="x"); h.pack_propagate(False)
        tk.Label(h,text="ProRisk",bg=TEAL2,fg="#FFFFFF",font=FT).pack(side="left",padx=16,pady=6)
        tk.Label(h,text="Monte Carlo Simulation",bg=TEAL2,fg="#E0F0FF",font=FS).pack(side="left",pady=16)
        self._hf=tk.Label(h,text="No data loaded",bg=TEAL2,fg="#C8E0F4",font=FSL)
        self._hf.pack(side="right",padx=14)
        Btn(h,"Load Data",cmd=self._browse,sm=True).pack(side="right",padx=4)
        # Sign out moved to Account page (sidebar → Account)
        # "Change Sheet" button — hidden until a multi-sheet Excel file is loaded
        self._chg_sheet_btn=Btn(h,"Change Sheet",cmd=self._change_sheet_dialog,sm=True)
        # stays hidden until needed — shown in _open_xl_with_popup

    def _build_settings_page(self, parent):
        """Settings page — simulation preferences and appearance."""
        outer=tk.Frame(parent,bg=BG); outer.pack(fill="both",expand=True,padx=24,pady=20)

        # Title
        tk.Label(outer,text="Settings",bg=BG,fg=WHITE,
                 font=("Helvetica",17,"bold")).pack(anchor="w")
        tk.Label(outer,text="Simulation preferences and appearance",
                 bg=BG,fg=MUTED,font=("Helvetica",10)).pack(anchor="w",pady=(2,18))

        def section(title):
            tk.Label(outer,text=title,bg=BG,fg=MUTED,
                     font=("Helvetica",9,"bold")).pack(anchor="w",pady=(12,4))
            tk.Frame(outer,bg=BORDER,height=1).pack(fill="x",pady=(0,8))

        def row(label, widget_fn):
            r=tk.Frame(outer,bg=PANEL,bd=0,padx=14,pady=10)
            r.pack(fill="x",pady=2); r.configure(highlightbackground=BORDER,
                                                   highlightthickness=1)
            tk.Label(r,text=label,bg=PANEL,fg=WHITE,
                     font=("Helvetica",10)).pack(side="left")
            widget_fn(r)

        # ── Simulation ────────────────────────────────────────────────────────
        section("Simulation")

        # Default iterations — combobox with presets + editable for custom values
        def w_iter(r):
            vals=["1,000","5,000","10,000","20,000","50,000","100,000",
                  "250,000","500,000","1,000,000"]
            cur = f"{self._default_n:,}" if hasattr(self,"_default_n") else "10,000"
            v=tk.StringVar(value=cur)
            cb=ttk.Combobox(r,textvariable=v,values=vals,width=12)
            cb.pack(side="right")
            def on(*a):
                try:
                    self._default_n = int(v.get().replace(",","").replace(" ",""))
                    # Push the new default into the live Simulation page field so
                    # the next run actually uses it.
                    if hasattr(self, "_en") and self._en is not None:
                        self._en.var.set(str(self._default_n))
                    self._save_prefs()
                except: pass
            cb.bind("<<ComboboxSelected>>", on)
            v.trace("w", on)
            tk.Label(r,text="(type any value)",bg=PANEL,fg=MUTED,
                     font=("Helvetica",8)).pack(side="right",padx=(0,8))
        row("Default iterations", w_iter)

        # Random seed
        def w_seed(r):
            v=tk.StringVar(value=str(getattr(self,"_custom_seed","42")))
            e=tk.Entry(r,textvariable=v,width=10,bg=CARD,fg=WHITE,
                       relief="flat",font=("Helvetica",10))
            e.pack(side="right")
            def on(*a):
                try:
                    self._custom_seed=int(v.get())
                    # Push the new seed into the live Simulation page field.
                    if hasattr(self, "_es") and self._es is not None:
                        self._es.var.set(str(self._custom_seed))
                    self._save_prefs()
                except: pass
            v.trace("w",on)
        row("Random seed", w_seed)

        # ── Results display ───────────────────────────────────────────────────
        section("Results display")

        # Decimal places
        def w_dec(r):
            v=tk.StringVar(value=str(getattr(self,"_result_decimals",2)))
            cb=ttk.Combobox(r,textvariable=v,values=["0","1","2","3","4"],
                            width=6,state="readonly")
            cb.pack(side="right")
            def on(e): self._result_decimals=int(v.get())
            cb.bind("<<ComboboxSelected>>",on)
        row("Result decimal places", w_dec)

        # Thousands separator
        def w_sep(r):
            v=tk.BooleanVar(value=getattr(self,"_thousands_sep",True))
            tk.Checkbutton(r,variable=v,bg=PANEL,activebackground=PANEL,
                           command=lambda: setattr(self,"_thousands_sep",v.get())
                           ).pack(side="right")
        row("Thousands separator in results", w_sep)

        # ── About ─────────────────────────────────────────────────────────────
        section("About")
        about=tk.Frame(outer,bg=PANEL,padx=14,pady=12)
        about.pack(fill="x",pady=2)
        about.configure(highlightbackground=BORDER,highlightthickness=1)
        tk.Label(about,text="ProRisk  ·  Monte Carlo Simulation",
                 bg=PANEL,fg=WHITE,font=("Helvetica",11,"bold")).pack(anchor="w")
        tk.Label(about,text="Version 1.0.0",
                 bg=PANEL,fg=MUTED,font=("Helvetica",9)).pack(anchor="w",pady=(2,0))
        tk.Label(about,text=f"© {__import__('datetime').datetime.now().year} ProRisk. All rights reserved.",
                 bg=PANEL,fg=MUTED,font=("Helvetica",9)).pack(anchor="w")

    def _build_account_page(self, parent):
        """Account page — licence info, subscription, sign out."""
        outer=tk.Frame(parent,bg=BG); outer.pack(fill="both",expand=True,padx=24,pady=20)

        tk.Label(outer,text="Account",bg=BG,fg=WHITE,
                 font=("Helvetica",17,"bold")).pack(anchor="w")
        tk.Label(outer,text="Your licence and subscription details",
                 bg=BG,fg=MUTED,font=("Helvetica",10)).pack(anchor="w",pady=(2,18))

        # ── Licence card ──────────────────────────────────────────────────────
        card=tk.Frame(outer,bg=PANEL,padx=18,pady=16)
        card.pack(fill="x",pady=(0,12))
        card.configure(highlightbackground=TEAL,highlightthickness=1)

        top_row=tk.Frame(card,bg=PANEL); top_row.pack(fill="x",pady=(0,10))
        tk.Label(top_row,text="✓  Active Licence",bg=PANEL,fg=GREEN,
                 font=("Helvetica",11,"bold")).pack(side="left")
        tk.Label(top_row,text="ProRisk Full Licence",bg=PANEL,fg=MUTED,
                 font=("Helvetica",9)).pack(side="right",pady=2)

        tk.Frame(card,bg=BORDER,height=1).pack(fill="x",pady=(0,10))

        # Read licence info from the cached token via the client helper. This
        # decodes the licence token payload (authoritative) and the meta dict.
        plan="Quarterly"; expiry="—"; email="—"; days_left=None
        try:
            from license_client import get_subscription_info, get_user_profile
            info = get_subscription_info()
            if info.get("plan"):
                plan = str(info["plan"]).capitalize()
            exp_iso = info.get("expires_at","")
            days_left = info.get("days_left")
            if exp_iso:
                from datetime import datetime
                dt = datetime.fromisoformat(exp_iso.replace("Z","+00:00"))
                # Use %d (cross-platform) and strip a leading zero manually,
                # because %-d is not supported on Windows.
                expiry = dt.strftime("%d %B %Y").lstrip("0")
            try:
                email = get_user_profile().get("email","—") or "—"
            except Exception:
                pass
        except Exception:
            pass

        def info_row(label, value, fg=None):
            r=tk.Frame(card,bg=PANEL); r.pack(fill="x",pady=3)
            tk.Label(r,text=label,bg=PANEL,fg=MUTED,
                     font=("Helvetica",9)).pack(side="left")
            tk.Label(r,text=value,bg=PANEL,fg=fg or WHITE,
                     font=("Helvetica",9,"bold")).pack(side="right")

        info_row("Plan", plan)
        info_row("Expires", expiry)
        if days_left is not None and days_left >= 0:
            _warn = days_left <= 14
            info_row("Days remaining", str(days_left),
                     fg=AMBER if _warn else None)
        if email and email != "—":
            info_row("Account", email)

        # ── Actions ───────────────────────────────────────────────────────────
        tk.Label(outer,text="ACCOUNT ACTIONS",bg=BG,fg=MUTED,
                 font=("Helvetica",8,"bold")).pack(anchor="w",pady=(16,6))
        tk.Frame(outer,bg=BORDER,height=1).pack(fill="x",pady=(0,8))

        def action_btn(label, cmd, danger=False):
            fg_c = RED if danger else TEAL
            f=tk.Frame(outer,bg=PANEL,padx=14,pady=11,cursor="hand2")
            f.pack(fill="x",pady=2)
            f.configure(highlightbackground=BORDER,highlightthickness=1)
            tk.Label(f,text=label,bg=PANEL,fg=fg_c,
                     font=("Helvetica",10)).pack(side="left")
            tk.Label(f,text="›",bg=PANEL,fg=MUTED,
                     font=("Helvetica",14)).pack(side="right")
            for w in (f,)+tuple(f.winfo_children()):
                w.bind("<Button-1>",lambda e,c=cmd: c())
            def _enter(e):
                f.config(bg=CARD)
                for w in f.winfo_children(): w.config(bg=CARD)
            def _leave(e):
                f.config(bg=PANEL)
                for w in f.winfo_children(): w.config(bg=PANEL)
            f.bind("<Enter>",_enter); f.bind("<Leave>",_leave)

        import webbrowser
        action_btn("Support & documentation",
                   lambda: webbrowser.open("https://prorisk-analytics.netlify.app/support.html"))
        action_btn("Visit prorisk-analytics.netlify.app",
                   lambda: webbrowser.open("https://prorisk-analytics.netlify.app"))
        action_btn("Sign out & deactivate this device",
                   self._sign_out, danger=True)

    def _sign_out(self):
        """Sign out: clear cached licence token and close the app.
        On next launch, the activation dialog appears so the user can sign in
        with a different account — which handles device transfers cleanly.
        """
        from tkinter import messagebox
        confirm = messagebox.askyesno(
            "Sign out",
            "Signing out will deactivate ProRisk on this device.\n\n"
            "You can sign in again on this machine or a new machine "
            "using your account credentials.\n\n"
            "Sign out now?",
            icon="question",
        )
        if not confirm:
            return
        # Clear the cached licence token and state using the client's own method
        try:
            from license_client import _clear_license
            _clear_license()
        except Exception:
            pass
        # Close the app — next launch shows the login dialog
        self.destroy()

    def _left(self,parent):
        # Clear stale row references — the old row widgets were destroyed when
        # the content area was rebuilt. The underlying data (self._inputs etc.)
        # is untouched; _repopulate_model_rows() rebuilds the rows afterwards.
        self._irows=[]; self._orows=[]; self._tsrows=[]
        outer=tk.Frame(parent,bg=PANEL,width=395)
        outer.grid(row=0,column=0,sticky="nsew",padx=(0,8),pady=4)
        outer.pack_propagate(False); outer.grid_propagate(False)
        # ── Footer fixed at bottom of left panel 
        foot=tk.Frame(outer,bg=PANEL,highlightbackground=BORDER,highlightthickness=1)
        foot.pack(side="bottom",fill="x")
        inner=tk.Frame(foot,bg=PANEL,padx=10,pady=8); inner.pack(fill="x")
        self._br=Btn(inner,"▶   Run Simulation",cmd=self._run,accent=True)
        self._br.pack(fill="x",pady=(0,8))
        grid=tk.Frame(inner,bg=PANEL); grid.pack(fill="x")
        grid.columnconfigure(0,weight=1); grid.columnconfigure(1,weight=1)
        self._be=Btn(grid,"⬇   Export - New File",cmd=self._export)
        self._be.grid(row=0,column=0,padx=(0,3),pady=2,sticky="ew")
        self._be.config(state="disabled")
        self._be2=Btn(grid,"⬇   Write into Existing File",cmd=self._export_inject)
        self._be2.grid(row=0,column=1,padx=(3,0),pady=2,sticky="ew")
        self._be2.config(state="disabled")
        self._be3=Btn(grid,"⚙   Write to Linked Cells",cmd=self._write_linked_cells)
        self._be3.grid(row=1,column=0,padx=(0,3),pady=2,sticky="ew")
        self._be3.config(state="disabled")
        self._be4=Btn(grid,"📋  Generate Report",cmd=self._generate_report)
        self._be4.grid(row=1,column=1,padx=(3,0),pady=2,sticky="ew")
        self._be4.config(state="disabled")
        Btn(grid,"🔍  Distribution Gallery",cmd=self._open_gallery
            ).grid(row=2,column=0,padx=(0,3),pady=2,sticky="ew")
        Btn(grid,"⟳   Clear All",cmd=self._clear,danger=True
            ).grid(row=2,column=1,padx=(3,0),pady=2,sticky="ew")
        # ── Scrollable content above footer 
        vsb=ttk.Scrollbar(outer,orient="vertical"); vsb.pack(side="right",fill="y")
        self._lc=tk.Canvas(outer,bg=PANEL,bd=0,highlightthickness=0,yscrollcommand=vsb.set)
        self._lc.pack(side="left",fill="both",expand=True); vsb.config(command=self._lc.yview)
        left=tk.Frame(self._lc,bg=PANEL)
        wid=self._lc.create_window((0,0),window=left,anchor="nw")
        left.bind("<Configure>",lambda e:self._lc.configure(scrollregion=self._lc.bbox("all")))
        self._lc.bind("<Configure>",lambda e:self._lc.itemconfig(wid,width=e.width))
        # Smart scroll router (replaces bind_all hijack)
        self._bind_main_scroll()
        # Re-assert the global scroll binding whenever the main window regains
        # focus. Child dialogs that bind/unbind the wheel can otherwise leave the
        # main scroll handler detached, which is why scrolling stopped working
        # after opening a dialog. This self-heals it.
        self.bind("<FocusIn>", lambda e: self._bind_main_scroll())
        self._l=left

        # (Progress bar lives in right panel — see ResultsPanel)

        # ── Model name + save/load
        _shdr(left,"Model")
        mf=tk.Frame(left,bg=PANEL,padx=10,pady=4); mf.pack(fill="x",pady=(0,2))
        _lbl(mf,"Name:",fg=MUTED).pack(side="left")
        # Preserve the name across panel rebuilds. _left() runs every time the
        # user navigates back to the Simulation page, creating a fresh entry —
        # so we seed it from the persisted value rather than a default, and
        # keep that value in sync as the user types.
        _saved_name = getattr(self, "_model_name_value", "")
        self._model_name=_entry(mf,22,_saved_name); self._model_name.pack(side="left",padx=6)
        # Placeholder: show a greyed prompt when empty so it is obvious the
        # field needs a real name (rather than defaulting to a fake one).
        _PLACEHOLDER = "Name your model\u2026"
        def _mn_show_placeholder():
            if not self._model_name.get().strip():
                self._model_name.delete(0, "end")
                self._model_name.insert(0, _PLACEHOLDER)
                self._model_name.config(fg="#9AA7B4")
        def _mn_focus_in(_e=None):
            if self._model_name.get() == _PLACEHOLDER:
                self._model_name.delete(0, "end")
                self._model_name.config(fg=WHITE)
        def _mn_focus_out(_e=None):
            _mn_show_placeholder()
        if not _saved_name.strip():
            _mn_show_placeholder()
        self._model_name.bind("<FocusIn>", _mn_focus_in)
        self._model_name.bind("<FocusOut>", _mn_focus_out)
        # Keep the persisted value in sync, but never store the placeholder text.
        def _mn_sync(*_):
            v = self._model_name.get()
            self._model_name_value = "" if v == _PLACEHOLDER else v
        self._model_name.var.trace_add("write", _mn_sync)
        mb=tk.Frame(left,bg=PANEL); mb.pack(fill="x",padx=10,pady=(0,10))
        mb.columnconfigure((0,1),weight=1)
        Btn(mb,"💾  Save Model",cmd=self._save_model,sm=True
            ).grid(row=0,column=0,padx=(0,3),sticky="ew")
        Btn(mb,"📂  Load Model",cmd=self._load_model,sm=True
            ).grid(row=0,column=1,padx=(3,0),sticky="ew")

        # Inputs
        _shdr(left,"Inputs")
        self._if=tk.Frame(left,bg=PANEL); self._if.pack(fill="x",padx=10)
        self._nil=_lbl(left,"No inputs yet — add one below, or fit from a spreadsheet.",
                       fg=MUTED); self._nil.pack(anchor="w",padx=14,pady=3)
        inp_btn_row=tk.Frame(left,bg=PANEL); inp_btn_row.pack(fill="x",padx=10,pady=(3,8))
        Btn(inp_btn_row,"+ Add Input",cmd=self._add_inp_blank,sm=True).pack(side="left")
        Btn(inp_btn_row,"⚡ Fit from Spreadsheet",cmd=self._open_bulk_fit,sm=True,
            accent=True).pack(side="left",padx=(6,0))

        # Outputs
        _shdr(left,"Outputs")
        self._of=tk.Frame(left,bg=PANEL); self._of.pack(fill="x",padx=10)
        self._nol=_lbl(left,"No outputs yet — add one to combine your inputs.",
                       fg=MUTED); self._nol.pack(anchor="w",padx=14,pady=3)
        Btn(left,"+ Add Output",cmd=self._add_out_blank,sm=True).pack(anchor="w",padx=10,pady=(3,8))

        # Time Series
        _shdr(left,"Time Series")
        ts_info=tk.Frame(left,bg=CARD,padx=8,pady=5); ts_info.pack(fill="x",padx=10,pady=(0,4))
        _lbl(ts_info,"Model time series data and use forecast uncertainty as simulation inputs.",
             fg=MUTED).pack(anchor="w")
        self._tsf=tk.Frame(left,bg=PANEL); self._tsf.pack(fill="x",padx=10)
        self._nts=_lbl(left,"No time series yet.",fg=MUTED); self._nts.pack(anchor="w",padx=14,pady=3)
        Btn(left,"+ Add Time Series",cmd=self._add_ts_blank,sm=True).pack(anchor="w",padx=10,pady=(3,8))

        # Settings
        _shdr(left,"Settings")
        sf=tk.Frame(left,bg=CARD,padx=8,pady=8); sf.pack(fill="x",padx=10,pady=(0,6))
        sf.columnconfigure((0,1),weight=1)
        def _sf(lbl,default,r,c):
            f=tk.Frame(sf,bg=CARD); f.grid(row=r,column=c,padx=3,pady=2,sticky="ew")
            _lbl(f,lbl,fg=MUTED).pack(anchor="w")
            e=_entry(f,11,default); e.pack(fill="x",pady=(2,0)); return e
        _init_n    = getattr(self, "_sim_n_value", None) or getattr(self, "_default_n", 10000)
        _init_seed = getattr(self, "_sim_seed_value", None) or getattr(self, "_custom_seed", 42)
        self._en=_sf("Simulations",_init_n,0,0)
        self._es=_sf("Random Seed",_init_seed,0,1)
        # Keep the typed values alive across panel rebuilds (navigation destroys
        # and recreates these fields; without this they reset to the defaults
        # and a 50,000-iteration run would silently revert to 10,000).
        self._en.var.trace_add("write",
            lambda *_: setattr(self, "_sim_n_value", self._en.var.get()))
        self._es.var.trace_add("write",
            lambda *_: setattr(self, "_sim_seed_value", self._es.var.get()))
        ft=tk.Frame(sf,bg=CARD); ft.grid(row=1,column=0,columnspan=2,padx=3,pady=2,sticky="ew")
        _lbl(ft,"Sensitivity method:",fg=MUTED).pack(anchor="w")
        self._tv=tk.StringVar(value=getattr(self, "_sim_method_value", "Spearman (rank)"))
        self._tv.trace_add("write",
            lambda *_: setattr(self, "_sim_method_value", self._tv.get()))
        _combo(ft,self._tv,["Spearman (rank)","Pearson (linear)"],width=22).pack(anchor="w",pady=(2,0))

        # Scenarios
        _shdr(left,"Scenarios")
        sc_info=tk.Frame(left,bg=CARD,padx=8,pady=6)
        sc_info.pack(fill="x",padx=10,pady=(0,4))
        _lbl(sc_info,
             "Run the same model with different input assumptions side by side.",
             fg=MUTED).pack(anchor="w")
        self._sc_frame=tk.Frame(left,bg=PANEL)
        self._sc_frame.pack(fill="x",padx=10)
        self._no_sc_lbl=_lbl(left,"No scenarios yet.",fg=MUTED)
        self._no_sc_lbl.pack(anchor="w",padx=14,pady=2)
        sc_btns=tk.Frame(left,bg=PANEL); sc_btns.pack(fill="x",padx=10,pady=(3,8))
        sc_btns.columnconfigure((0,1),weight=1)
        Btn(sc_btns,"+ Add Scenario",cmd=self._add_scenario,sm=True
            ).grid(row=0,column=0,padx=(0,3),sticky="ew")
        self._btn_run_sc=Btn(sc_btns,"▶ Run Scenarios",cmd=self._run_scenarios,
                              sm=True,accent=True)
        self._btn_run_sc.grid(row=0,column=1,padx=(3,0),sticky="ew")
        self._btn_run_sc.config(state="disabled")

        # Correlation
        _shdr(left,"Correlation")
        cf=tk.Frame(left,bg=CARD,padx=8,pady=8); cf.pack(fill="x",padx=10,pady=(0,6))
        _lbl(cf,"Set Spearman rank correlation between stochastic inputs.",fg=MUTED).pack(anchor="w")
        _lbl(cf,"Only non-constant inputs are listed.",fg=MUTED).pack(anchor="w",pady=(0,6))
        Btn(cf,"Open Correlation Matrix",cmd=self._open_corr,sm=True,accent=False
            ).pack(anchor="w")
        self._corr_matrix=None; self._corr_vars=[]

        # Export
        _shdr(left,"Export")
        ef=tk.Frame(left,bg=CARD,padx=8,pady=8); ef.pack(fill="x",padx=10,pady=(0,6))
        self._xi=self._chk(ef,"Input statistics",True)
        self._xo=self._chk(ef,"Output statistics",True)
        self._xt=self._chk(ef,"Tornado / Sensitivity",True)
        self._xs=self._chk(ef,"Raw samples (1000 rows)",False)
        tk.Frame(ef,bg=BORDER,height=1).pack(fill="x",pady=4)
        _lbl(ef,"Theme:").pack(anchor="w")
        self._xth=tk.StringVar(value="Navy")
        _combo(ef,self._xth,["Navy","Teal","Slate","Carbon","Minimal"],width=12).pack(anchor="w",pady=(2,4))
        _lbl(ef,"Number format:").pack(anchor="w")
        self._xf=tk.StringVar(value="auto")
        _combo(ef,self._xf,["auto","scientific","fixed"],width=12).pack(anchor="w",pady=(2,0))

        # Export & actions


    def _bind_main_scroll(self):
        """(Re)attach the global mouse-wheel scroll router to the main window.
        Safe to call repeatedly; used on init and on FocusIn so child dialogs
        that touch wheel bindings cannot permanently break scrolling."""
        try:
            self.bind_all("<MouseWheel>", self._on_scroll)
            self.bind_all("<Button-4>",   self._on_scroll)
            self.bind_all("<Button-5>",   self._on_scroll)
        except Exception:
            pass

    def _on_scroll(self, event):
        """Route scroll to whichever panel the mouse is over.

        Handles both mouse wheels (delta in steps of 120) and trackpad
        two-finger scrolling (many small deltas). For small deltas we must
        not floor to 0, or trackpad scrolling does nothing — so we keep the
        sign and use a minimum step of 1 line.
        """
        if event.num == 4:     delta = -1
        elif event.num == 5:   delta =  1
        else:
            raw = event.delta
            if raw == 0:
                return
            # Mouse wheel: |delta| is a multiple of 120 → 1 line per notch.
            # Trackpad: |delta| is small → still move at least 1 line.
            steps = raw / 120.0
            if abs(steps) >= 1:
                delta = int(-steps)
            else:
                delta = -1 if raw > 0 else 1

        widget = event.widget
        while widget:
            wclass = widget.winfo_class()
            # Treeview handles its own scrolling
            if wclass == "Treeview":
                widget.yview_scroll(delta, "units")
                return
            # Canvas — scroll only if it has actual content
            if wclass == "Canvas":
                try:
                    if widget.yview() != (0.0, 1.0):
                        widget.yview_scroll(delta, "units")
                        return
                except Exception:
                    pass
            # Frame — search children for something scrollable
            if wclass in ("Frame", "Labelframe"):
                target = _find_scrollable(widget)
                if target:
                    target.yview_scroll(delta, "units")
                    return
            try:
                widget = widget.master
            except Exception:
                break

        # Fallback: scroll the left panel
        self._lc.yview_scroll(delta, "units")

    def _right(self,parent,col=1):
        self._rp=ResultsPanel(parent,app=self)
        self._rp.grid(row=0,column=col,sticky="nsew",pady=4)


    def _statusbar(self):
        b=tk.Frame(self,bg=TEAL2,height=20); b.pack(fill="x",side="bottom"); b.pack_propagate(False)
        self._sv=tk.StringVar(value="Ready - define inputs, add outputs, run.")
        tk.Label(b,textvariable=self._sv,bg=TEAL2,fg="#FFFFFF",font=FSL,anchor="w",padx=10).pack(fill="both")

    # ── Input management 
    def _open_bulk_fit(self):
        if self._data is None or len(getattr(self._data, "columns", [])) == 0:
            messagebox.showwarning("No Spreadsheet Loaded",
                "Load a CSV or Excel file first, then use Fit from Spreadsheet "
                "to turn its columns into inputs.")
            return
        BulkFitDialog(self)

    def _add_inp_blank(self):
        inp=InputDef(name="",source="manual",dist_name="Normal",params=[0.0,1.0])
        self._inputs.append(inp)
        row = self._make_irow(inp)
        self._on_changed()
        # Open the editor right away so the user can configure the new input
        # without an extra click on the pencil.
        try:
            DistParamEditor(self, inp, self._data,
                            on_save=lambda _:(row.refresh() if row else None,
                                              self._on_changed()))
        except Exception:
            pass

    def _make_irow(self,inp):
        if self._nil.winfo_ismapped(): self._nil.pack_forget()
        r=InputRow(self._if,self,inp); r.pack(fill="x",pady=2); self._irows.append(r)
        return r

    def _del_input(self,row):
        self._inputs.remove(row.inp); row.destroy(); self._irows.remove(row)
        if not self._inputs: self._nil.pack(anchor="w",padx=4,pady=3)
        self._on_changed()

    # ── Output management 
    def _add_out_blank(self):
        out=OutputDef(name="",formula="")
        out.var_name=""
        input_names=[i.name for i in self._inputs]
        avail=input_names+[o.name for o in self._outputs]
        OutEditDlg(self,out,avail,on_save=self._finish_add_out,
                   input_names=input_names)

    def _finish_add_out(self,out):
        if not hasattr(out,"var_name"): out.var_name=""
        self._outputs.append(out)
        if self._nol.winfo_ismapped(): self._nol.pack_forget()
        r=OutputRow(self._of,self,out); r.pack(fill="x",pady=2); self._orows.append(r)
        self._on_changed()

    def _del_output(self,row):
        self._outputs.remove(row.out); row.destroy(); self._orows.remove(row)
        if not self._outputs: self._nol.pack(anchor="w",padx=4,pady=3)
        # Was missing: deleting an output is a model change like any other, so
        # it must flag unsaved work and refresh the convergence button.
        self._on_changed()

    def _on_changed(self):
        # The model was edited: flag it as having unsaved changes so closing
        # the app offers to save. This is the one choke point every add, edit
        # and delete already routes through.
        self._mark_dirty()
        # Convergence runs its own simulations from the model definition, so it
        # does NOT require a prior "Run Simulation". Enable it as soon as the
        # model has at least one input and one output.
        try:
            has_model = bool(self._inputs) and bool(self._outputs)
            self._rp._cv_run_btn.config(state="normal" if has_model else "disabled")
        except Exception:
            pass

    # ── Time Series management 
    def _add_ts_blank(self):
        ts = TimeSeriesDef(name=f"TS{len(self._tseries)+1}")
        TimeSeriesDialog(self, ts, on_save=self._finish_add_ts)

    def _finish_add_ts(self, ts):
        if not hasattr(ts,"var_name"): ts.var_name=ts.name
        self._tseries.append(ts)
        if self._nts.winfo_ismapped(): self._nts.pack_forget()
        r = TimeSeriesRow(self._tsf, self, ts)
        r.pack(fill="x", pady=2); self._tsrows.append(r)
        self._ts_on_saved(ts)

    def _ts_on_saved(self, ts):
        """Called after fit — register/update the MC InputDef and refresh the tab."""
        # Remove old InputDef for this TS if it exists
        self._inputs = [i for i in self._inputs
                        if getattr(i,"_ts_source","") != ts.name]
        self._irows  = [r for r in self._irows
                        if getattr(r.inp,"_ts_source","") != ts.name]
        for w in self._if.winfo_children():
            if getattr(getattr(w,"inp",None),"_ts_source","") == ts.name:
                w.destroy()
        # Create a new InputDef backed by the fitted TS distribution
        if ts.mc_dist_name:
            inp = InputDef(name=ts.name, source="manual",
                           dist_name=ts.mc_dist_name,
                           params=list(ts.mc_dist_params or [0,1]))
            inp._ts_source = ts.name   # marker
            inp.description = f"Forecast distribution from {ts.model_type} model"
            self._inputs.append(inp)
            self._make_irow(inp)
        # Refresh TS tab
        self._rp._tts.load_series(self._tseries)

    def _del_ts(self, row):
        ts = row.ts
        self._tseries.remove(ts)
        row.destroy(); self._tsrows.remove(row)
        if not self._tseries: self._nts.pack(anchor="w",padx=4,pady=3)
        # Remove its InputDef
        self._inputs = [i for i in self._inputs
                        if getattr(i,"_ts_source","") != ts.name]
        self._irows  = [r for r in self._irows
                        if getattr(r.inp,"_ts_source","") != ts.name]
        for w in self._if.winfo_children():
            if getattr(getattr(w,"inp",None),"_ts_source","") == ts.name:
                w.destroy()
        if not self._inputs: self._nil.pack(anchor="w",padx=4,pady=3)
        self._rp._tts.load_series(self._tseries)

    # ── Scenario management 
    def _add_scenario(self):
        idx   = len(self._scenarios)
        color = SCENARIO_COLORS[idx % len(SCENARIO_COLORS)]
        sc    = Scenario(name=f"Scenario {idx+1}", color=color)
        ScenarioEditDialog(self, sc, self._inputs,
                           on_save=lambda: self._finish_add_scenario(sc))

    def _finish_add_scenario(self, sc):
        self._scenarios.append(sc)
        self._refresh_scenario_bars()
        self._btn_run_sc.config(state="normal")

    def _del_scenario(self, bar):
        self._scenarios.remove(bar.sc)
        bar.destroy()
        self._sc_bars.remove(bar)
        if not self._scenarios:
            self._no_sc_lbl.pack(anchor="w", padx=14, pady=2)
            self._btn_run_sc.config(state="disabled")

    def _refresh_scenario_bars(self):
        for b in self._sc_bars:
            b.destroy()
        self._sc_bars.clear()
        if not self._scenarios:
            self._no_sc_lbl.pack(anchor="w", padx=14, pady=2)
            return
        if self._no_sc_lbl.winfo_ismapped():
            self._no_sc_lbl.pack_forget()
        for i, sc in enumerate(self._scenarios):
            bar = ScenarioBar(self._sc_frame, self, sc, i)
            bar.pack(fill="x", pady=2)
            self._sc_bars.append(bar)

    def _run_scenarios(self):
        if not self._scenarios:
            messagebox.showwarning("No Scenarios","Add at least one scenario first.")
            return
        if not self._inputs or not self._outputs:
            messagebox.showwarning("No Model","Define inputs and outputs first.")
            return
        if not self._result:
            messagebox.showwarning("Run Base First",
                "Run the base simulation first so we have a baseline to compare against.")
            return
        try:
            n_mc = int(self._en.var.get())
        except ValueError:
            n_mc = 10_000

        self._btn_run_sc.config(state="disabled",text="Running…")
        self._status(f"Running {len(self._scenarios)} scenario(s)…")
        inputs_snap   = list(self._inputs)
        outputs_snap  = list(self._outputs)
        scenarios_snap= list(self._scenarios)

        _run_in_thread(self,
            lambda: run_scenarios(
                base_inputs  = inputs_snap,
                outputs      = outputs_snap,
                scenarios    = scenarios_snap,
                n_mc         = n_mc,
                include_base = True,
                corr_matrix  = self._corr_matrix,
                corr_vars    = self._corr_vars if self._corr_vars else None,
            ),
            on_done=self._on_scenarios_done,
            on_err=self._on_scenarios_err)

    def _on_scenarios_done(self, sc_data):
        self._sc_result = sc_data
        self._btn_run_sc.config(state="normal", text="▶ Run Scenarios")
        out_names = [o.name for o in self._outputs]
        self._rp.load_scenarios(sc_data["comparison"], out_names)
        # Switch to Scenarios tab automatically
        try:
            nb = self._rp._nb
            for i in range(nb.index("end")):
                if nb.tab(i,"text") == "Scenarios":
                    nb.select(i); break
        except Exception:
            pass
        n_sc = len(sc_data["scenarios"])
        self._status(f"✔  {n_sc} scenario(s) complete — see Scenarios tab")


    # ── Error display ─────────────────────────────────────────────────────────
    def _show_error(self, title: str, msg: str, tb: str = ""):
        """
        Show a clean user-facing error dialog.
        The raw traceback is written to stderr (visible in the terminal / log)
        and is available via a collapsible 'Show details' button so it never
        clutters the normal UI but is always accessible for bug reports.
        """
        import sys, tkinter as _tk
        # Always log full traceback to stderr for developers
        if tb:
            print(f"\n[ProRisk ERROR] {title}\n{tb}", file=sys.stderr, flush=True)

        dlg = _tk.Toplevel(self)
        dlg.title(title)
        dlg.configure(bg=PANEL)
        dlg.resizable(False, False)
        dlg.grab_set()

        # Icon + message
        top = _tk.Frame(dlg, bg=PANEL, padx=20, pady=16)
        top.pack(fill="x")
        _tk.Label(top, text="✘", bg=PANEL, fg=RED,
                  font=("Helvetica", 22, "bold")).pack(side="left", padx=(0, 12))
        _tk.Label(top, text=msg, bg=PANEL, fg=WHITE,
                  font=("Helvetica", 10), justify="left",
                  wraplength=380).pack(side="left", fill="x", expand=True)

        # Details section (hidden by default)
        detail_visible = _tk.BooleanVar(value=False)
        detail_frame   = _tk.Frame(dlg, bg=PANEL)
        detail_text    = _tk.Text(detail_frame, bg="#1A1A2E", fg="#A0B4C8",
                                   font=("Courier New", 8), height=12, wrap="none",
                                   relief="flat", state="disabled")
        detail_sb_v = ttk.Scrollbar(detail_frame, orient="vertical",   command=detail_text.yview)
        detail_sb_h = ttk.Scrollbar(detail_frame, orient="horizontal", command=detail_text.xview)
        detail_text.configure(yscrollcommand=detail_sb_v.set, xscrollcommand=detail_sb_h.set)
        detail_sb_v.pack(side="right",  fill="y")
        detail_sb_h.pack(side="bottom", fill="x")
        detail_text.pack(fill="both", expand=True)
        if tb:
            detail_text.config(state="normal")
            detail_text.insert("end", tb)
            detail_text.config(state="disabled")

        def _toggle_details():
            if detail_visible.get():
                detail_frame.pack_forget()
                detail_visible.set(False)
                toggle_btn.config(text="▶  Show details")
                dlg.resizable(False, False)
            else:
                detail_frame.pack(fill="both", expand=True, padx=16, pady=(0,8))
                detail_visible.set(True)
                toggle_btn.config(text="▼  Hide details")
                dlg.resizable(True, True)

        # Buttons
        bot = _tk.Frame(dlg, bg=PANEL, padx=16, pady=10)
        bot.pack(fill="x")
        if tb:
            toggle_btn = Btn(bot, "▶  Show details", cmd=_toggle_details, sm=True)
            toggle_btn.pack(side="left")
        Btn(bot, "OK", cmd=dlg.destroy, accent=True).pack(side="right")
        dlg.wait_window()

    def _on_scenarios_err(self, msg, tb):
        self._btn_run_sc.config(state="normal", text="▶ Run Scenarios")
        self._status(f"✘  Scenario error: {msg}")
        self._show_error("Scenario Error", msg, tb)

    def _open_corr(self):
        stoch=[i for i in self._inputs if i.source!="constant"]
        if len(stoch)<2:
            messagebox.showinfo("Correlation",
                "Need at least 2 non-constant inputs to set correlations.")
            return
        names=[i.name for i in stoch]
        existing=self._corr_matrix if (self._corr_matrix is not None
                  and len(self._corr_matrix)==len(names)) else None
        def _save(mat,vnames):
            self._corr_matrix=mat; self._corr_vars=vnames
            self._status(f"Correlation matrix set for: {', '.join(vnames)}")
        # Pass the input objects too, not just their names: any input fitted
        # from data still carries its original column, so we can MEASURE the
        # real correlation instead of asking the user to guess a number.
        CorrMatrixDialog(self,names,existing,on_save=_save,inputs=stoch)

    # ── Data 
    def _browse(self):
        """Browse for a file. CSV loads immediately. Excel opens a sheet-picker popup."""
        p=filedialog.askopenfilename(title="Load Data",
            filetypes=[("Data files","*.csv *.xlsx *.xls"),("All files","*.*")])
        if not p: return
        try:
            if p.lower().endswith(".csv"):
                # CSV: no sheet concept — load directly, hide Change Sheet button
                self._xl_file=None
                self._xl_fname=""
                self._chg_sheet_btn.pack_forget()
                df=pd.read_csv(p).dropna(how="all")
                self._load_df(df, os.path.basename(p))
            else:
                self._open_xl_with_popup(p)
        except Exception as e:
            messagebox.showerror("File Error", str(e))

    def _open_xl_with_popup(self, path):
        """Open an Excel file and immediately show the sheet-picker popup."""
        xl=pd.ExcelFile(path)
        sheets=xl.sheet_names
        # Keep the ExcelFile alive so the user can switch sheets later
        self._xl_file=xl
        self._xl_fname=os.path.basename(path)
        if len(sheets)==1:
            # Only one sheet — no popup needed, no Change Sheet button
            self._chg_sheet_btn.pack_forget()
            df=xl.parse(sheets[0]).dropna(how="all")
            self._load_df(df, f"{self._xl_fname} [{sheets[0]}]")
        else:
            # Show picker popup, then reveal the Change Sheet button
            SheetPickerDialog(self, sheets,
                on_pick=lambda s: self._switch_sheet(s))
            # Reveal the button for future sheet changes
            self._chg_sheet_btn.pack(side="right", padx=(0,4))

    def _change_sheet_dialog(self):
        """Re-open the sheet-picker popup for the already-loaded Excel file."""
        if not self._xl_file:
            return
        SheetPickerDialog(self, self._xl_file.sheet_names,
            on_pick=lambda s: self._switch_sheet(s))

    def _switch_sheet(self, sheet_name):
        """Load a different sheet from the already-open ExcelFile — no re-browse needed."""
        if not self._xl_file:
            return
        try:
            df=self._xl_file.parse(sheet_name).dropna(how="all")
            self._load_df(df, f"{self._xl_fname} [{sheet_name}]")
        except Exception as e:
            messagebox.showerror("Sheet Error", str(e))

    def _load_df(self, df, label):
        self._data=df
        self._hf.config(text=f"📄 {label} ({len(df):,} rows)", fg=BG)
        for row in self._irows: row.inp.data_col=getattr(row.inp,"data_col","")
        self._status(f"Loaded: {label} - {len(df):,} rows, {len(df.columns)} columns")

    # ── Quick start 
    def _quickstart(self):
        # Start with a clean slate — no placeholder inputs or outputs.
        # The empty-state prompts ("No inputs yet", "No outputs yet") guide the
        # user to the two real actions: + Add Input and ⚡ Fit from Spreadsheet.
        self._status("Ready — click + Add Input, or load a spreadsheet and use "
                     "⚡ Fit from Spreadsheet.")

    def _clean_blank_placeholders(self):
        """Remove blank, untouched placeholder inputs/outputs (e.g. leftover
        quick-start examples) so they do not block a run the user has set up.
        Only runs when the user has at least one real (named) input/output, so
        a half-built model is never stripped."""
        # Inputs: remove blank, manual-source placeholders if real inputs exist
        real_inputs = [i for i in self._inputs if i.name and i.name.strip()]
        if real_inputs:
            for row in list(self._irows):
                inp = row.inp
                blank = not (inp.name and inp.name.strip())
                untouched = blank and getattr(inp, "source", "manual") == "manual"
                if untouched:
                    try:
                        self._del_input(row)
                    except Exception:
                        pass
        # Outputs: remove blank placeholder outputs if real outputs exist
        real_outputs = [o for o in self._outputs if o.name and o.name.strip()]
        if real_outputs:
            for row in list(self._orows):
                out = row.out
                if not (out.name and out.name.strip()):
                    try:
                        self._del_output(row)
                    except Exception:
                        pass

    # ── Run 
    def _run(self):
        if self._running: return
        # Auto-remove untouched blank placeholder inputs/outputs (e.g. leftover
        # quick-start examples) so they do not block a run the user has set up.
        self._clean_blank_placeholders()
        if not self._inputs: messagebox.showwarning("No Inputs","Add at least one input."); return
        if not self._outputs: messagebox.showwarning("No Outputs","Add at least one output."); return
        # ── Name validation — every input and output must have a valid name ───
        bad_inputs  = [(i, _validate_var_name(i.name)[1])
                       for i in self._inputs  if not _validate_var_name(i.name)[0]]
        bad_outputs = [(o, _validate_var_name(o.name)[1])
                       for o in self._outputs if not _validate_var_name(o.name)[0]]
        if bad_inputs:
            first_reason = bad_inputs[0][1]
            # List which inputs are problematic so the user can find them fast.
            labels = []
            for idx, (i, _r) in enumerate(bad_inputs, 1):
                shown = i.name.strip() if i.name and i.name.strip() else "(blank)"
                labels.append(f"   {idx}. {shown}")
            detail = "\n".join(labels[:8])
            if len(bad_inputs) > 8:
                detail += f"\n   ... and {len(bad_inputs)-8} more"
            messagebox.showwarning(
                "Invalid Input Name",
                f"{len(bad_inputs)} input(s) have an invalid name:\n\n"
                f"{detail}\n\n"
                f"Issue: {first_reason}\n\n"
                "Rules: names must start with a letter or underscore, contain only "
                "letters, numbers, and underscores, and cannot be only numbers.\n\n"
                "Click the \u270e button on each input row to fix the name.",
                parent=self)
            return
        if bad_outputs:
            first_reason = bad_outputs[0][1]
            labels = []
            for idx, (o, _r) in enumerate(bad_outputs, 1):
                shown = o.name.strip() if o.name and o.name.strip() else "(blank)"
                labels.append(f"   {idx}. {shown}")
            detail = "\n".join(labels[:8])
            messagebox.showwarning(
                "Invalid Output Name",
                f"{len(bad_outputs)} output(s) have an invalid name:\n\n"
                f"{detail}\n\n"
                f"Issue: {first_reason}\n\n"
                "Rules: names must start with a letter or underscore, contain only "
                "letters, numbers, and underscores, and cannot be only numbers.\n\n"
                "Click the \u270e button on each output row to fix the name.",
                parent=self)
            return
        names=[i.name for i in self._inputs]
        avail_names=list(names)
        for out in self._outputs:
            ok,msg=validate_formula(out.formula,avail_names)
            if not ok: messagebox.showerror("Formula Error",f"Output '{out.name}': {msg}"); return
            # name == var_name; add it so downstream outputs can reference this output
            if out.name not in avail_names: avail_names.append(out.name)
        try:
            n_mc=int(self._en.var.get()); seed=int(self._es.var.get())
        except ValueError:
            messagebox.showerror("Bad Settings","Simulations and Seed must be integers."); return
        method="spearman" if "Spearman" in self._tv.get() else "pearson"
        import ProRisk_engine as _eng; _eng.SEED=seed
        self._running=True; self._br.config(state="disabled",text="Running…")
        self._be.config(state="disabled")
        self._rp.show_progress()
        self._status(f"Simulating {n_mc:,} scenarios × {len(self._outputs)} output(s)…")
        inputs_snap=list(self._inputs); outputs_snap=list(self._outputs)
        # Prime the results panel for streaming: the output selector starts
        # empty and fills one entry at a time as each output finishes.
        self._rp.begin_stream(outputs_snap, inputs_snap, n_mc)
        # Also accumulate streamed partials on the APP itself. This survives the
        # results panel being destroyed when the user switches sidebar pages
        # mid-run, so returning to Simulation shows whatever has finished so far
        # instead of a blank panel until the whole run completes.
        self._partial_result = _eng.SimResult(
            outputs={}, inputs={}, output_stats={}, output_fits={},
            input_stats={}, tornado={}, n_mc=n_mc, n_valid={}, warnings=[])
        self._partial_names = []
        # All UI traffic flows through this queue: the worker thread must never
        # touch Tkinter directly (crashes on Windows with
        # "main thread is not in main loop").
        self._run_q = queue.Queue()
        def worker():
            try:
                def _progress(pct):
                    labels = {
                        5:  "Fitting input distributions…",
                        25: "Sampling inputs…",
                        40: ("Applying correlation…" if self._corr_matrix 
                             else "Preparing outputs…"),
                        100:"Finalising results…",
                    }
                    self._run_q.put(("progress", (pct, labels.get(pct, "Simulating…"))))

                def _output_ready(name, partial):
                    # Stream each finished output to the main thread. The label
                    # tells the user how far through the batch they are.
                    self._run_q.put(("output_ready", (name, partial)))

                # tornado_method is forwarded into the engine so sensitivity is
                # computed on correctly row-aligned (masked) input/output pairs.
                # output_cb streams each output result the moment it is ready.
                result=simulate(inputs=inputs_snap,outputs=outputs_snap,n_mc=n_mc,
                    corr_matrix=self._corr_matrix,
                    corr_vars=self._corr_vars if self._corr_vars else None,
                    progress_cb=_progress,
                    tornado_method=method,
                    output_cb=_output_ready)
                self._run_q.put(("result", result))
            except Exception as ex:
                self._run_q.put(("error", (str(ex), traceback.format_exc())))
        threading.Thread(target=worker,daemon=True).start()
        self._poll_active = True
        self._poll_run()

    def _poll_run(self):
        """Main-thread queue poller for the simulation worker.

        Resilient to the results panel being destroyed/recreated (e.g. the user
        navigates to Settings mid-run): every UI update is guarded so a missing
        widget can never kill the poll loop or leave _running stuck True.
        """
        try:
            while True:
                kind, payload = self._run_q.get_nowait()
                if kind == "progress":
                    pct, lbl = payload
                    self._safe_rp("set_progress", pct, lbl)
                elif kind == "output_ready":
                    name, partial = payload
                    try:
                        self._on_output_ready(name, partial)
                    except Exception:
                        pass   # panel may be absent; result is still accumulating
                elif kind == "result":
                    self._on_result(payload)
                    return
                elif kind == "error":
                    msg, t = payload
                    self._on_err(msg, t)
                    return
        except queue.Empty:
            pass
        if self._running:
            self._poll_active = True
            self.after(100, self._poll_run)
        else:
            self._poll_active = False

    def _safe_rp(self, method, *args, **kwargs):
        """Call a method on the results panel only if it still exists and is
        alive. Returns None silently if the panel was destroyed (e.g. the user
        switched pages)."""
        try:
            rp = getattr(self, "_rp", None)
            if rp is None:
                return None
            # winfo_exists() guards against a destroyed Tk widget
            try:
                if not rp.winfo_exists():
                    return None
            except Exception:
                pass
            return getattr(rp, method)(*args, **kwargs)
        except Exception:
            return None

    def _on_output_ready(self, name, partial):
        """A single output finished computing — stream it into the panel and
        also store it on the app-level accumulator so it survives a page switch."""
        # Record on the app accumulator first (always succeeds, no UI needed).
        try:
            pr = getattr(self, "_partial_result", None)
            if pr is not None:
                pr.outputs[name]      = partial["samples"]
                pr.output_stats[name] = partial["stats"]
                pr.output_fits[name]  = partial["fit"]
                pr.tornado[name]      = partial["tornado"]
                pr.n_valid[name]      = partial["n_valid"]
                if name not in self._partial_names:
                    self._partial_names.append(name)
        except Exception:
            pass
        # Then stream into the live panel (guarded — panel may be gone).
        self._safe_rp("add_output", name, partial)
        idx, total = partial.get("index", 0) + 1, partial.get("total", 1)
        self._safe_rp("set_progress", 40 + int(50 * idx / max(total, 1)),
                      f"Output {idx} of {total} ready — {name}")
        # Light up this output's fit badge as soon as it lands
        fit = partial.get("fit")
        try:
            for row in self._orows:
                if row.out.name == name:
                    row.set_fit(fit.dist_name if fit else None,
                                params=list(fit.params) if fit else None,
                                param_names=list(fit.param_names) if fit else None)
                    break
        except Exception:
            pass

    def _on_result(self,result):
        # ALWAYS record the result and clear the running flag first, before any
        # UI work. This guarantees that even if the user navigated away (results
        # panel destroyed) the run completes cleanly and can be re-displayed and
        # re-run later. Previously a destroyed-widget exception here left
        # _running stuck True, which blocked all future runs.
        self._result=result; self._running=False
        # The run finished — clear the partial accumulator so it can't bleed
        # into a future run or a page-switch restore.
        self._partial_result = None
        self._partial_names = []
        self._safe_rp("set_progress",100,"Done!")
        self._safe_rp("hide_progress")
        try: self._br.config(state="normal",text="▶   Run Simulation")
        except Exception: pass
        for _b in ("_be","_be2","_be3","_be4"):
            try: getattr(self,_b).config(state="normal")
            except Exception: pass
        self._safe_rp("load",result,self._outputs,self._inputs)
        # Update fit badges on output rows (rows may have been rebuilt)
        fits = getattr(result,"output_fits",{}) or {}
        try:
            for row in self._orows:
                fit = fits.get(row.out.name)
                row.set_fit(fit.dist_name if fit else None,
                            params=list(fit.params) if fit else None,
                            param_names=list(fit.param_names) if fit else None)
        except Exception:
            pass
        s=result.output_stats.get(self._outputs[0].name,{}) if self._outputs else {}
        def _f(v):
            if v is None or(isinstance(v,float) and not np.isfinite(v)): return "-"
            try:
                fv=float(v)
                return f"{fv:.4e}" if(abs(fv)<1e-3 or abs(fv)>1e5) and fv!=0 else f"{fv:.4g}"
            except: return str(v)
        try:
            self._status(f"✔  Done - {result.n_mc:,} simulations  ·  "
                         f"{self._outputs[0].name if self._outputs else ''}: "
                         f"median={_f(s.get('P50'))}  P5={_f(s.get('P5'))}  P95={_f(s.get('P95'))}"
                         +(f"  ⚠ {len(result.warnings)} warning(s)" if result.warnings else ""))
        except Exception:
            pass
        if result.warnings:
            try: messagebox.showwarning("Warnings","\n".join(result.warnings))
            except Exception: pass

    def _on_err(self,msg,tb):
        self._running=False
        self._safe_rp("set_progress",0,"Error")
        self._safe_rp("hide_progress")
        try: self._br.config(state="normal",text="▶   Run Simulation")
        except Exception: pass
        try: self._status(f"✘  {msg}")
        except Exception: pass
        try: self._show_error("Simulation Error", msg, tb)
        except Exception: pass

    # ── Export 
    def _export(self):
        if not self._result: return
        p=filedialog.asksaveasfilename(title="Save",defaultextension=".xlsx",
            filetypes=[("Excel","*.xlsx")],initialfile="ProRisk_Results.xlsx")
        if not p: return
        try:
            export_excel(p,self._result,self._inputs,self._outputs,
                         theme=self._xth.get(),num_fmt=self._xf.get(),
                         include_input_stats=self._xi.get(),
                         include_output_stats=self._xo.get(),
                         include_tornado=self._xt.get(),
                         include_raw_samples=1000 if self._xs.get() else 0)
            self._status(f"✔  Exported: {p}")
            messagebox.showinfo("Exported",f"Saved:\n{p}")
        except Exception as e: messagebox.showerror("Export Error",str(e))

    def _export_inject(self):
        if not self._result: return
        WriteToFileDialog(self,
            on_confirm=self._do_inject_export)

    def _do_inject_export(self,target_path,sheet_prefix,on_conflict):
        try:
            export_excel(
                path         = target_path,   # ignored in inject mode
                result       = self._result,
                inputs       = self._inputs,
                outputs      = self._outputs,
                theme        = self._xth.get(),
                num_fmt      = self._xf.get(),
                include_input_stats  = self._xi.get(),
                include_output_stats = self._xo.get(),
                include_tornado      = self._xt.get(),
                include_raw_samples  = 1000 if self._xs.get() else 0,
                target_path  = target_path,
                sheet_prefix = sheet_prefix,
                on_conflict  = on_conflict,
            )
            self._status(f"✔  Results written into: {target_path}")
            messagebox.showinfo("Done",
                f"Results added to:\n{target_path}\n\n"
                f"Your existing sheets were not modified.")
        except Exception as e:
            messagebox.showerror("Export Error",str(e))

    # ── Clear 
    def _write_linked_cells(self):
        """Open the Linked Cells dialog to write P5/P50/P95 into an existing workbook."""
        if not self._result:
            messagebox.showwarning("No Results","Run a simulation first."); return
        LinkedCellsDialog(self, self._result, self._outputs)

    # ── Stress Test 
    def _run_stress_test(self):
        if not self._result: return
        inp_name = self._rp._st_inp_var.get()
        vals_raw = self._rp._st_vals_e.var.get().strip()

        # Parse or auto-generate stress values
        if vals_raw:
            try:
                stress_vals = [float(v.strip()) for v in vals_raw.split(",") if v.strip()]
            except ValueError:
                messagebox.showerror("Bad Values","Enter comma-separated numbers."); return
        else:
            # Auto: 10 values across P5–P95 of that input
            s = self._result.input_stats.get(inp_name, {})
            lo = s.get("P5",  s.get("Min", 0))
            hi = s.get("P95", s.get("Max", 1))
            stress_vals = [lo + i*(hi-lo)/9 for i in range(10)]

        if not stress_vals:
            messagebox.showwarning("No Values","Could not determine stress values."); return

        self._rp._st_run_btn.config(state="disabled", text="Running…")
        self._status(f"Stress testing '{inp_name}' across {len(stress_vals)} values…")
        inputs_snap  = list(self._inputs)
        outputs_snap = list(self._outputs)

        _n_stress = max(2000, int(self._en.var.get())//5)
        _run_in_thread(self,
            lambda: stress_test(
                inputs        = inputs_snap,
                outputs       = outputs_snap,
                target_input  = inp_name,
                stress_values = stress_vals,
                n_mc          = _n_stress,
            ),
            on_done=self._on_stress_done,
            on_err=self._on_stress_err)

    def _on_stress_done(self, st_res):
        self._st_result = st_res
        self._rp._st_run_btn.config(state="normal", text="▶  Run Stress Test")
        tree = self._rp._st_tree
        # Rebuild columns
        sv = st_res["stress_values"]
        def _fv(v):
            try:
                fv=float(v)
                return f"{fv:.4e}" if (abs(fv)<1e-2 or abs(fv)>1e4) and fv!=0 else f"{fv:.4g}"
            except: return str(v)
        cols = ("Output","Statistic",) + tuple(_fv(v) for v in sv)
        tree["columns"] = cols
        tree["show"] = "headings"
        for col in cols:
            tree.heading(col, text=col)
            tree.column(col, width=90 if col not in ("Output","Statistic") else 120,
                         anchor="center")
        tree.column("Output",    anchor="w")
        tree.column("Statistic", anchor="w")
        for item in tree.get_children(): tree.delete(item)
        ri = 0
        for out_name, out_data in st_res["results"].items():
            for stat, vals in out_data.items():
                tag = "e" if ri%2==0 else "o"
                tree.insert("","end", values=(out_name, stat)+tuple(_fv(v) for v in vals),
                            tags=(tag,))
                ri += 1
        # Switch to Stress Test tab
        try:
            nb = self._rp._nb
            for i in range(nb.index("end")):
                if nb.tab(i,"text") == "Stress Test":
                    nb.select(i); break
        except Exception: pass
        self._status(f"✔  Stress test complete — '{st_res['input_name']}' × {len(sv)} values")

    def _on_stress_err(self, msg, tb):
        self._rp._st_run_btn.config(state="normal", text="▶  Run Stress Test")
        self._status(f"✘  Stress test error: {msg}")
        self._show_error("Stress Test Error", msg, tb)

    # ── Convergence 
    def _run_convergence(self):
        if not self._inputs or not self._outputs:
            messagebox.showwarning("No Model","Define inputs and outputs first."); return
        # Convergence builds its own simulations, so it does not need a prior run,
        # but it DOES need every input/output to have a valid name and every
        # output formula to be valid — same gate as Run Simulation.
        bad = [i for i in self._inputs  if not _validate_var_name(i.name)[0]] + \
              [o for o in self._outputs if not _validate_var_name(o.name)[0]]
        if bad:
            messagebox.showwarning(
                "Invalid Names",
                "Every input and output must have a valid name before a "
                "convergence test can run.\n\nClick the ✎ button on any row "
                "marked ⚠ unnamed to fix it.",
                parent=self)
            return
        names = [i.name for i in self._inputs]
        for out in self._outputs:
            ok, msg = validate_formula(out.formula, names)
            if not ok:
                messagebox.showwarning(
                    "Invalid Formula",
                    f"Output '{out.name}': {msg}\n\nFix the formula before "
                    "running a convergence test.", parent=self)
                return
        try:
            tol_pct = float(self._rp._cv_tol_e.var.get())
            cap     = int(self._rp._cv_cap_e.var.get())
        except ValueError:
            messagebox.showerror("Bad Settings",
                "Tolerance must be a number (e.g. 1.0) and the cap must be an integer.")
            return
        if tol_pct <= 0:
            messagebox.showerror("Bad Settings","Tolerance must be greater than 0."); return
        tol = tol_pct / 100.0

        self._rp._cv_run_btn.config(state="disabled", text="Running…")
        self._rp._cv_verdict.config(text="Running — growing sample size until stable…",
                                    fg=MUTED)
        self._status("Convergence analysis — auto-stopping when stable…")
        inputs_snap  = list(self._inputs)
        outputs_snap = list(self._outputs)

        _run_in_thread(self,
            lambda: convergence_analysis(
                inputs  = inputs_snap,
                outputs = outputs_snap,
                tol     = tol,
                max_n   = cap,
            ),
            on_done=self._on_convergence_done,
            on_err=self._on_convergence_err)

    def _on_convergence_done(self, cv_res):
        self._cv_result = cv_res
        self._rp._cv_run_btn.config(state="normal", text="▶  Run Convergence Analysis")
        tree = self._rp._cv_tree
        n_vals = cv_res["n_values"]
        # Skip the bookkeeping keys when listing outputs
        meta_keys = {"n_values","converged","converged_n","tol","max_rel_change"}
        out_names = [k for k in cv_res if k not in meta_keys]
        cols = ("Output","Statistic") + tuple(f"{n:,}" for n in n_vals)
        tree["columns"] = cols
        tree["show"] = "headings"
        for col in cols:
            tree.heading(col, text=col)
            tree.column(col, width=80 if col not in ("Output","Statistic") else 110,
                         anchor="center")
        tree.column("Output",    anchor="w")
        tree.column("Statistic", anchor="w")
        for item in tree.get_children(): tree.delete(item)
        def _fv(v):
            try:
                fv=float(v)
                if not np.isfinite(fv): return "—"
                return f"{fv:.4e}" if (abs(fv)<1e-2 or abs(fv)>1e4) and fv!=0 else f"{fv:.4g}"
            except: return str(v)
        ri = 0
        for out_name in out_names:
            cd = cv_res[out_name]
            for stat in ["P5","P50","P95"]:
                tag = "e" if ri%2==0 else "o"
                tree.insert("","end",
                    values=(out_name, stat)+tuple(_fv(v) for v in cd[stat]),
                    tags=(tag,))
                ri += 1
        # Add a relative-change row (the quantity the stop rule watches)
        rc = cv_res.get("max_rel_change", [])
        rc_disp = []
        for v in rc:
            try:
                fv=float(v)
                rc_disp.append("—" if not np.isfinite(fv) else f"{fv*100:.2f}%")
            except: rc_disp.append("—")
        tree.insert("","end",
            values=("ALL","max change")+tuple(rc_disp),
            tags=("rc",))
        tree.tag_configure("rc", background="#FFF6E5", foreground="#7A5200")

        # ── Verdict banner ────────────────────────────────────────────────────
        if cv_res.get("converged"):
            cn  = cv_res.get("converged_n")
            tol = cv_res.get("tol", 0.01)*100
            self._rp._cv_verdict.config(
                text=f"✔  Converged at {cn:,} samples "
                     f"(P5/Median/P95 all moving < {tol:g}% per step). "
                     f"Use at least {cn:,} iterations for stable results.",
                fg=GREEN)
            self._status(f"✔  Converged at {cn:,} samples")
        else:
            last = n_vals[-1] if n_vals else 0
            self._rp._cv_verdict.config(
                text=f"⚠  Not yet converged at the {last:,}-sample cap. "
                     f"Results are still moving — raise the safety cap, or your "
                     f"model has heavy tails that need more iterations.",
                fg=AMBER)
            self._status(f"⚠  Not converged within {last:,} samples")

        try:
            nb = self._rp._nb
            for i in range(nb.index("end")):
                if nb.tab(i,"text") == "Convergence":
                    nb.select(i); break
        except Exception: pass

    def _on_convergence_err(self, msg, tb):
        self._rp._cv_run_btn.config(state="normal", text="▶  Run Convergence Analysis")
        self._status(f"✘  Convergence error: {msg}")
        self._show_error("Convergence Error", msg, tb)

    # ── Report Generation 
    def _generate_report(self):
        if not self._result:
            messagebox.showwarning("No Results","Run a simulation first."); return
        model_name = self._require_model_name("generate a report for")
        if not model_name:
            return
        import datetime as _dt
        safe_file  = model_name.replace(" ", "_")
        path = filedialog.asksaveasfilename(
            title="Save ProRisk Report",
            defaultextension=".pdf",
            filetypes=[("PDF Report","*.pdf")],
            initialfile=f"{safe_file}_Report.pdf",
        )
        if not path: return
        # Pull the signed-in user's name and organisation so the report is
        # attributed to them. These are cached locally from /auth/me at activation.
        analyst_name = ""; organisation = ""
        try:
            from license_client import get_user_profile
            prof = get_user_profile()
            analyst_name = (prof.get("full_name","") or "").strip()
            organisation = (prof.get("organisation","") or "").strip()
            # If the name was never cached (e.g. user activated before profile
            # caching existed), fall back to the account email so the report is
            # still attributed rather than left blank.
            if not analyst_name:
                analyst_name = (prof.get("email","") or "").strip()
        except Exception:
            pass
        try:
            generate_report(
                path         = path,
                result       = self._result,
                inputs       = self._inputs,
                outputs      = self._outputs,
                model_name   = model_name,
                analyst_name = analyst_name,
                organisation = organisation,
                theme        = self._xth.get(),
                stress_results      = getattr(self,"_st_result",None),
                scenario_results    = getattr(self,"_sc_result",None),
                convergence_results = getattr(self,"_cv_result",None),
            )
            self._status(f"✔  Report saved: {os.path.basename(path)}")
            messagebox.showinfo("Report Saved","Report saved to:\n"+path)
        except Exception as e:
            messagebox.showerror("Report Error", str(e))

    # ── Distribution Gallery 
    def _open_gallery(self):
        DistributionGallery(self)

    def _clean_model_name(self):
        """Return the model name, or empty string if unnamed/placeholder."""
        v = self._model_name.var.get().strip() if hasattr(self, "_model_name") else ""
        if v == "Name your model\u2026":
            v = ""
        if not v:
            v = getattr(self, "_model_name_value", "").strip()
        return v

    def _require_model_name(self, action="save"):
        """Ensure the model has a real name before a named artifact is produced.
        Returns the name if present, or None after prompting the user."""
        name = self._clean_model_name()
        if name:
            return name
        messagebox.showwarning(
            "Name Your Model",
            f"Please give your model a name before you {action} it.\n\n"
            f"Type a name in the \"Name\" field at the top of the model panel.")
        # Put the cursor in the name field to make the next step obvious.
        try:
            self._show_simulation()
            self._model_name.focus_set()
        except Exception:
            pass
        return None

    # ── unsaved-changes tracking ─────────────────────────────────────────────
    def _mark_dirty(self, *_):
        """Call whenever the model changes. Shows a dot in the title bar."""
        if not self._dirty:
            self._dirty = True
            self._refresh_title()

    def _mark_clean(self):
        self._dirty = False
        self._refresh_title()

    def _refresh_title(self):
        base = "ProRisk  ·  Monte Carlo Simulation"
        name = os.path.basename(self._model_path) if self._model_path else None
        bits = []
        if name:
            bits.append(name)
        bits.append(base)
        title = "  —  ".join(bits)
        if self._dirty:
            title = "• " + title      # the universal "unsaved" marker
        try:
            self.title(title)
        except Exception:
            pass

    def _has_model(self):
        return bool(self._inputs or self._outputs)

    def _write_model(self, path, name):
        """The actual write. Shared by Save and Save As."""
        save_model(
            path=path, inputs=self._inputs, outputs=self._outputs,
            settings={"n_mc":self._en.var.get(),"seed":self._es.var.get(),
                      "method":self._tv.get()},
            corr_matrix=self._corr_matrix, corr_vars=self._corr_vars,
            name=name,
        )
        self._model_path = path
        self._mark_clean()

    def _save_current(self):
        """Save to the known path without prompting. Falls back to Save As if
        we have never saved this model. Returns True if the save succeeded."""
        if not self._model_path:
            return self._save_model(_from_prompt=True)
        name = (self._clean_model_name()
                or os.path.splitext(os.path.basename(self._model_path))[0])
        try:
            self._write_model(self._model_path, name)
            self._status(f"✔  Saved: {os.path.basename(self._model_path)}")
            return True
        except Exception as e:
            messagebox.showerror("Save Error", str(e))
            return False

    def _licence_watchdog(self):
        """Enforce subscription expiry while the app is running.

        The startup check only runs once, so a session left open across the
        expiry date used to continue indefinitely, and an offline machine never
        learned its subscription had ended. This re-reads the cached licence
        token every minute — no network required, since days_left is computed
        from the token's own expires_at claim — warns as the date approaches,
        and locks the app once it passes.
        """
        try:
            from license_client import get_subscription_info
            info = get_subscription_info() or {}
            days = info.get("days_left")
        except Exception:
            # Never let a licensing hiccup take down a working session; try
            # again on the next tick.
            self.after(60_000, self._licence_watchdog)
            return

        if days is None:
            self.after(60_000, self._licence_watchdog)
            return

        if days < 0:
            self._licence_expired_lockout()
            return

        # Remind once per day-threshold as expiry approaches.
        if days <= 7 and self._licence_warned_days != days:
            self._licence_warned_days = days
            messagebox.showwarning(
                "Subscription ending",
                f"Your ProRisk subscription expires in {days} "
                f"day{'' if days == 1 else 's'}.\n\n"
                "Renew at prorisk-analytics.netlify.app to avoid interruption.",
                parent=self)

        self.after(60_000, self._licence_watchdog)

    def _licence_expired_lockout(self):
        """Subscription has ended: save-and-exit rather than yank the app away.

        The user is given the chance to save unsaved work first — losing a
        model because a licence lapsed mid-session would be a poor experience
        and is not necessary to enforce the licence.
        """
        try:
            if getattr(self, "_dirty", False):
                if messagebox.askyesno(
                        "Subscription expired",
                        "Your ProRisk subscription has expired.\n\n"
                        "You have unsaved changes. Save your model before "
                        "closing?",
                        parent=self):
                    try:
                        self._save_model()
                    except Exception:
                        pass
            else:
                messagebox.showwarning(
                    "Subscription expired",
                    "Your ProRisk subscription has expired.\n\n"
                    "Please renew at prorisk-analytics.netlify.app to "
                    "continue using ProRisk.",
                    parent=self)
        except Exception:
            pass
        try:
            from license_client import _clear_license
            _clear_license()
        except Exception:
            pass
        self.destroy()

    def _on_close(self):
        """Intercept the window close. Offer to save an unsaved model."""
        # A simulation mid-flight: make sure they meant it.
        if self._running:
            if not messagebox.askyesno(
                    "Simulation running",
                    "A simulation is still running.\n\nClose ProRisk anyway?",
                    parent=self):
                return

        if self._dirty and self._has_model():
            name = (os.path.basename(self._model_path)
                    if self._model_path else "this model")
            answer = messagebox.askyesnocancel(
                "Save before closing?",
                f"You have unsaved changes to {name}.\n\n"
                "Save them before closing ProRisk?",
                parent=self)
            if answer is None:        # Cancel -> stay open
                return
            if answer:                # Yes -> save, and only close if it worked
                if not self._save_current():
                    return            # save failed or was cancelled: stay open
            # No -> fall through and close, discarding changes

        try:
            self._save_prefs()
        except Exception:
            pass
        self.destroy()

    def _save_model(self, _from_prompt=False):
        if not self._inputs and not self._outputs:
            messagebox.showwarning("Nothing to Save","Add inputs and outputs first.")
            return False
        name = self._require_model_name("save")
        if not name:
            return False
        path=filedialog.asksaveasfilename(
            title="Save ProRisk Model",
            defaultextension=".ProRisk",
            filetypes=[("ProRisk model","*.ProRisk"),("All files","*.*")],
            initialfile=f"{name}.ProRisk",
        )
        if not path: return False
        try:
            self._write_model(path, name)
            self._status(f"✔  Saved: {os.path.basename(path)}")
            if not _from_prompt:
                messagebox.showinfo("Saved","Model saved to:\n"+path)
            return True
        except Exception as e:
            messagebox.showerror("Save Error",str(e))
            return False

    def _load_model(self):
        try:
            self._load_model_impl()
        except Exception as e:
            import traceback
            print(f"[ProRisk] Load Model crashed:", file=_sys.stderr)
            traceback.print_exc()
            try:
                messagebox.showerror("Load Error",
                    f"Something went wrong while loading the model:\n\n{e}\n\n"
                    f"This has been logged. If it keeps happening, please "
                    f"share the model file with support.")
            except Exception:
                pass  # even the error dialog failed — nothing more we can do

    def _load_model_impl(self):
        # NOTE: Tk's filetypes pattern requires each extension to be space-
        # separated WITHOUT commas inside a single tuple, e.g. "*.ProRisk
        # *.prorisk" — a malformed pattern can cause askopenfilename to throw
        # silently on some Windows/Tcl builds, which looks exactly like
        # "nothing happens" when the button is clicked. Using two separate
        # filetype entries avoids any ambiguity.
        path = filedialog.askopenfilename(
            title="Open ProRisk Model",
            filetypes=[
                ("ProRisk model", "*.ProRisk"),
                ("ProRisk model (lowercase)", "*.prorisk"),
                ("All files", "*.*"),
            ],
        )
        if not path:
            return  # user cancelled the file dialog — expected, not a bug
        try:
            data = load_model(path)
        except Exception as e:
            import traceback
            print(f"[ProRisk] Load Model failed for: {path}", file=_sys.stderr)
            traceback.print_exc()
            messagebox.showerror("Load Error",
                f"Could not load this model file:\n\n{e}\n\n"
                f"File: {path}")
            return

        has_existing = bool(self._inputs or self._outputs)

        # ── If canvas is empty just load straight in ───────────────────────────
        if not has_existing:
            self._apply_loaded_model(data, path, merge=False)
            return

        # ── Import options dialog ──────────────────────────────────────────────
        imp_name  = data.get("name","") or os.path.splitext(os.path.basename(path))[0]
        n_imp_inp = len(data.get("inputs", []))
        n_imp_out = len(data.get("outputs", []))
        n_cur_inp = len(self._inputs)
        n_cur_out = len(self._outputs)

        dlg = tk.Toplevel(self)
        dlg.title("Import Model")
        dlg.configure(bg=PANEL)
        dlg.resizable(False, False)
        _set_app_icon(dlg)
        # Withdraw immediately so the window doesn't flash blank on Windows
        # while content is being built. We'll deiconify once everything is ready.
        dlg.withdraw()

        # Header
        hdr = tk.Frame(dlg, bg=TEAL2, padx=16, pady=12)
        hdr.pack(fill="x")
        tk.Label(hdr, text="Import Model", bg=TEAL2, fg="#FFFFFF",
                 font=(FONT, 13, "bold")).pack(anchor="w")
        tk.Label(hdr, text=f'"{imp_name}"  \u00b7  {n_imp_inp} inputs  \u00b7  {n_imp_out} outputs',
                 bg=TEAL2, fg="#C8E4F8", font=FSL).pack(anchor="w", pady=(2,0))

        body = tk.Frame(dlg, bg=PANEL, padx=16, pady=14)

        result = [None]

        # Pack the button row at the BOTTOM first, so it always keeps its space
        # and can never be pushed off-screen by the body content above it.
        btn_row = tk.Frame(dlg, bg=PANEL, padx=16, pady=12)
        btn_row.pack(side="bottom", fill="x")

        # Now let the body fill the remaining space between header and buttons.
        body.pack(fill="both", expand=True)

        # Current model info
        info = tk.Frame(body, bg=CARD, highlightbackground=BORDER,
                        highlightthickness=1, padx=12, pady=8)
        info.pack(fill="x", pady=(0, 12))
        tk.Label(info, text="Current model:", bg=CARD, fg=MUTED, font=FSL).pack(anchor="w")
        _cur_name = self._clean_model_name() or "(unnamed)"
        tk.Label(info, text=f"{_cur_name}  \u00b7  "
                            f"{n_cur_inp} inputs  \u00b7  {n_cur_out} outputs",
                 bg=CARD, fg=WHITE, font=(FONT, 10, "bold")).pack(anchor="w")

        # Mode selector
        mode_var = tk.StringVar(value="replace")

        # Preview label — created BEFORE the option builder and the preview
        # function so both can reference it. (Python closures resolve names at
        # call time, but the option rows are created immediately, so the names
        # they capture must already exist in this scope.)
        preview = tk.Label(body, text="", bg=PANEL, fg=TEAL,
                           font=FSL, anchor="w", justify="left")

        def _update_preview(*_):
            if mode_var.get() == "replace":
                preview.config(
                    text=f"Result: {n_imp_inp} inputs · {n_imp_out} outputs",
                    fg=TEAL)
            else:
                existing_names = {i.name for i in self._inputs} | \
                                 {o.name for o in self._outputs}
                imp_names = ([i.name for i in data["inputs"]] +
                             [o.name for o in data["outputs"]])
                clashes = sum(1 for n in imp_names if n in existing_names)
                merged_inp = n_cur_inp + n_imp_inp
                merged_out = n_cur_out + n_imp_out
                clash_note = (f"  ·  {clashes} name clash{'es' if clashes!=1 else ''} "
                              f"will be auto-renamed") if clashes else "  ·  no name clashes"
                preview.config(
                    text=f"Result: {merged_inp} inputs · {merged_out} outputs{clash_note}",
                    fg=TEAL)

        self._opt_cards = {}   # val -> (frame, radio_canvas, title_lbl, desc_lbl)

        def _paint_options():
            sel = mode_var.get()
            for v, (frame, rc, tl, dl) in self._opt_cards.items():
                active = (v == sel)
                fbg = SEL if active else CARD
                bd  = TEAL2 if active else BORDER
                frame.config(bg=fbg, highlightbackground=bd,
                             highlightcolor=bd, highlightthickness=2 if active else 1)
                for w in (tl, dl):
                    w.config(bg=fbg)
                tl.config(fg=TEAL2 if active else WHITE)
                rc.config(bg=fbg)
                rc.delete("all")
                rc.create_oval(3, 3, 17, 17, outline=TEAL2, width=2, fill=fbg)
                if active:
                    rc.create_oval(6, 6, 14, 14, outline="", fill=TEAL2)

        def _make_option(val, title, desc):
            f = tk.Frame(body, bg=CARD, cursor="hand2",
                         highlightbackground=BORDER, highlightthickness=1)
            f.pack(fill="x", pady=4)
            inner = tk.Frame(f, bg=CARD, cursor="hand2", padx=10, pady=8)
            inner.pack(fill="x")
            rc = tk.Canvas(inner, width=20, height=20, bg=CARD,
                           highlightthickness=0, cursor="hand2")
            rc.pack(side="left", padx=(0,10), anchor="n")
            tf = tk.Frame(inner, bg=CARD, cursor="hand2")
            tf.pack(side="left", fill="x", expand=True)
            tl = tk.Label(tf, text=title, bg=CARD, fg=WHITE,
                          font=(FONT, 10, "bold"), cursor="hand2", anchor="w")
            tl.pack(anchor="w")
            dl = tk.Label(tf, text=desc, bg=CARD, fg=MUTED,
                          font=FSL, cursor="hand2", wraplength=380,
                          justify="left", anchor="w")
            dl.pack(anchor="w")
            self._opt_cards[val] = (f, rc, tl, dl)

            def _choose(_e=None):
                mode_var.set(val)
                _paint_options()
                _update_preview()
            for w in (f, inner, rc, tf, tl, dl):
                w.bind("<Button-1>", _choose)

        _make_option("replace",
            "Replace  ·  discard current model",
            "The current model is removed and the imported model is loaded fresh.")
        _make_option("merge",
            "Merge  ·  add to current model",
            "Imported inputs and outputs are appended. Duplicate variable names "
            "are renamed automatically (e.g. Est_exp → Est_exp_2).")
        _paint_options()

        # Now pack the preview label below the options.
        preview.pack(anchor="w", pady=(8,0))

        _update_preview()

        # Bottom buttons (btn_row was packed at the bottom earlier so it stays visible)

        def _export_first():
            dlg.destroy()
            self._save_model()

        def _cancel():
            dlg.destroy()

        def _ok():
            result[0] = mode_var.get()
            dlg.destroy()

        Btn(btn_row, "Export current first", cmd=_export_first).pack(side="left")
        Btn(btn_row, "Cancel", cmd=_cancel).pack(side="right", padx=(6,0))
        Btn(btn_row, "Import", cmd=_ok, accent=True).pack(side="right")

        dlg.bind("<Return>", lambda _: _ok())
        dlg.bind("<Escape>", lambda _: _cancel())

        # All content is built — size to fit the content (with a screen cap) so
        # nothing is clipped, then centre and reveal.
        dlg.update_idletasks()
        px, py = self.winfo_x(), self.winfo_y()
        pw, ph = self.winfo_width(), self.winfo_height()
        dw = 480
        sh = self.winfo_screenheight()
        dh = min(int(sh * 0.9), dlg.winfo_reqheight())
        cx = px + (pw - dw) // 2
        cy = max(0, py + (ph - dh) // 2)
        dlg.geometry(f"{dw}x{dh}+{cx}+{cy}")
        dlg.deiconify()      # reveal now that content is fully laid out
        dlg.grab_set()       # grab after deiconify — safer on Windows
        dlg.focus_set()
        self.wait_window(dlg)

        if result[0] is None:
            return  # cancelled

        self._apply_loaded_model(data, path, merge=(result[0] == "merge"))

    def _apply_loaded_model(self, data, path, merge=False):
        """Apply a loaded model dict to the app — either replacing or merging."""

        if not merge:
            # ── Replace: clear everything first ───────────────────────────────
            for row in list(self._irows): row.destroy()
            for row in list(self._orows):
                try: row.set_fit(None)
                except Exception: pass
                row.destroy()
            self._inputs.clear();  self._outputs.clear()
            self._irows.clear();   self._orows.clear()
            self._result = None
            self._corr_matrix = data["corr_matrix"]
            self._corr_vars   = data["corr_vars"] or []
            self._rp.hide_progress()
            self._be.config(state="disabled"); self._be2.config(state="disabled")
            if not self._nil.winfo_ismapped(): self._nil.pack(anchor="w", padx=4, pady=3)
            if not self._nol.winfo_ismapped(): self._nol.pack(anchor="w", padx=4, pady=3)
            # Restore model name and settings
            self._model_name.var.set(
                data.get("name", "") or
                os.path.splitext(os.path.basename(path))[0])
            s = data.get("settings", {})
            if s.get("n_mc"):   self._en.var.set(str(s["n_mc"]))
            if s.get("seed"):   self._es.var.set(str(s["seed"]))
            if s.get("method"): self._tv.set(s["method"])
            # Load inputs
            for inp in data["inputs"]:
                self._inputs.append(inp); self._make_irow(inp)
            # Load outputs
            for out in data["outputs"]:
                if not hasattr(out, "var_name"): out.var_name = ""
                self._outputs.append(out)
                if self._nol.winfo_ismapped(): self._nol.pack_forget()
                row = OutputRow(self._of, self, out)
                row.pack(fill="x", pady=2); self._orows.append(row)
            n_corr = len(data.get("corr_vars") or [])
            corr_note = f"  ·  correlation ({n_corr} vars)" \
                        if data.get("corr_matrix") is not None else ""
            self._status(f"✔  Loaded: {data.get('name','?')}  "
                         f"({len(self._inputs)} inputs, {len(self._outputs)} outputs{corr_note})")
            corr_msg = "\nCorrelation matrix restored." \
                       if data.get("corr_matrix") is not None else ""
            messagebox.showinfo("Model Loaded",
                "Loaded: "  + str(data.get("name", "?")) + "\n"
                "Saved: "   + str(data.get("saved_at", "?")) + "\n\n"
                + str(len(self._inputs))  + " inputs  ·  "
                + str(len(self._outputs)) + " outputs" + corr_msg)

        else:
            # ── Merge: append, renaming clashes ───────────────────────────────
            existing_names = ({i.name for i in self._inputs} |
                              {o.name for o in self._outputs})

            def _unique(name, taken):
                """Return name unchanged if free, else name_2, name_3, …"""
                if name not in taken:
                    return name
                n = 2
                while f"{name}_{n}" in taken:
                    n += 1
                return f"{name}_{n}"

            renamed = []

            # Merge inputs
            for inp in data["inputs"]:
                new_name = _unique(inp.name, existing_names)
                if new_name != inp.name:
                    renamed.append((inp.name, new_name))
                    inp.name = new_name
                existing_names.add(new_name)
                self._inputs.append(inp); self._make_irow(inp)

            # Merge outputs — also patch formulas for renamed inputs
            for out in data["outputs"]:
                new_name = _unique(out.name, existing_names)
                if new_name != out.name:
                    renamed.append((out.name, new_name))
                    out.name = new_name
                # Patch formula references for any renamed variables
                for old_n, new_n in renamed:
                    if old_n in (out.formula or ""):
                        import re as _re
                        out.formula = _re.sub(
                            r'\b' + _re.escape(old_n) + r'\b',
                            new_n, out.formula)
                existing_names.add(new_name)
                if not hasattr(out, "var_name"): out.var_name = ""
                self._outputs.append(out)
                if self._nol.winfo_ismapped(): self._nol.pack_forget()
                row = OutputRow(self._of, self, out)
                row.pack(fill="x", pady=2); self._orows.append(row)

            imp_name = (data.get("name","") or
                        os.path.splitext(os.path.basename(path))[0])
            rename_note = ""
            if renamed:
                pairs = ", ".join(f"{a} → {b}" for a,b in renamed[:5])
                if len(renamed) > 5:
                    pairs += f" … (+{len(renamed)-5} more)"
                rename_note = f"\n\nRenamed to avoid clashes:\n{pairs}"

            self._status(f"✔  Merged: {imp_name}  "
                         f"({len(self._inputs)} inputs, {len(self._outputs)} outputs total)")
            messagebox.showinfo("Model Merged",
                f"Merged: {imp_name}\n"
                f"Total: {len(self._inputs)} inputs  ·  {len(self._outputs)} outputs"
                + rename_note)

        self._on_changed()

        # _on_changed marks the model dirty, which is correct for an edit but
        # wrong immediately after a load. A REPLACED model exactly matches the
        # file on disk, so it is clean. A MERGED model matches neither file, so
        # it stays dirty and will prompt to save. Order matters: this must run
        # after _on_changed, not before it.
        if not merge:
            self._model_path = path
            self._mark_clean()

    def _clear(self):
        if not messagebox.askyesno("Clear All","Remove all inputs, outputs, and time series?"): return
        for r in list(self._irows): r.destroy()
        for r in list(self._orows):
            try: r.set_fit(None)
            except Exception: pass
            r.destroy()
        for r in list(self._tsrows): r.destroy()
        self._inputs.clear(); self._outputs.clear(); self._tseries.clear()
        self._irows.clear();  self._orows.clear();  self._tsrows.clear()
        self._result=None; self._sc_result=None
        self._st_result=None; self._cv_result=None
        self._nil.pack(anchor="w",padx=4,pady=3)
        self._nol.pack(anchor="w",padx=4,pady=3)
        self._nts.pack(anchor="w",padx=4,pady=3)
        self._be.config(state="disabled"); self._be2.config(state="disabled")
        self._be3.config(state="disabled"); self._be4.config(state="disabled")
        self._rp._tts.load_series([])
        self._rp.hide_progress()
        # A cleared model is a blank slate: no file behind it, nothing unsaved.
        self._model_path = None
        self._mark_clean()
        self._status("Cleared.")

    def _chk(self,p,txt,default):
        var=tk.BooleanVar(value=default)
        tk.Checkbutton(p,text=txt,variable=var,bg=CARD,fg=WHITE,
                       selectcolor=TEAL2,activebackground=CARD,
                       activeforeground=TEAL,font=FSL).pack(anchor="w")
        return var

    def _status(self,msg): self._sv.set(msg)

# ── Write-to-Existing-File Dialog 
class WriteToFileDialog(tk.Toplevel):
    """
    Lets the user browse to an existing Excel file, set a sheet name prefix,
    and choose what to do if that sheet name already exists.
    """
    def __init__(self,master,on_confirm):
        super().__init__(master)
        self.title("Write Results into Existing File")
        try: _set_app_icon(self)
        except Exception: pass
        self.configure(bg=PANEL); self.resizable(False,False); self.grab_set()
        self._on_confirm=on_confirm
        self._path_var=tk.StringVar()
        self._build(); self.wait_window()

    def _build(self):
        p=tk.Frame(self,bg=PANEL,padx=18,pady=14); p.pack(fill="both",expand=True)

        # ── Explanation 
        info=tk.Frame(p,bg=CARD,padx=10,pady=8); info.pack(fill="x",pady=(0,12))
        tk.Label(info,
            text="ProRisk will add result sheets to your file.\nYour existing data and formatting will not be changed.",
            bg=CARD,fg=WHITE,font=FS,justify="left").pack(anchor="w")

        # ── File picker 
        _lbl(p,"Target Excel file:",fg=WHITE,font=FS).pack(anchor="w",pady=(0,3))
        frow=tk.Frame(p,bg=PANEL); frow.pack(fill="x",pady=(0,10))
        path_entry=tk.Entry(frow,textvariable=self._path_var,
                            width=40,bg=INPUT_BG,fg=TEAL,
                            insertbackground=TEAL,relief="flat",
                            font=FM,bd=3)
        path_entry.pack(side="left",fill="x",expand=True)
        Btn(frow,"Browse",cmd=self._browse,sm=True,
            ).pack(side="left",padx=(6,0))

        # ── Sheet name prefix 
        _lbl(p,"Sheet name prefix:",fg=WHITE,font=FS).pack(anchor="w",pady=(0,3))
        _lbl(p, "Result sheets will be named e.g.  MyRun - Net Profit,  MyRun - Inputs",
             fg=MUTED).pack(anchor="w",pady=(0,4))
        self._prefix_e=_entry(p,24,"ProRisk",fg=AMBER)
        self._prefix_e.pack(anchor="w",pady=(0,10))

        # ── Conflict behaviour 
        _lbl(p,"If a sheet with that name already exists:",
             fg=WHITE,font=FS).pack(anchor="w",pady=(0,4))
        self._conflict_var=tk.StringVar(value="timestamp")
        for val,lbl in [
            ("timestamp", "Add timestamp suffix  (e.g. 'ProRisk - Net Profit 0426 14:32')"),
            ("overwrite",  "Overwrite the existing sheet"),
            ("error",      "Cancel and show an error"),
        ]:
            tk.Radiobutton(p,text=lbl,variable=self._conflict_var,value=val,
                           bg=PANEL,fg=WHITE,selectcolor=TEAL2,
                           activebackground=PANEL,activeforeground=TEAL,
                           font=FSL).pack(anchor="w")

        # ── Preview 
        self._preview=_lbl(p,"",fg=MUTED)
        self._preview.pack(anchor="w",pady=(8,0))
        self._path_var.trace_add("write",lambda *_:self._update_preview())
        self._prefix_e.var.trace_add("write",lambda *_:self._update_preview())

        # ── Buttons 
        tk.Frame(p,bg=BORDER,height=1).pack(fill="x",pady=(10,8))
        bot=tk.Frame(p,bg=PANEL); bot.pack(fill="x")
        Btn(bot,"Write Results",cmd=self._confirm,accent=True
            ).pack(side="right",padx=(6,0))
        Btn(bot,"Cancel",cmd=self.destroy).pack(side="right")

    def _browse(self):
        p=filedialog.askopenfilename(
            title="Select target Excel file",
            filetypes=[("Excel files","*.xlsx *.xlsm"),("All files","*.*")])
        if p: self._path_var.set(p)

    def _update_preview(self):
        prefix=self._prefix_e.var.get().strip() or "ProRisk"
        self._preview.config(
            text=f"Sheets will be named:  {prefix} - Inputs,  {prefix} - <OutputName>,  etc.")

    def _confirm(self):
        path=self._path_var.get().strip()
        if not path:
            messagebox.showwarning("No File","Please select a target file.",
                                   parent=self); return
        if not os.path.isfile(path):
            messagebox.showerror("File Not Found",
                                 f"File does not exist:\n{path}",
                                 parent=self); return
        if not path.lower().endswith((".xlsx",".xlsm")):
            messagebox.showerror("Wrong Format",
                                 "Only .xlsx and .xlsm files are supported.",
                                 parent=self); return
        prefix=self._prefix_e.var.get().strip() or "ProRisk"
        conflict=self._conflict_var.get()
        self._on_confirm(path,prefix,conflict)
        self.destroy()


# ── Scenario Row (one row in the scenario manager) 
class ScenarioChart(tk.Canvas):
    """
    Grouped bar chart comparing percentile values across scenarios.
    Each group = one scenario, bars = P5 / P50 / P95 within that scenario.
    """
    def __init__(self, master, **kw):
        super().__init__(master, bg=CARD, highlightthickness=0, **kw)
        self._data   = None   # list of (label, p5, p50, p95)
        self._title  = ""
        _bind_debounced_redraw(self, self._draw)

    def load(self, data, title=""):
        # data: list of (scenario_label, stats_dict)
        self._data  = data
        self._title = title
        self._draw()

    def _draw(self):
        self.delete("all")
        W = self.winfo_width(); H = self.winfo_height()
        if W < 40 or H < 40:
            self.config(bg=CARD); return
        if not self._data:
            self.create_text(W//2, H//2, text="Run scenarios to see comparison",
                             fill=MUTED, font=FSL); return

        LPAD=50; RPAD=20; TPAD=28; BPAD=36
        n     = len(self._data)
        bar_w = max(8, min(32, (W-LPAD-RPAD)//(n*3+n)))
        gap   = bar_w // 2
        group = bar_w*3 + gap*2 + 12

        # Collect all values to set y-axis
        all_vals = []
        for _, s in self._data:
            for k in ("P5","P50","P95"):
                v = s.get(k)
                if v is not None:
                    try: all_vals.append(float(v))
                    except: pass
        if not all_vals: return
        lo = min(0, min(all_vals))
        hi = max(all_vals) * 1.1 if max(all_vals) != 0 else 1

        def _y(v):
            if hi == lo: return TPAD
            return TPAD + (1 - (v - lo)/(hi - lo)) * (H - TPAD - BPAD)

        zero_y = _y(0)
        self.create_line(LPAD, zero_y, W-RPAD, zero_y,
                         fill=BORDER, width=1, dash=(3,3))

        # Title
        self.create_text(W//2, 12, text=self._title,
                         fill=WHITE, font=FS, anchor="n")

        bar_colors = [TEAL, MUTED, AMBER]
        labels_p   = ["P5","P50","P95"]

        for gi, (label, s) in enumerate(self._data):
            gx = LPAD + gi * (group + 8)
            for bi, (key, col) in enumerate(zip(labels_p, bar_colors)):
                v = s.get(key, 0)
                try: fv = float(v)
                except: fv = 0
                x0 = gx + bi*(bar_w+gap)
                x1 = x0 + bar_w
                y0 = _y(fv); y1 = zero_y
                if y0 > y1: y0, y1 = y1, y0
                self.create_rectangle(x0, y0, x1, y1, fill=col, outline="")

            # Group label
            cx = gx + group//2 - gap
            self.create_text(cx, H-BPAD+6, text=label[:14],
                             fill=WHITE, font=FSL, anchor="n")

        # Legend
        lx = W - RPAD - 120
        for i,(lbl,col) in enumerate(zip(labels_p, bar_colors)):
            self.create_rectangle(lx, 8+i*14, lx+10, 18+i*14, fill=col, outline="")
            self.create_text(lx+14, 13+i*14, text=lbl,
                             fill=MUTED, font=FSL, anchor="w")

        # Y-axis labels
        def _fmt(v):
            if abs(v)>=1e4 or (abs(v)<1e-2 and v!=0): return f"{v:.2e}"
            return f"{v:.3g}"
        for frac in (0, 0.25, 0.5, 0.75, 1.0):
            val = lo + frac*(hi-lo)
            yp  = _y(val)
            self.create_text(LPAD-4, yp, text=_fmt(val),
                             fill=MUTED, font=FSL, anchor="e")
            self.create_line(LPAD-2, yp, LPAD+2, yp, fill=MUTED, width=1)


class ScenarioBar(tk.Frame):
    def __init__(self, master, app, sc, idx):
        super().__init__(master, bg=CARD,
                         highlightbackground=BORDER, highlightthickness=1)
        self._app = app; self.sc = sc; self._idx = idx
        self._build()

    def _build(self):
        stripe = tk.Frame(self, bg=self.sc.color, width=4)
        stripe.pack(side="left", fill="y")
        body = tk.Frame(self, bg=CARD)
        body.pack(side="left", fill="x", expand=True, padx=8, pady=5)
        r1 = tk.Frame(body, bg=CARD); r1.pack(fill="x")
        tk.Label(r1, text=self.sc.name, bg=SEL, fg=WHITE,
                 font=("Courier New",10,"bold"), padx=8, pady=2
                 ).pack(side="left")
        n_ov = len(self.sc.overrides)
        tk.Label(r1,
                 text=f"{n_ov} override{'s' if n_ov!=1 else ''}",
                 bg=CARD, fg=MUTED, font=FSL
                 ).pack(side="left", padx=8)
        Btn(r1, "✎", cmd=self._edit, sm=True).pack(side="right", padx=(3,0))
        Btn(r1, "✕", cmd=self._del,  sm=True, danger=True).pack(side="right", padx=2)

    def refresh(self):
        self.destroy()

    def _edit(self):
        ScenarioEditDialog(self._app, self.sc,
                           self._app._inputs,
                           on_save=lambda: self._app._refresh_scenario_bars())

    def _del(self):
        self._app._del_scenario(self)


# ── Scenario Edit Dialog 
class ScenarioEditDialog(tk.Toplevel):
    """
    Shows all inputs. For each one the user can choose:
      - Use base  (no override)
      - Override as manual distribution
      - Override as constant
    """
    def __init__(self, master, sc, base_inputs, on_save):
        super().__init__(master)
        self.title(f"Edit Scenario — {sc.name}")
        try: _set_app_icon(self)
        except Exception: pass
        self.configure(bg=PANEL)
        self.resizable(True, True)
        self.grab_set()
        self._sc         = sc
        self._base_inps  = base_inputs
        self._on_save    = on_save
        self._rows       = []   # list of _ScRow
        self._build()
        self.wait_window()

    def _build(self):
        top = tk.Frame(self, bg=PANEL, padx=14, pady=10)
        top.pack(fill="x")

        # Name + colour
        r0 = tk.Frame(top, bg=PANEL); r0.pack(fill="x", pady=3)
        _lbl(r0, "Scenario name:").pack(side="left")
        self._name_e = _entry(r0, 20, self._sc.name, fg=AMBER)
        self._name_e.pack(side="left", padx=(6,16))
        _lbl(r0, "Colour:").pack(side="left")
        self._col_var = tk.StringVar(value=self._sc.color)
        col_cb = _combo(r0, self._col_var, SCENARIO_COLORS, width=12)
        col_cb.pack(side="left", padx=6)

        _lbl(top,
             "For each input choose whether to use the base value or override it.",
             fg=MUTED).pack(anchor="w", pady=(6,4))

        # Column headers
        hdr = tk.Frame(top, bg=PANEL); hdr.pack(fill="x", pady=(0,2))
        for txt, w in [("Input",120),("Override?",80),("Type",120),("Params / Value",200)]:
            tk.Label(hdr, text=txt, bg=PANEL, fg=MUTED,
                     font=FSL, width=w//8, anchor="w").pack(side="left", padx=4)

        # Scrollable rows
        outer = tk.Frame(self, bg=PANEL)
        outer.pack(fill="both", expand=True, padx=14, pady=4)
        vsb = ttk.Scrollbar(outer, orient="vertical")
        vsb.pack(side="right", fill="y")
        canvas = tk.Canvas(outer, bg=PANEL, bd=0,
                           highlightthickness=0, yscrollcommand=vsb.set,
                           height=300)
        canvas.pack(side="left", fill="both", expand=True)
        vsb.config(command=canvas.yview)
        inner = tk.Frame(canvas, bg=PANEL)
        wid = canvas.create_window((0,0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: canvas.configure(
            scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfig(wid, width=e.width))

        for inp in self._base_inps:
            row = _ScRow(inner, inp, self._sc.overrides.get(inp.name))
            row.pack(fill="x", pady=2)
            self._rows.append(row)

        bot = tk.Frame(self, bg=PANEL, padx=14, pady=8)
        bot.pack(fill="x")
        Btn(bot, "Save", cmd=self._save, accent=True).pack(side="right", padx=(6,0))
        Btn(bot, "Cancel", cmd=self.destroy).pack(side="right")

    def _save(self):
        self._sc.name  = self._name_e.var.get().strip() or self._sc.name
        self._sc.color = self._col_var.get()
        self._sc.overrides.clear()
        for row in self._rows:
            ov = row.get_override()
            if ov is not None:
                self._sc.overrides[ov.name] = ov
        self._on_save()
        self.destroy()


class _ScRow(tk.Frame):
    """One input row inside ScenarioEditDialog."""
    def __init__(self, master, base_inp, existing_override):
        super().__init__(master, bg=CARD,
                         highlightbackground=BORDER, highlightthickness=1)
        self._base = base_inp
        self._build(existing_override)

    def _build(self, existing):
        body = tk.Frame(self, bg=CARD, padx=6, pady=4)
        body.pack(fill="x")

        # Input name
        self._name_lbl = tk.Label(body, text=self._base.name,
                 bg=SEL, fg=WHITE,
                 font=("Courier New",9,"bold"),
                 padx=6, pady=2, width=12, anchor="w")
        self._name_lbl.pack(side="left")
        self._body = body

        # Override toggle
        self._ov_var = tk.BooleanVar(value=(existing is not None))
        tk.Checkbutton(body, text="Override",
                       variable=self._ov_var,
                       bg=CARD, fg=WHITE,
                       selectcolor=TEAL2,
                       activebackground=CARD,
                       font=FSL,
                       command=self._toggle
                       ).pack(side="left", padx=8)

        # Type selector
        self._type_var = tk.StringVar(
            value=("Constant" if (existing and existing.source=="constant")
                   else "Manual dist."))
        self._type_cb = _combo(body, self._type_var,
                               ["Manual dist.","Constant"], width=12)
        self._type_cb.pack(side="left", padx=4)
        self._type_cb.bind("<<ComboboxSelected>>", lambda _: self._toggle())

        # Params entry
        init_val = ""
        if existing:
            if existing.source == "constant":
                init_val = str(existing.constant)
            else:
                init_val = ", ".join(str(round(float(p),4)) for p in existing.params)
        elif self._base.source == "constant":
            init_val = str(self._base.constant)
        else:
            init_val = ", ".join(str(round(float(p),4)) for p in self._base.params)

        self._params_e = _entry(body, 22, init_val, fg=AMBER)
        self._params_e.pack(side="left", padx=4)

        # Dist selector (only for manual)
        dist_init = (existing.dist_name if existing and existing.source=="manual"
                     else self._base.dist_name
                     if self._base.source=="manual" else "Normal")
        self._dist_var = tk.StringVar(value=dist_init)
        self._dist_cb = _combo(body, self._dist_var, DIST_NAMES, width=14)
        self._dist_cb.pack(side="left", padx=4)

        self._toggle()

    def _toggle(self):
        on = self._ov_var.get()
        state = "normal" if on else "disabled"
        self._type_cb.config(state="readonly" if on else "disabled")
        self._params_e.config(state=state)
        is_const = self._type_var.get() == "Constant"
        self._dist_cb.config(
            state="disabled" if (not on or is_const) else "readonly")
        # Visually dim the whole row when it is NOT being overridden, so it is
        # obvious at a glance which inputs are actually changed in this scenario.
        try:
            if on:
                self._name_lbl.config(bg=SEL, fg=WHITE)
                self.config(highlightbackground=TEAL, highlightthickness=1)
                self._body.config(bg=CARD)
            else:
                self._name_lbl.config(bg=BORDER, fg=MUTED)
                self.config(highlightbackground=BORDER, highlightthickness=1)
                self._body.config(bg=PANEL)
        except Exception:
            pass

    def get_override(self):
        if not self._ov_var.get():
            return None
        name = self._base.name
        if self._type_var.get() == "Constant":
            try:
                val = float(self._params_e.var.get())
            except ValueError:
                val = self._base.constant if self._base.source=="constant" else 1.0
            return InputDef(name=name, source="constant", constant=val,
                            unit=self._base.unit)
        else:
            dist_name = self._dist_var.get()
            try:
                params = [float(p.strip())
                          for p in self._params_e.var.get().split(",")]
            except ValueError:
                params = self._base.params if self._base.source=="manual" else [0,1]
            return InputDef(name=name, source="manual",
                            dist_name=dist_name, params=params,
                            unit=self._base.unit)


# ── Linked Output Cells Dialog 
class LinkedCellsDialog(tk.Toplevel):
    """
    Map output statistics to cells in an existing Excel workbook.
    A live spreadsheet preview on the right lets users click a cell
    to fill the address automatically — no blind typing required.
    """
    # The engine computes a full percentile set for every output; expose all of
    # it here, not just the original six. Order runs min -> percentiles -> max,
    # then summary statistics, so the dropdown reads like the Statistics tab.
    STATS     = ["Min", "P0.1", "P5", "P10", "P25",
                 "P50 (Median)", "P75", "P90", "P95", "P99.9", "Max",
                 "Mean", "Std Dev", "Mode", "Custom %…"]
    STAT_KEYS = {"Min":"Min", "P0.1":"P0_1", "P5":"P5", "P10":"P10", "P25":"P25",
                 "P50 (Median)":"P50", "P75":"P75", "P90":"P90", "P95":"P95",
                 "P99.9":"P99_9", "Max":"Max",
                 "Mean":"Mean", "Std Dev":"StdDev", "Mode":"Mode"}
    CUSTOM_STAT = "Custom %…"   # sentinel: value computed live from samples

    PREVIEW_ROWS  = 50   # rows read from the file
    PREVIEW_EXTRA = 20   # blank rows appended below data so users can target cells past the last value
    PREVIEW_COLS  = 20
    SEL_BG       = "#FFD966"

    def __init__(self, master, result, outputs):
        super().__init__(master)
        self.title("Write Results to Linked Cells")
        try: _set_app_icon(self)
        except Exception: pass
        self.configure(bg=PANEL)
        self.geometry("1140x680")
        self.minsize(900, 520)
        self.resizable(True, True)
        self.grab_set()

        self._result         = result
        self._outputs        = outputs
        self._rows           = []
        self._active_row     = None
        self._selected_cell  = None   # (ri, ci, widget, orig_bg) or None
        # Preview state
        self._preview_path   = None
        self._preview_sheet  = None
        self._preview_df     = None
        self._cell_widgets   = {}     # (ri, ci) → (label_widget, orig_bg)

        self._build()
        # Populate default mapping rows AFTER the window is built so
        # _map_inner exists and geometry is stable
        for out in self._outputs:
            for stat in ["P5","P50 (Median)","P95"]:
                self._add_row(out.name, stat, select=False)
        # Select first row quietly
        if self._rows:
            self._set_active(self._rows[0])
        self.wait_window()

    # ─────────────────────────────────────────────────────────────────────────
    def _build(self):
        # ── Top bar ───────────────────────────────────────────────────────────
        top = tk.Frame(self, bg=PANEL, padx=12, pady=8)
        top.pack(side="top", fill="x")

        info = tk.Frame(top, bg=CARD, padx=10, pady=7)
        info.pack(fill="x", pady=(0,8))
        tk.Label(info,
            text="Browse to your Excel file — the sheet appears on the right. "
                 "Click a mapping row to select it, then click any cell in the "
                 "preview to assign that address. "
                 "Blank rows are shown below the last data row so you can target empty cells.",
            bg=CARD, fg=WHITE, font=FS, justify="left", wraplength=900
        ).pack(anchor="w")

        frow = tk.Frame(top, bg=PANEL); frow.pack(fill="x")
        _lbl(frow, "Target file:", fg=MUTED).pack(side="left")
        self._file_var = tk.StringVar()
        tk.Entry(frow, textvariable=self._file_var, width=52,
                 bg=INPUT_BG, fg=TEAL, insertbackground=TEAL,
                 relief="flat", font=FSL, bd=2).pack(side="left", padx=(6,4))
        Btn(frow, "Browse…", sm=True, cmd=self._browse_file).pack(side="left")
        _lbl(frow, "  Sheet:", fg=MUTED).pack(side="left", padx=(10,4))
        self._sheet_var = tk.StringVar()
        self._sheet_cb  = _combo(frow, self._sheet_var, [], width=20)
        self._sheet_cb.pack(side="left")
        self._sheet_cb.bind("<<ComboboxSelected>>", lambda _: self._load_preview())

        # ── Bottom buttons (packed before body so they always show) ───────────
        tk.Frame(self, bg=BORDER, height=1).pack(side="bottom", fill="x")
        bot = tk.Frame(self, bg=PANEL, padx=12, pady=8)
        bot.pack(side="bottom", fill="x")
        Btn(bot, "Write to Cells", cmd=self._write, accent=True
            ).pack(side="right", padx=(6,0))
        Btn(bot, "Cancel", cmd=self.destroy).pack(side="right")

        # ── Body (fills remaining space) ──────────────────────────────────────
        body = tk.Frame(self, bg=BG)
        body.pack(side="top", fill="both", expand=True, padx=12, pady=(0,4))
        body.columnconfigure(0, weight=0, minsize=400)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        # ── Left: mappings ────────────────────────────────────────────────────
        left = tk.Frame(body, bg=PANEL,
                        highlightbackground=BORDER, highlightthickness=1)
        left.grid(row=0, column=0, sticky="nsew", padx=(0,5))
        left.rowconfigure(2, weight=1)   # row 2 = scrollable list
        left.columnconfigure(0, weight=1)

        tk.Label(left, text="Mappings", bg=PANEL, fg=TEAL, font=FS,
                 anchor="w").grid(row=0, column=0, sticky="ew", padx=10, pady=(8,2))
        tk.Label(left,
            text="Click a row to select it, then click a cell in the preview.",
            bg=PANEL, fg=MUTED, font=FSL, anchor="w"
        ).grid(row=1, column=0, sticky="ew", padx=10, pady=(0,4))

        # Column header bar
        hdr = tk.Frame(left, bg=TEAL2, padx=6, pady=3)
        hdr.grid(row=2, column=0, sticky="ew")
        for txt, w in [("Output",110),("Stat",90),("Cell",55),("",24)]:
            tk.Label(hdr, text=txt, bg=TEAL2, fg="white",
                     font=FSL, width=w//7, anchor="w").pack(side="left", padx=2)

        # Scrollable list of mapping rows
        map_outer = tk.Frame(left, bg=PANEL)
        map_outer.grid(row=3, column=0, sticky="nsew")
        left.rowconfigure(3, weight=1)
        map_vsb = ttk.Scrollbar(map_outer, orient="vertical")
        map_vsb.pack(side="right", fill="y")
        self._map_canvas = tk.Canvas(map_outer, bg=PANEL, bd=0,
                                     highlightthickness=0,
                                     yscrollcommand=map_vsb.set)
        self._map_canvas.pack(side="left", fill="both", expand=True)
        map_vsb.config(command=self._map_canvas.yview)
        self._map_inner = tk.Frame(self._map_canvas, bg=PANEL)
        _mwid = self._map_canvas.create_window((0,0), window=self._map_inner, anchor="nw")
        self._map_inner.bind("<Configure>",
            lambda e: self._map_canvas.configure(
                scrollregion=self._map_canvas.bbox("all")))
        self._map_canvas.bind("<Configure>",
            lambda e: self._map_canvas.itemconfig(_mwid, width=e.width))

        # Add-row button — BELOW the scrollable list, always visible
        add_f = tk.Frame(left, bg=PANEL, padx=8, pady=6)
        add_f.grid(row=4, column=0, sticky="ew")
        Btn(add_f, "+ Add Row", cmd=self._add_blank_row, sm=True).pack(side="left")

        # ── Right: spreadsheet preview ────────────────────────────────────────
        right = tk.Frame(body, bg=PANEL,
                         highlightbackground=BORDER, highlightthickness=1)
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)

        prv_top = tk.Frame(right, bg=PANEL, padx=8, pady=6)
        prv_top.grid(row=0, column=0, sticky="ew")
        tk.Label(prv_top, text="Spreadsheet Preview",
                 bg=PANEL, fg=TEAL, font=FS).pack(side="left")
        self._click_hint = tk.Label(prv_top,
            text="← Browse to a file to see the sheet here",
            bg=PANEL, fg=MUTED, font=FSL)
        self._click_hint.pack(side="left", padx=10)

        # Scrollable grid
        grid_outer = tk.Frame(right, bg=PANEL)
        grid_outer.grid(row=1, column=0, sticky="nsew", padx=4, pady=(0,4))
        grid_outer.rowconfigure(0, weight=1)
        grid_outer.columnconfigure(0, weight=1)

        self._grid_xsb = ttk.Scrollbar(grid_outer, orient="horizontal")
        self._grid_xsb.grid(row=1, column=0, sticky="ew")
        self._grid_ysb = ttk.Scrollbar(grid_outer, orient="vertical")
        self._grid_ysb.grid(row=0, column=1, sticky="ns")

        self._grid_canvas = tk.Canvas(grid_outer, bg="#F8FAFC",
                                      xscrollcommand=self._grid_xsb.set,
                                      yscrollcommand=self._grid_ysb.set,
                                      highlightthickness=0)
        self._grid_canvas.grid(row=0, column=0, sticky="nsew")
        self._grid_xsb.config(command=self._grid_canvas.xview)
        self._grid_ysb.config(command=self._grid_canvas.yview)

        self._grid_frame = tk.Frame(self._grid_canvas, bg="#F8FAFC")
        self._grid_win   = self._grid_canvas.create_window(
            (2,2), window=self._grid_frame, anchor="nw")

        # Update scrollregion whenever grid_frame resizes
        self._grid_frame.bind("<Configure>",
            lambda e: self._grid_canvas.configure(
                scrollregion=self._grid_canvas.bbox("all")))

        # Placeholder label
        self._ph = tk.Label(self._grid_frame,
            text="No file loaded.\n\nBrowse to an Excel file above\nto see a preview here.",
            bg="#F8FAFC", fg=MUTED, font=FS, justify="center", pady=60, padx=60)
        self._ph.grid(row=0, column=0)

    # ── Mapping rows ──────────────────────────────────────────────────────────
    def _add_row(self, out_name="", stat="P50 (Median)", cell="", select=True):
        row = _CellLinkRow(
            self._map_inner, self._outputs, out_name, stat, cell,
            on_select=self._set_active)
        row.pack(fill="x", pady=2, padx=4)
        self._rows.append(row)
        if select:
            self._set_active(row)
            # Scroll map canvas to show new row
            self._map_canvas.update_idletasks()
            self._map_canvas.yview_moveto(1.0)

    def _add_blank_row(self):
        out_name = self._outputs[0].name if self._outputs else ""
        self._add_row(out_name, select=True)

    def _set_active(self, row):
        """Highlight one row as active; dim all others."""
        self._active_row = row
        for r in self._rows:
            try:
                r.set_active(r is row)
            except Exception:
                pass
        if self._preview_df is not None:
            self._click_hint.config(
                text=f"← Click a cell to assign it to "
                     f"'{row._out_var.get()}' / {row._stat_var.get()}",
                fg=AMBER)
        else:
            self._click_hint.config(
                text="← Browse to a file first, then click a cell",
                fg=MUTED)

    # ── File / sheet loading ──────────────────────────────────────────────────
    def _browse_file(self):
        p = filedialog.askopenfilename(
            title="Select target Excel file",
            filetypes=[("Excel files","*.xlsx *.xlsm"),("All files","*.*")])
        if p:
            self._file_var.set(p)
            self._load_file(p)

    def _load_file(self, path):
        try:
            from openpyxl import load_workbook as _lw
            wb = _lw(path, read_only=True, data_only=True)
            sheets = wb.sheetnames; wb.close()
        except Exception:
            try:
                sheets = pd.ExcelFile(path).sheet_names
            except Exception:
                sheets = []
        if not sheets:
            messagebox.showerror("Load Error",
                "Could not read sheet names from that file.", parent=self)
            return
        self._preview_path = path
        self._sheet_cb.configure(values=sheets)
        self._sheet_var.set(sheets[0])
        self._load_preview()

    def _load_preview(self):
        path  = self._preview_path
        sheet = self._sheet_var.get()
        if not path or not sheet:
            return
        self._preview_sheet = sheet
        try:
            # Read up to PREVIEW_ROWS rows from the file
            df = pd.read_excel(path, sheet_name=sheet,
                               header=None,
                               nrows=self.PREVIEW_ROWS,
                               dtype=str)
        except Exception as e:
            messagebox.showerror("Preview Error", str(e), parent=self)
            return
        # Normalise columns
        n_cols = max(df.shape[1], self.PREVIEW_COLS)
        for c in range(df.shape[1], n_cols):
            df[c] = ""
        df = df.iloc[:, :self.PREVIEW_COLS].fillna("")

        # Find last row that actually contains any data
        has_data = df.apply(lambda row: row.str.strip().ne("").any(), axis=1)
        last_data_row = int(has_data[::-1].idxmax()) if has_data.any() else -1

        # Ensure at least PREVIEW_EXTRA blank rows are visible below the last data row
        needed_rows = last_data_row + 1 + self.PREVIEW_EXTRA
        if len(df) < needed_rows:
            extra = pd.DataFrame(
                [[""] * n_cols] * (needed_rows - len(df)),
                columns=df.columns
            )
            df = pd.concat([df, extra], ignore_index=True)

        self._preview_df = df
        self._render_grid(df)
        for r in self._rows:
            r.set_file_sheet(path, sheet)
        # Refresh hint
        if self._active_row:
            self._set_active(self._active_row)

    def _render_grid(self, df):
        """Build a spreadsheet-style grid of tk.Labels inside _grid_frame."""
        # Destroy previous content
        for w in self._grid_frame.winfo_children():
            w.destroy()
        self._cell_widgets.clear()
        self._selected_cell = None

        n_rows, n_cols = df.shape
        CW      = 88      # column width in pixels
        HDR_BG  = TEAL2
        HDR_FG  = "#FFFFFF"
        ODD_BG  = "#EEF4FF"
        EVN_BG  = "#FFFFFF"
        HOVER   = "#C8E8FF"

        # ── Column-letter header row ──────────────────────────────────────────
        tk.Label(self._grid_frame, text="", bg=HDR_BG,
                 width=3, relief="flat", bd=0
                 ).grid(row=0, column=0, sticky="nsew", padx=(0,1), pady=(0,1))
        for ci in range(n_cols):
            tk.Label(self._grid_frame, text=self._col_letter(ci),
                     bg=HDR_BG, fg=HDR_FG, font=FSL,
                     width=CW//7, relief="flat", bd=0, anchor="center"
                     ).grid(row=0, column=ci+1, sticky="nsew",
                            padx=(0,1), pady=(0,1))

        # ── Data rows ─────────────────────────────────────────────────────────
        for ri in range(n_rows):
            bg = ODD_BG if ri % 2 == 0 else EVN_BG
            # Row number
            tk.Label(self._grid_frame, text=str(ri+1),
                     bg=HDR_BG, fg=HDR_FG, font=FSL,
                     width=3, relief="flat", bd=0, anchor="e"
                     ).grid(row=ri+1, column=0, sticky="nsew",
                            padx=(0,1), pady=(0,1))
            for ci in range(n_cols):
                raw  = str(df.iat[ri, ci])
                disp = (raw[:13] + "…") if len(raw) > 14 else raw
                lbl  = tk.Label(self._grid_frame, text=disp,
                                bg=bg, fg="#1A2433",
                                font=FSL, anchor="w",
                                width=CW//7, relief="flat", bd=0, padx=3)
                lbl.grid(row=ri+1, column=ci+1, sticky="nsew",
                         padx=(0,1), pady=(0,1))
                lbl.bind("<Button-1>",
                         lambda e, r=ri, c=ci, b=bg, w=lbl:
                             self._on_cell_click(r, c, b, w))
                lbl.bind("<Enter>",
                         lambda e, w=lbl, b=bg:
                             w.config(bg=HOVER)
                             if w.cget("bg") != self.SEL_BG else None)
                lbl.bind("<Leave>",
                         lambda e, w=lbl, b=bg:
                             w.config(bg=b)
                             if w.cget("bg") != self.SEL_BG else None)
                self._cell_widgets[(ri, ci)] = (lbl, bg)

        # Fix column widths
        self._grid_frame.columnconfigure(0, minsize=28)
        for ci in range(n_cols):
            self._grid_frame.columnconfigure(ci+1, minsize=CW)

        # Force geometry update so scrollregion is correct
        self._grid_frame.update_idletasks()
        self._grid_canvas.configure(
            scrollregion=self._grid_canvas.bbox("all"))

    # ── Cell click ────────────────────────────────────────────────────────────
    def _on_cell_click(self, ri, ci, orig_bg, widget):
        if self._active_row is None:
            self._click_hint.config(
                text="← Select a mapping row on the left first", fg=RED)
            return
        # Restore previous selection colour
        self._clear_selection()
        # Highlight new selection
        widget.config(bg=self.SEL_BG)
        self._selected_cell = (ri, ci, widget, orig_bg)
        addr = f"{self._col_letter(ci)}{ri + 1}"
        self._active_row.set_cell(addr)
        self._click_hint.config(
            text=f"✔  {addr}  →  "
                 f"'{self._active_row._out_var.get()}' / "
                 f"{self._active_row._stat_var.get()}",
            fg=GREEN)
        # Auto-advance to next unmapped row
        self._advance_active_row()

    def _advance_active_row(self):
        """Move selection to the next row that has no cell assigned yet."""
        if not self._active_row:
            return
        try:
            idx = self._rows.index(self._active_row)
        except ValueError:
            return
        for r in self._rows[idx+1:]:
            if not r._cell_var.get():
                self._set_active(r)
                return

    def _clear_selection(self):
        if self._selected_cell is not None:
            _, _, w, orig = self._selected_cell
            try:
                w.config(bg=orig)
            except Exception:
                pass
            self._selected_cell = None

    @staticmethod
    def _col_letter(ci: int) -> str:
        result = ""; n = ci + 1
        while n:
            n, r = divmod(n - 1, 26)
            result = chr(65 + r) + result
        return result

    # ── Write ─────────────────────────────────────────────────────────────────
    def _write(self):
        from openpyxl import load_workbook
        import re

        mappings = [r.get_mapping() for r in self._rows
                    if r.winfo_exists()]
        mappings = [m for m in mappings if m]

        if not mappings:
            messagebox.showwarning("No Mappings",
                "Add at least one complete mapping row (output, stat, and cell).",
                parent=self)
            return

        files = {}
        for m in mappings:
            files.setdefault(m["file"], []).append(m)

        errors = []; written = 0
        for fpath, fmaps in files.items():
            if not os.path.isfile(fpath):
                errors.append(f"File not found: {fpath}"); continue
            try:
                wb = load_workbook(fpath)
                for m in fmaps:
                    sheet_name = m["sheet"]
                    cell_addr  = m["cell"].upper().strip()
                    if not re.match(r"^[A-Z]+[0-9]+$", cell_addr):
                        errors.append(f"Invalid cell address: {cell_addr}"); continue
                    ws = (wb[sheet_name] if sheet_name in wb.sheetnames
                          else wb.create_sheet(sheet_name))
                    if m["stat"] == self.CUSTOM_STAT:
                        # Custom percentile: compute live from the output's
                        # samples rather than the precomputed stats dict.
                        try:
                            p = float(m.get("pct", ""))
                        except (TypeError, ValueError):
                            errors.append(
                                f"{m['output']} custom %: '{m.get('pct','')}' "
                                f"is not a number"); continue
                        if not (0 <= p <= 100):
                            errors.append(
                                f"{m['output']} custom %: {p} must be between "
                                f"0 and 100"); continue
                        arr = self._result.outputs.get(m["output"])
                        if arr is None or len(arr) == 0:
                            errors.append(
                                f"{m['output']}: no samples to compute a "
                                f"percentile from"); continue
                        value = float(np.percentile(np.asarray(arr), p))
                    else:
                        stat_key  = self.STAT_KEYS.get(m["stat"], m["stat"])
                        out_stats = self._result.output_stats.get(m["output"], {})
                        value     = out_stats.get(stat_key)
                    if value is not None:
                        try:
                            ws[cell_addr] = float(value); written += 1
                        except Exception as e:
                            errors.append(
                                f"{m['output']} {m['stat']} → {cell_addr}: {e}")
                wb.save(fpath)
            except Exception as e:
                errors.append(f"Error writing {os.path.basename(fpath)}: {e}")

        msg = f"Written {written} value(s) to {len(files)} file(s)."
        if errors:
            msg += "\n\n" + str(len(errors)) + " error(s):\n" + "\n".join(errors[:5])
            messagebox.showwarning("Done with Warnings", msg, parent=self)
        else:
            messagebox.showinfo("Done", msg, parent=self)
            self.destroy()


class _CellLinkRow(tk.Frame):
    """One mapping row. Click anywhere on it to make it the active target."""

    def __init__(self, master, outputs, out_name="", stat="P50 (Median)",
                 cell="", on_select=None):
        super().__init__(master, bg=CARD,
                         highlightbackground=BORDER, highlightthickness=1)
        self._outputs   = outputs
        self._on_select = on_select
        self._file      = ""
        self._sheet     = ""
        self._build(out_name, stat, cell)
        self.bind("<Button-1>", lambda _: self._select())

    def _build(self, out_name, stat, cell):
        body = tk.Frame(self, bg=CARD, padx=6, pady=5)
        body.pack(fill="x")
        body.bind("<Button-1>", lambda _: self._select())

        out_names = [o.name for o in self._outputs]
        self._out_var = tk.StringVar(
            value=out_name or (out_names[0] if out_names else ""))
        out_cb = _combo(body, self._out_var, out_names, width=13)
        out_cb.pack(side="left", padx=(0,3))
        out_cb.bind("<Button-1>", lambda _: self._select())

        self._stat_var = tk.StringVar(value=stat)
        stat_cb = _combo(body, self._stat_var, LinkedCellsDialog.STATS, width=13)
        stat_cb.pack(side="left", padx=3)
        stat_cb.bind("<Button-1>", lambda _: self._select())
        # Show/hide the custom-percentile entry when the stat changes.
        self._stat_var.trace_add("write", lambda *_: self._sync_pct_field())

        # Custom-percentile entry: hidden unless "Custom %…" is chosen. Lets the
        # user write any percentile (e.g. 97.5) that is computed live from the
        # samples rather than read from the precomputed stats dict.
        self._pct_var = tk.StringVar(value="97.5")
        self._pct_entry = tk.Entry(body, textvariable=self._pct_var, width=5,
                                   bg=INPUT_BG, fg=TEAL, insertbackground=TEAL,
                                   relief="flat", font=FSL, bd=2,
                                   justify="center")
        self._pct_entry.bind("<Button-1>", lambda _: self._select())
        # packed/unpacked dynamically by _sync_pct_field()

        # Cell address badge — filled by clicking the preview
        self._cell_var = tk.StringVar(value=cell)
        self._cell_lbl = tk.Label(body, textvariable=self._cell_var,
                                  bg=SEL, fg=AMBER,
                                  font=("Courier New", 10, "bold"),
                                  width=5, anchor="center", padx=4, pady=2)
        self._cell_lbl.pack(side="left", padx=4)
        self._cell_lbl.bind("<Button-1>", lambda _: self._select())

        Btn(body, "✕", sm=True, danger=True, cmd=self._delete
            ).pack(side="left", padx=2)

        # Set the initial visibility of the custom-percentile entry.
        self._sync_pct_field()

    def _sync_pct_field(self):
        """Show the percentile entry only when the Custom stat is selected."""
        try:
            is_custom = (self._stat_var.get() == LinkedCellsDialog.CUSTOM_STAT)
        except Exception:
            is_custom = False
        if is_custom:
            # Place it just before the cell badge so row order reads
            # output -> stat -> [percentile] -> cell.
            self._pct_entry.pack(side="left", padx=(0, 3), before=self._cell_lbl)
        else:
            self._pct_entry.pack_forget()

    def set_active(self, active: bool):
        bg = "#E2EFFE" if active else CARD
        border_col = TEAL if active else BORDER
        self.config(highlightbackground=border_col,
                    highlightthickness=2 if active else 1)
        for w in self.winfo_children():
            try: w.config(bg=bg)
            except Exception: pass
            for ww in w.winfo_children():
                try: ww.config(bg=bg)
                except Exception: pass

    def set_cell(self, addr: str):
        self._cell_var.set(addr)

    def set_file_sheet(self, path: str, sheet: str):
        self._file  = path
        self._sheet = sheet

    def _select(self):
        if self._on_select:
            self._on_select(self)

    def _delete(self):
        self.destroy()

    def get_mapping(self):
        f  = self._file.strip()
        s  = self._sheet.strip()
        c  = self._cell_var.get().strip()
        o  = self._out_var.get()
        st = self._stat_var.get()
        if not f or not s or not c or not o:
            return None
        m = {"file": f, "sheet": s, "cell": c, "output": o, "stat": st}
        if st == LinkedCellsDialog.CUSTOM_STAT:
            m["pct"] = self._pct_var.get().strip()
        return m


# ── Distribution Gallery 
class DistributionGallery(tk.Toplevel):
    """
    Interactive browser of all 21 distributions.
    Select a distribution, adjust parameters with sliders,
    see the PDF shape update live on a canvas.
    """
    def __init__(self, master):
        super().__init__(master)
        self.title("Distribution Gallery")
        try: _set_app_icon(self)
        except Exception: pass
        self.configure(bg=PANEL)
        self.geometry("820x560")
        self.resizable(True, True)
        self._dist_name = tk.StringVar(value=DIST_NAMES[0])
        self._param_vars = []
        self._param_entries = []
        self._build()

    def _build(self):
        # Left: distribution list
        left = tk.Frame(self, bg=PANEL, width=180)
        left.pack(side="left", fill="y", padx=(10,0), pady=10)
        left.pack_propagate(False)
        _lbl(left, "Select distribution:", fg=MUTED, font=FS).pack(anchor="w", pady=(0,4))
        lb_frame = tk.Frame(left, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        lb_frame.pack(fill="both", expand=True)
        self._lb = tk.Listbox(lb_frame, bg=CARD, fg=WHITE, font=FB,
                               selectbackground=SEL, selectforeground=WHITE,
                               relief="flat", bd=0, activestyle="none",
                               exportselection=False)
        lb_vsb = ttk.Scrollbar(lb_frame, orient="vertical", command=self._lb.yview)
        self._lb.configure(yscrollcommand=lb_vsb.set)
        lb_vsb.pack(side="right", fill="y")
        self._lb.pack(fill="both", expand=True)
        for name in DIST_NAMES:
            self._lb.insert(tk.END, name)
        self._lb.selection_set(0)
        self._lb.bind("<<ListboxSelect>>", self._on_dist_select)

        # Right: params + canvas
        right = tk.Frame(self, bg=PANEL)
        right.pack(side="left", fill="both", expand=True, padx=10, pady=10)

        # Param controls
        self._params_frame = tk.Frame(right, bg=CARD,
                                       highlightbackground=BORDER,
                                       highlightthickness=1, padx=8, pady=6)
        self._params_frame.pack(fill="x", pady=(0,8))

        self._dist_lbl = tk.Label(self._params_frame, text="",
                                   bg=CARD, fg=TEAL, font=FS)
        self._dist_lbl.pack(anchor="w", pady=(0,4))

        self._sliders_frame = tk.Frame(self._params_frame, bg=CARD)
        self._sliders_frame.pack(fill="x")

        # PDF canvas
        self._canvas = tk.Canvas(right, bg=CARD,
                                  highlightbackground=BORDER,
                                  highlightthickness=1, height=340)
        self._canvas.pack(fill="both", expand=True)
        _bind_debounced_redraw(self._canvas, self._redraw)

        # Description
        self._desc_lbl = _lbl(right, "", fg=MUTED, font=FSL)
        self._desc_lbl.pack(anchor="w", pady=(4,0))

        self._load_dist(DIST_NAMES[0])

    def _on_dist_select(self, _=None):
        sel = self._lb.curselection()
        if sel:
            self._load_dist(DIST_NAMES[sel[0]])

    def _load_dist(self, name):
        dist_obj, pos_only, param_names = DISTRIBUTIONS[name]
        self._current_dist = dist_obj
        self._current_name = name
        self._dist_lbl.config(text=name)

        # Clear old sliders
        for w in self._sliders_frame.winfo_children():
            w.destroy()
        self._param_vars.clear()
        self._param_entries.clear()

        # Default param values (generic)
        defaults = {
            "loc": 0.0, "scale": 1.0, "s": 0.5, "a": 2.0, "b": 2.0,
            "c": 1.5, "d": 2.0, "df": 5.0,
        }

        # Per-distribution overrides — used when the generic defaults produce
        # invalid parameters (e.g. Reciprocal requires b > a > 0)
        dist_param_overrides = {
            "Reciprocal": {"low (a)": 0.1, "high (b)": 10.0},
        }

        # Per-distribution slider range overrides
        dist_slider_overrides = {
            "Reciprocal": {
                "low":  (0.001, 5.0),
                "high": (1.0,  50.0),
            },
        }

        stripped = [p.split(" ")[0].strip("(").lower() for p in param_names]

        self._sliders_frame.columnconfigure(0, minsize=100)
        self._sliders_frame.columnconfigure(1, weight=1)
        self._sliders_frame.columnconfigure(2, minsize=70)

        for i, (pname, stripped_name) in enumerate(zip(param_names, stripped)):
            # Check per-distribution override first, then generic defaults
            _overrides = dist_param_overrides.get(name, {})
            if pname in _overrides:
                default_val = _overrides[pname]
            else:
                default_val = defaults.get(stripped_name, 1.0)
            if pos_only and stripped_name == "loc":
                default_val = 0.0

            _lbl(self._sliders_frame, pname+":", fg=MUTED, font=FSL
                 ).grid(row=i, column=0, sticky="w", padx=(0,6), pady=2)

            var = tk.DoubleVar(value=default_val)
            self._param_vars.append(var)

            # Determine slider range
            lo_map = {"loc":-10,"scale":0.1,"s":0.05,"a":0.1,"b":0.1,
                      "c":0.1,"d":0.1,"df":1.0,"low":0.001,"high":1.0}
            hi_map = {"loc":10,"scale":5,"s":3,"a":10,"b":10,
                      "c":5,"d":5,"df":30,"low":5.0,"high":50.0}
            slo = lo_map.get(stripped_name, 0.01)
            shi = hi_map.get(stripped_name, 5.0)
            # Per-distribution slider range override
            _sr = dist_slider_overrides.get(name, {})
            if stripped_name in _sr:
                slo, shi = _sr[stripped_name]
            if pos_only and stripped_name == "loc":
                slo = 0.0; shi = 0.0

            sl = ttk.Scale(self._sliders_frame, from_=slo, to=shi,
                           variable=var, orient="horizontal",
                           command=lambda _,i=i: self._on_param_change())
            sl.grid(row=i, column=1, sticky="ew", padx=4, pady=2)

            val_lbl = tk.Label(self._sliders_frame, textvariable=var,
                               bg=CARD, fg=AMBER, font=FM, width=8, anchor="e")
            val_lbl.config(text=f"{default_val:.3f}")
            var.trace_add("write",
                lambda *_, v=var, l=val_lbl: l.config(text=f"{v.get():.3f}"))
            val_lbl.grid(row=i, column=2, sticky="e", padx=(4,0))
            self._param_entries.append(var)

        self._on_param_change()

    def _on_param_change(self):
        self._redraw()

    def _redraw(self):
        c = self._canvas
        c.delete("all")
        W = c.winfo_width(); H = c.winfo_height()
        if W < 40 or H < 40: return

        try:
            params = tuple(v.get() for v in self._param_vars)
            dist   = self._current_dist

            # Generate x range from quantiles
            x_lo = float(dist.ppf(0.001, *params))
            x_hi = float(dist.ppf(0.999, *params))
            if not (np.isfinite(x_lo) and np.isfinite(x_hi)):
                raise ValueError("Non-finite range")
            if x_hi <= x_lo: x_hi = x_lo + 1

            x   = np.linspace(x_lo, x_hi, 400)
            pdf = dist.pdf(x, *params)
            pdf = np.clip(pdf, 0, None)

            if not np.any(np.isfinite(pdf)): raise ValueError("No finite PDF values")

            PAD = 40
            max_pdf = float(np.nanmax(pdf))
            if max_pdf <= 0: raise ValueError("PDF is zero")

            def _px(v):
                return PAD + (v - x_lo)/(x_hi - x_lo)*(W - PAD*2)
            def _py(v):
                return H - PAD - (v/max_pdf)*(H - PAD*2)

            # Axes
            c.create_line(PAD, H-PAD, W-PAD, H-PAD, fill=BORDER, width=1)
            c.create_line(PAD, PAD,   PAD,   H-PAD, fill=BORDER, width=1)

            # Fill under curve
            pts = []
            for xi, yi in zip(x, pdf):
                if np.isfinite(yi):
                    pts += [_px(xi), _py(yi)]
            if len(pts) >= 4:
                # Close polygon at baseline
                pts = [PAD, H-PAD] + pts + [W-PAD, H-PAD]
                c.create_polygon(pts, fill="#3399DD", outline="", stipple="gray25")
                # Curve line
                line_pts = pts[2:-2]
                if len(line_pts) >= 4:
                    c.create_line(*line_pts, fill=TEAL, width=2, smooth=True)

            # Mean and median lines
            try:
                mean = float(dist.mean(*params))
                med  = float(dist.median(*params))
                if np.isfinite(mean) and x_lo <= mean <= x_hi:
                    mx = _px(mean)
                    c.create_line(mx, PAD, mx, H-PAD,
                                  fill=AMBER, width=1, dash=(4,3))
                    c.create_text(mx+3, PAD+4, text="μ", fill=AMBER, font=FSL, anchor="nw")
                if np.isfinite(med) and x_lo <= med <= x_hi:
                    mdx = _px(med)
                    c.create_line(mdx, PAD, mdx, H-PAD,
                                  fill=GREEN, width=1, dash=(4,3))
                    c.create_text(mdx+3, PAD+14, text="M", fill=GREEN, font=FSL, anchor="nw")
            except Exception:
                pass

            # Axis labels
            def _fmt(v):
                return f"{v:.3g}"
            for v in [x_lo, (x_lo+x_hi)/2, x_hi]:
                if np.isfinite(v):
                    c.create_text(_px(v), H-PAD+8, text=_fmt(v),
                                  fill=MUTED, font=FSL, anchor="n")

            # Title
            param_str = ", ".join(f"{v.get():.3f}" for v in self._param_vars)
            c.create_text(W//2, 12, text=f"{self._current_name}({param_str})",
                          fill=WHITE, font=FS, anchor="n")

            self._desc_lbl.config(text="μ = mean (amber)   M = median (green)",
                                   fg=MUTED)
        except Exception as e:
            c.create_text(W//2, H//2,
                          text="Cannot plot with these parameters\n"+str(e)[:60],
                          fill=RED, font=FSL, justify="center")


# ── Sheet Picker Dialog 
class SheetPickerDialog(tk.Toplevel):
    def __init__(self,master,sheets,on_pick):
        super().__init__(master); self.title("Select Sheet")
        try: _set_app_icon(self)
        except Exception: pass
        self.configure(bg=PANEL); self.resizable(False,False); self.grab_set()
        self._on_pick=on_pick
        tk.Label(self,text="This file has multiple sheets.\nSelect one to load:",
                 bg=PANEL,fg=WHITE,font=FS,pady=10).pack(padx=20)
        self._lb=tk.Listbox(self,bg=INPUT_BG,fg=WHITE,font=FB,
                             selectbackground=SEL,selectforeground=WHITE,
                             relief="flat",bd=0,height=min(12,len(sheets)))
        for s in sheets: self._lb.insert(tk.END,s)
        self._lb.selection_set(0); self._lb.pack(padx=20,pady=4,fill="x")
        self._lb.bind("<Double-Button-1>",lambda _:self._pick())
        bf=tk.Frame(self,bg=PANEL); bf.pack(padx=20,pady=(4,12),fill="x")
        Btn(bf,"Load Selected",cmd=self._pick,accent=True).pack(side="right",padx=(6,0))
        Btn(bf,"Cancel",cmd=self.destroy).pack(side="right")
        self.wait_window()
    def _pick(self):
        sel=self._lb.curselection()
        if sel:
            self._on_pick(self._lb.get(sel[0])); self.destroy()

# ── Correlation Matrix Dialog 
class CorrMatrixDialog(tk.Toplevel):
    """
    Grid of entry widgets for entering pairwise Spearman correlations.
    Diagonal is locked at 1.0. Matrix is kept symmetric (lower-left drives upper-right).
    Validates that the matrix is positive definite before saving.
    """
    def __init__(self,master,var_names,existing_matrix,on_save,inputs=None):
        super().__init__(master); self.title("Correlation Matrix")
        try: _set_app_icon(self)
        except Exception: pass
        self.configure(bg=PANEL); self.grab_set()
        self._names=var_names; self._on_save=on_save
        self._inputs=inputs or []      # InputDef objects, for measuring from data
        n=len(var_names)
        self._entries={}   # (i,j) → entry widget
        self._build(n,existing_matrix)
        self.wait_window()

    # ── measuring correlation from the original data ────────────────────────
    def _measurable_pairs(self):
        """Pairs (i,j) where BOTH inputs were fitted from data, so their real
        rank correlation can be measured from the original paired columns."""
        pairs = {}
        if len(self._inputs) != len(self._names):
            return pairs
        for i in range(len(self._names)):
            for j in range(i):
                a, b = self._inputs[i], self._inputs[j]
                da = getattr(a, "data", None)
                db = getattr(b, "data", None)
                if da is None or db is None:
                    continue
                if getattr(a, "source", "") != "data" or getattr(b, "source", "") != "data":
                    continue
                da = np.asarray(da, dtype=float)
                db = np.asarray(db, dtype=float)
                # Only meaningful if the columns are paired row-for-row.
                if len(da) != len(db) or len(da) < 3:
                    continue
                ok = np.isfinite(da) & np.isfinite(db)
                if ok.sum() < 3:
                    continue
                try:
                    from scipy import stats as _st
                    r, _ = _st.spearmanr(da[ok], db[ok])
                    if np.isfinite(r):
                        pairs[(i, j)] = float(r)
                except Exception:
                    continue
        return pairs

    def _auto_fill(self):
        """Measure correlations from the fitted data and fill them in."""
        pairs = self._measurable_pairs()
        if not pairs:
            self._status.config(
                text=("No pair of inputs was fitted from the same dataset, so there is "
                      "nothing to measure. Enter values by hand, or use a strength preset."),
                fg=AMBER)
            return
        for (i, j), r in pairs.items():
            w = self._entries.get((i, j))
            if w is None:
                continue
            if hasattr(w, "var"): w.var.set(f"{r:.3f}")
            else:
                w.delete(0, tk.END); w.insert(0, f"{r:.3f}")
        self._status.config(
            text=(f"Measured {len(pairs)} correlation"
                  f"{'' if len(pairs)==1 else 's'} from your data (Spearman rank)."),
            fg=GREEN)

    def _build(self,n,existing):
        top=tk.Frame(self,bg=PANEL,padx=14,pady=10); top.pack(fill="x")
        tk.Label(top,text="Enter pairwise Spearman rank correlations (−1 to +1).",
                 bg=PANEL,fg=WHITE,font=FS).pack(anchor="w")
        tk.Label(top,text="Matrix is automatically kept symmetric. Diagonal is fixed at 1.0.",
                 bg=PANEL,fg=MUTED,font=FSL).pack(anchor="w",pady=(2,0))

        grid=tk.Frame(self,bg=PANEL,padx=14); grid.pack(fill="both",expand=True)

        # Column headers
        tk.Label(grid,text="",bg=PANEL,width=14).grid(row=0,column=0)
        for j,nm in enumerate(self._names):
            tk.Label(grid,text=nm,bg=PANEL,fg=TEAL,font=("Courier New",9,"bold"),
                     width=10,anchor="center").grid(row=0,column=j+1,padx=2)

        for i,nm_i in enumerate(self._names):
            tk.Label(grid,text=nm_i,bg=PANEL,fg=TEAL,
                     font=("Courier New",9,"bold"),anchor="e",
                     width=14).grid(row=i+1,column=0,padx=(0,4))
            for j,nm_j in enumerate(self._names):
                if i==j:
                    tk.Label(grid,text="1.000",bg=BORDER,fg=MUTED,
                             width=8,anchor="center",
                             font=("Courier New",9)).grid(row=i+1,column=j+1,padx=2,pady=2)
                elif i>j:
                    # Editable lower triangle
                    init=""
                    if existing is not None and i<len(existing) and j<len(existing[i]):
                        v=existing[i][j]
                        if not np.isclose(v,0): init=f"{v:.3f}"
                    var=tk.StringVar(value=init)
                    e=tk.Entry(grid,textvariable=var,width=8,
                               bg=INPUT_BG,fg=AMBER,
                               insertbackground=TEAL,
                               relief="flat",font=("Courier New",9),
                               justify="center",bd=2)
                    e.grid(row=i+1,column=j+1,padx=2,pady=2)
                    self._entries[(i,j)]=e
                    var.trace_add("write",lambda *_,ii=i,jj=j:self._mirror(ii,jj))
                    e.bind("<Button-3>",
                           lambda ev,ii=i,jj=j: self._preset_menu(ev,ii,jj))
                else:
                    # Read-only upper triangle mirror
                    var=tk.StringVar(value="")
                    lbl=tk.Label(grid,textvariable=var,bg=CARD,fg=MUTED,
                                 width=8,anchor="center",
                                 font=("Courier New",9))
                    lbl.grid(row=i+1,column=j+1,padx=2,pady=2)
                    self._entries[(i,j)]=lbl
                    lbl.var=var

        self._status=tk.Label(self,text="",bg=PANEL,fg=GREEN,font=FSL,
                              wraplength=560,justify="left")
        self._status.pack(padx=14,pady=4,anchor="w")

        tk.Label(self,
                 text=("Tip: right-click a cell to pick a strength (weak / moderate / strong) "
                       "when you have no data. Those are conventional values, not measurements — "
                       "state them as assumptions if you publish."),
                 bg=PANEL,fg=MUTED,font=FSL,wraplength=560,justify="left",
                 ).pack(padx=14,pady=(0,4),anchor="w")

        bot=tk.Frame(self,bg=PANEL,padx=14,pady=8); bot.pack(fill="x")
        Btn(bot,"Clear All",cmd=self._clear,sm=True).pack(side="left")
        # Measure from data: if two inputs were fitted from the same spreadsheet,
        # ProRisk still holds both columns and can compute the real Spearman
        # correlation. Far better than asking a user to invent "0.63".
        n_meas = len(self._measurable_pairs())
        Btn(bot, f"Measure from data ({n_meas})" if n_meas else "Measure from data",
            cmd=self._auto_fill, sm=True).pack(side="left", padx=(6,0))
        Btn(bot,"Save",cmd=self._save,accent=True).pack(side="right",padx=(6,0))
        Btn(bot,"Cancel",cmd=self.destroy).pack(side="right")

    # ── qualitative strength presets (when there is no data) ─────────────────
    # These are CONVENTIONS, not measurements. Cohen's rules of thumb are the
    # usual reference. We surface them so a user with only expert judgment can
    # express "these move together, strongly" without inventing a decimal, but
    # the tip text is explicit that they must be reported as assumptions.
    _PRESETS = [
        ("None (independent)",  0.0),
        ("Weak positive",       0.2),
        ("Moderate positive",   0.5),
        ("Strong positive",     0.8),
        ("Weak negative",      -0.2),
        ("Moderate negative",  -0.5),
        ("Strong negative",    -0.8),
    ]

    def _preset_menu(self, event, i, j):
        m = tk.Menu(self, tearoff=0, bg=CARD, fg=WHITE,
                    activebackground=TEAL2, activeforeground="#FFFFFF")
        a = self._names[i]; b = self._names[j]
        m.add_command(label=f"{a}  vs  {b}", state="disabled")
        m.add_separator()
        for label, val in self._PRESETS:
            m.add_command(label=f"{label}   ({val:+.1f})".replace("+0.0", " 0.0"),
                          command=lambda v=val, ii=i, jj=j: self._set_cell(ii, jj, v))
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()

    def _set_cell(self, i, j, val):
        w = self._entries.get((i, j))
        if w is None:
            return
        txt = "" if val == 0 else f"{val:.3f}"
        if hasattr(w, "var"):
            w.var.set(txt)
        else:
            w.delete(0, tk.END)
            if txt: w.insert(0, txt)

    def _mirror(self,i,j):
        """Copy lower-triangle value to upper-triangle mirror label."""
        key_upper=(j,i)
        if key_upper in self._entries:
            w=self._entries[(i,j)]
            val=w.var.get() if hasattr(w,"var") else w.get()
            mirror=self._entries[key_upper]
            if hasattr(mirror,"var"):
                mirror.var.set(val)

    def _clear(self):
        for (i,j),w in self._entries.items():
            if i>j:
                if hasattr(w,"var"): w.var.set("")
                else: w.delete(0,tk.END)
            elif i<j and hasattr(w,"var"):
                w.var.set("")

    def _get_matrix(self):
        n=len(self._names)
        mat=np.eye(n)
        for (i,j),w in self._entries.items():
            if i>j:
                raw=(w.var.get() if hasattr(w,"var") else w.get()).strip()
                if raw:
                    try:
                        v=float(raw)
                        if not (-1<=v<=1):
                            raise ValueError(f"Correlation must be between −1 and 1 (got {v})")
                        mat[i,j]=v; mat[j,i]=v
                    except ValueError as e:
                        raise ValueError(str(e))
        return mat

    def _save(self):
        try:
            mat=self._get_matrix()
        except ValueError as e:
            self._status.config(text=f"✘  {e}",fg=RED); return
        # Check positive definiteness
        eigvals=np.linalg.eigvalsh(mat)
        if np.any(eigvals<-1e-8):
            self._status.config(
                text="✘  Matrix is not positive definite - some correlations are inconsistent.",
                fg=RED)
            return
        self._status.config(text="✔  Valid matrix",fg=GREEN)
        self._on_save(mat,list(self._names))
        self.destroy()


def main():
    # ── Licence gate ──────────────────────────────────────────────────────────────
    # Runs before the main window opens.  LicenseManager.check() handles:
    #   - offline cached-token validation (within grace period)
    #   - online revalidation when the token is stale
    #   - login/signup dialog when no valid token exists
    # Returns True  -> subscription valid, proceed.
    # Returns False -> user cancelled or subscription lapsed, exit cleanly.
    if _LICENCE_AVAILABLE:
        # A hidden root lets Tkinter dialogs render before ProRiskApp opens.
        _gate = tk.Tk()
        _gate.withdraw()
        lm = LicenseManager(api_base=PRORISK_API_URL)
        authorised = lm.check()
        _gate.destroy()
        if not authorised:
            sys.exit(0)
    # ───────────────────────────────────────────────────────────────────────────────
    try:
        app = ProRiskApp()
        app.mainloop()
    except KeyboardInterrupt:
        pass   # Ctrl+C in terminal - exit silently

if __name__=="__main__":
    main()

