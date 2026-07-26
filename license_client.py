"""
ProRisk License Client
======================
Handles everything license-related on the desktop side:
  - Hardware fingerprint generation
  - Encrypted local token storage
  - Online activation and periodic revalidation
  - Offline grace period enforcement
  - Login dialog (Tkinter)

Usage (drop into your app entry point):
    from license_client import LicenseManager
    lm = LicenseManager(api_base="https://prorisk-backend-production.up.railway.app")
    if not lm.check():
        sys.exit(0)   # user cancelled or no valid license
"""

import os
import sys
import json
import hashlib
import platform
import uuid
import base64
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import requests
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

# ── Constants ─────────────────────────────────────────────────────────────────

APP_NAME     = "ProRisk"

def _app_data_dir() -> Path:
    """Per-user application-data directory, following each OS's convention.

    Windows: %APPDATA%\\ProRisk
    macOS:   ~/Library/Application Support/ProRisk
    Linux:   $XDG_DATA_HOME/ProRisk or ~/.local/share/ProRisk

    Previously this used %APPDATA% and fell back to the bare home directory,
    which on macOS dumped .license/.fingerprint as loose dotfiles in the user's
    home folder. Each platform now gets its proper location.
    """
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")
    return Path(base) / APP_NAME

APP_DIR      = _app_data_dir()
TOKEN_FILE   = APP_DIR / ".license"
STATE_FILE   = APP_DIR / ".state"
PROFILE_FILE = APP_DIR / ".profile"   # cached name/organisation for reports
FINGERPRINT_FILE = APP_DIR / ".fingerprint"   # cached stable machine id
REVALIDATE_INTERVAL_DAYS = 7   # try to revalidate after this many days online

# ── Hardware Fingerprint ──────────────────────────────────────────────────────

def _decode_jwt_payload(token_str: str) -> dict:
    """
    Decode the payload of a JWT WITHOUT verifying the signature.
    A JWT is three base64url segments: header.payload.signature
    We only need the middle (payload) segment as JSON. This avoids depending
    on any JWT library and the version conflicts that come with them.
    """
    import base64, json
    parts = token_str.split(".")
    if len(parts) != 3:
        raise ValueError("Malformed token")
    payload_b64 = parts[1]
    # base64url may be missing padding — add it back
    padding = "=" * (-len(payload_b64) % 4)
    decoded = base64.urlsafe_b64decode(payload_b64 + padding)
    return json.loads(decoded)


def _set_window_icon(window):
    """Set the ProRisk icon and Windows taskbar identity on a Tk window."""
    import sys, os
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ProRisk.App.1")
    except Exception:
        pass
    try:
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        ico = os.path.join(base, "icon.ico")
        if not os.path.exists(ico):
            ico = os.path.join(os.path.dirname(sys.executable), "icon.ico")
        if os.path.exists(ico):
            window.iconbitmap(ico)
    except Exception:
        pass


def _legacy_fingerprint() -> str:
    """The original fingerprint algorithm (pre-fix).

    Kept ONLY so an existing install can still decrypt a token that was saved
    with the old scheme, decrypt it once, and immediately re-save under the new
    stable fingerprint. Do not use for new tokens.

    It included uuid.getnode() and platform.processor(), both of which are
    unstable: getnode() returns a random number when it cannot read a real MAC
    and changes with the active network adapter, and processor() is often empty
    or variable on Windows. Either shifting changed the fingerprint between
    launches, broke token decryption, and forced a fresh login.
    """
    parts = [
        str(uuid.getnode()),
        platform.node(),
        platform.machine(),
        platform.processor(),
    ]
    if platform.system() == "Windows":
        try:
            import subprocess
            out = subprocess.check_output(
                "vol C:", shell=True, stderr=subprocess.DEVNULL, timeout=3,
            ).decode()
            for line in out.splitlines():
                if "Serial" in line:
                    parts.append(line.strip().split()[-1])
                    break
        except Exception:
            pass
    raw = "|".join(parts).encode()
    return hashlib.sha256(raw).hexdigest()[:32]


def _hardware_serial() -> str:
    """A stable per-machine hardware identifier, per OS. Empty string if none.

    Windows: C: volume serial (fixed for the life of the install).
    macOS:   IOPlatformUUID — the machine's hardware UUID, unique and permanent.
    Linux:   /etc/machine-id (or the D-Bus machine id), stable per install.

    Every branch is best-effort with a short timeout so fingerprinting can
    never hang app startup; the fingerprint still works without it (just less
    unique), and the result is cached on first run regardless.
    """
    import subprocess
    try:
        if sys.platform == "win32":
            out = subprocess.check_output(
                "vol C:", shell=True, stderr=subprocess.DEVNULL, timeout=3,
            ).decode(errors="ignore")
            for line in out.splitlines():
                if "Serial" in line:
                    return line.strip().split()[-1]
        elif sys.platform == "darwin":
            out = subprocess.check_output(
                ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
                stderr=subprocess.DEVNULL, timeout=3,
            ).decode(errors="ignore")
            for line in out.splitlines():
                if "IOPlatformUUID" in line:
                    # line: "IOPlatformUUID" = "XXXXXXXX-XXXX-..."
                    return line.split('"')[-2]
        else:  # Linux / other
            for path in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
                try:
                    with open(path) as fh:
                        val = fh.read().strip()
                        if val:
                            return val
                except Exception:
                    continue
    except Exception:
        pass
    return ""


def _compute_stable_fingerprint() -> str:
    """Compute a fingerprint from inputs that do not change between restarts.

    Deliberately excludes uuid.getnode() (unstable — random when no MAC is
    found, and changes with the active NIC) and platform.processor() (often
    empty/variable on Windows). Uses the hostname, architecture and — on
    Windows — the C: volume serial, which is fixed for the life of the install.
    """
    parts = [
        platform.node(),      # hostname
        platform.machine(),   # architecture, e.g. AMD64
    ]
    hw_id = _hardware_serial()
    if hw_id:
        parts.append(hw_id)
    raw = "|".join(p for p in parts if p).encode()
    return hashlib.sha256(raw).hexdigest()[:32]


def get_fingerprint() -> str:
    """Return a stable per-machine fingerprint that survives restarts.

    Strategy: compute once from stable hardware inputs, then cache the result
    to disk. On every later launch we return the cached value verbatim, so the
    fingerprint can never drift even if the underlying inputs somehow change.
    This is what keeps the user logged in and keeps the server-side device
    identity constant.
    """
    # 1. Cached value wins — guarantees stability across restarts.
    try:
        if FINGERPRINT_FILE.exists():
            fp = FINGERPRINT_FILE.read_text().strip()
            if fp:
                return fp
    except Exception:
        pass

    # 2. First run on this machine (or cache cleared): compute and persist.
    fp = _compute_stable_fingerprint()
    try:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        FINGERPRINT_FILE.write_text(fp)
    except Exception:
        pass   # if we cannot cache it, the stable computation is still returned
    return fp


# ── Token Encryption ──────────────────────────────────────────────────────────

def _derive_key(fingerprint: str) -> bytes:
    """Derive a Fernet key from the hardware fingerprint — machine-bound."""
    kdf = PBKDF2HMAC(
        algorithm  = hashes.SHA256(),
        length     = 32,
        salt       = b"ProRiskSalt2025!",   # static salt is fine; key is machine-bound
        iterations = 200_000,
    )
    return base64.urlsafe_b64encode(kdf.derive(fingerprint.encode()))


def _encrypt(data: str, fingerprint: str) -> bytes:
    f = Fernet(_derive_key(fingerprint))
    return f.encrypt(data.encode())


def _decrypt(data: bytes, fingerprint: str) -> Optional[str]:
    try:
        f = Fernet(_derive_key(fingerprint))
        return f.decrypt(data).decode()
    except Exception:
        return None


# ── Local Storage ─────────────────────────────────────────────────────────────

def _save_token(token: str, meta: dict, fingerprint: str):
    APP_DIR.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"token": token, "meta": meta})
    encrypted = _encrypt(payload, fingerprint)
    TOKEN_FILE.write_bytes(encrypted)

    # Save last-validated timestamp separately (unencrypted is fine — not sensitive)
    STATE_FILE.write_text(json.dumps({
        "last_validated": datetime.now(timezone.utc).isoformat()
    }))


def _load_token(fingerprint: str) -> Optional[tuple[str, dict]]:
    if not TOKEN_FILE.exists():
        return None
    raw = TOKEN_FILE.read_bytes()

    # Primary: decrypt with the current (stable, cached) fingerprint.
    decrypted = _decrypt(raw, fingerprint)

    # Migration path: a token saved by an older build was encrypted with the
    # old, unstable fingerprint. If the current key fails, try the legacy key
    # once; on success, re-save under the new fingerprint so this only ever
    # happens once. Without this, shipping the fingerprint fix would itself log
    # every existing user out — the opposite of the intended effect.
    migrated_meta = None
    if not decrypted:
        legacy_fp = _legacy_fingerprint()
        if legacy_fp != fingerprint:
            decrypted = _decrypt(raw, legacy_fp)
            if decrypted:
                try:
                    obj = json.loads(decrypted)
                    migrated_meta = obj.get("meta", {})
                    # Re-encrypt under the stable fingerprint.
                    _save_token(obj["token"], migrated_meta, fingerprint)
                except Exception:
                    pass

    if not decrypted:
        return None
    try:
        obj = json.loads(decrypted)
        return obj["token"], obj["meta"]
    except Exception:
        return None


def _last_validated() -> Optional[datetime]:
    if not STATE_FILE.exists():
        return None
    try:
        s = json.loads(STATE_FILE.read_text())
        return datetime.fromisoformat(s["last_validated"])
    except Exception:
        return None


def get_subscription_info() -> dict:
    """Return cached subscription info {plan, expires_at, days_left} for display.
    Reads the locally cached licence token. Returns blanks if unavailable.
    Works offline — no network call."""
    import json
    from datetime import datetime, timezone
    blank = {"plan": "", "expires_at": "", "days_left": None}
    try:
        fp = get_fingerprint()
        cached = _load_token(fp)
        if not cached:
            return blank
        token_str, meta = cached
        # Prefer the token payload (authoritative); fall back to meta dict
        payload = {}
        try:
            payload = _decode_jwt_payload(token_str)
        except Exception:
            payload = {}
        expires_at = payload.get("expires_at") or meta.get("expires_at", "")
        plan       = payload.get("plan") or meta.get("plan", "")
        days_left  = None
        if expires_at:
            try:
                exp = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
                if exp.tzinfo is None:
                    exp = exp.replace(tzinfo=timezone.utc)
                days_left = (exp - datetime.now(timezone.utc)).days
            except Exception:
                days_left = None
        return {"plan": plan, "expires_at": expires_at, "days_left": days_left}
    except Exception:
        return blank


def get_user_profile() -> dict:
    """Return the cached user profile {full_name, organisation, email}.
    Used by the app to attribute reports. Returns blanks if not available."""
    import json
    try:
        if PROFILE_FILE.exists():
            return json.loads(PROFILE_FILE.read_text())
    except Exception:
        pass
    return {"full_name": "", "organisation": "", "email": ""}


def _clear_license():
    for f in [TOKEN_FILE, STATE_FILE, PROFILE_FILE]:
        try:
            f.unlink()
        except Exception:
            pass


# ── API calls ─────────────────────────────────────────────────────────────────

class APIError(Exception):
    pass


def _friendly_network_error(e) -> str:
    """Turn a raw requests exception into a message a non-technical user understands."""
    text = str(e).lower()
    if ("nameresolution" in text or "failed to resolve" in text
            or "getaddrinfo" in text or "name or service not known" in text
            or "max retries" in text or "connection" in text):
        return ("No internet connection. ProRisk needs to connect the first time "
                "you activate. Please connect to the internet and try again.")
    if "timed out" in text or "timeout" in text:
        return ("The server is taking too long to respond. Please check your "
                "connection and try again.")
    return "Could not connect. Please check your internet connection and try again."


def _safe_detail(resp) -> str:
    """Extract an error message whether or not the response is JSON."""
    try:
        return resp.json().get("detail", resp.text or f"Server error {resp.status_code}")
    except ValueError:
        # Response was not JSON (e.g. a 500 HTML error page or empty body)
        return resp.text.strip() or f"Server error {resp.status_code}. Please try again."


def _post(url: str, token: str, payload: dict, timeout: int = 10) -> dict:
    try:
        resp = requests.post(
            url,
            json    = payload,
            headers = {"Authorization": f"Bearer {token}"},
            timeout = timeout,
        )
        if resp.status_code == 200:
            return resp.json()
        raise APIError(_safe_detail(resp))
    except requests.exceptions.RequestException as e:
        raise APIError(_friendly_network_error(e))


def _post_form(url: str, data: dict, timeout: int = 10) -> dict:
    """Used for /auth/login which expects form data."""
    try:
        resp = requests.post(url, data=data, timeout=timeout)
        if resp.status_code == 200:
            return resp.json()
        raise APIError(_safe_detail(resp))
    except requests.exceptions.RequestException as e:
        raise APIError(_friendly_network_error(e))


# ── License Manager ───────────────────────────────────────────────────────────

class LicenseManager:
    """
    Central class. Call check() from your app entry point.
    Returns True if the user is licensed, False if they cancelled/failed.
    """

    def __init__(self, api_base: str):
        self.api_base    = api_base.rstrip("/")
        self.fingerprint = get_fingerprint()
        self._access_token: Optional[str] = None

    # ── Public entry point ────────────────────────────────────────────────────

    def check(self) -> bool:
        """
        Full license check flow:
        1. Try offline cached token (within grace period)
        2. Try online revalidation if token exists but is stale
        3. Show login dialog if no valid token
        """
        cached = _load_token(self.fingerprint)

        if cached:
            token_str, meta = cached
            status = self._check_cached_token(token_str, meta)

            if status == "valid_offline":
                # Within grace period — allow without network
                return True

            if status == "needs_revalidation":
                # Token exists but it's time to check online
                if self._try_revalidate(meta):
                    return True
                # Revalidation failed (no network). Allow continued offline use
                # only while inside the grace period the server granted.
                #
                # This previously read `if status != "expired": return True`,
                # which is always true inside this branch — a tautology. The
                # effect was that once revalidation fell due, a machine with no
                # internet kept working indefinitely and grace_days was never
                # enforced at all. Now we measure actual days since the last
                # successful online validation against that allowance.
                if self._within_grace(meta):
                    return True
                messagebox.showwarning(
                    "Sign in required",
                    "ProRisk has not been able to verify your licence online "
                    f"for {self._days_since_validation()} days.\n\n"
                    "Please connect to the internet and sign in again to "
                    "continue using the app.",
                )
                return self._show_login_dialog()

            if status == "expired":
                messagebox.showwarning(
                    "License Expired",
                    "Your ProRisk subscription has expired.\n\n"
                    "Please renew at prorisk-analytics.netlify.app to continue.",
                )
                _clear_license()
                return self._show_login_dialog()

        # No cached token — must log in
        return self._show_login_dialog()

    # ── Token validation ──────────────────────────────────────────────────────

    def _days_since_validation(self) -> int:
        """Days since the last successful online validation (0 if unknown)."""
        last = _last_validated()
        if not last:
            return 0
        return (datetime.now(timezone.utc) - last).days

    def _within_grace(self, meta: dict) -> bool:
        """Is the app still inside the offline grace period?

        The server returns grace_days on activate/validate (30 for yearly, 7
        otherwise) and it is persisted in the token meta. Offline use is
        permitted for REVALIDATE_INTERVAL_DAYS plus that allowance, measured
        from the last successful online validation.
        """
        try:
            grace = int(meta.get("grace_days", 7))
        except (TypeError, ValueError):
            grace = 7
        last = _last_validated()
        if not last:
            # Never validated online: fall back to the grace allowance alone
            # rather than granting unlimited offline use.
            return False
        days_since = (datetime.now(timezone.utc) - last).days
        return days_since < (REVALIDATE_INTERVAL_DAYS + grace)

    def _check_cached_token(self, token_str: str, meta: dict) -> str:
        """Returns: 'valid_offline' | 'needs_revalidation' | 'expired'"""
        # Read the JWT payload WITHOUT verifying the signature. We only need the
        # claims to decide grace/expiry; the server verifies signatures on
        # revalidation. Decoding the payload is just base64 — no JWT library
        # needed, which avoids PyJWT/python-jose version conflicts.
        try:
            payload = _decode_jwt_payload(token_str)
        except Exception:
            return "expired"

        exp = payload.get("exp")
        if exp and datetime.fromtimestamp(exp, tz=timezone.utc) < datetime.now(timezone.utc):
            return "expired"

        # Independently enforce the subscription end date. The JWT "exp" claim
        # is set server-side and may carry its own lifetime rather than the
        # subscription date; expires_at is the authoritative end of the
        # subscription. Checking it here means an ended subscription locks the
        # app at startup even with no internet connection.
        expires_at = payload.get("expires_at") or meta.get("expires_at")
        if expires_at:
            try:
                _exp = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
                if _exp.tzinfo is None:
                    _exp = _exp.replace(tzinfo=timezone.utc)
                if _exp < datetime.now(timezone.utc):
                    return "expired"
            except Exception:
                pass   # unparseable date: fall through to the other checks

        # Check if fingerprint matches
        if payload.get("fingerprint") != self.fingerprint:
            return "expired"

        # Check if revalidation is due
        last = _last_validated()
        if last:
            days_since = (datetime.now(timezone.utc) - last).days
            if days_since >= REVALIDATE_INTERVAL_DAYS:
                return "needs_revalidation"

        return "valid_offline"

    def _try_revalidate(self, meta: dict) -> bool:
        """Try to refresh the license token online. Returns True on success."""
        if not self._access_token:
            return False
        try:
            # Send the cached token_generation so the server can detect a stale
            # token from before a device revoke (offline-revoke protection).
            payload = {"fingerprint": self.fingerprint}
            cached_gen = meta.get("token_generation")
            if cached_gen is not None:
                payload["token_generation"] = cached_gen
            data = _post(
                f"{self.api_base}/license/validate",
                self._access_token,
                payload,
            )
            _save_token(data["license_token"], data, self.fingerprint)
            return True
        except APIError:
            return False

    # ── Login dialog ──────────────────────────────────────────────────────────

    def _show_login_dialog(self) -> bool:
        """Show modal login/activation dialog. Returns True if licensed."""
        result = [False]
        LoginDialog(self, result)
        return result[0]

    # ── API calls (called from dialog) ───────────────────────────────────────

    def login(self, email: str, password: str) -> str:
        """Authenticate, returns access token."""
        data = _post_form(
            f"{self.api_base}/auth/login",
            {"username": email, "password": password},
        )
        self._access_token = data["access_token"]
        return self._access_token

    def activate(self) -> dict:
        """Activate this device and get a license token."""
        if not self._access_token:
            raise APIError("Not logged in.")
        data = _post(
            f"{self.api_base}/license/activate",
            self._access_token,
            {"fingerprint": self.fingerprint, "label": platform.node()},
        )
        _save_token(data["license_token"], data, self.fingerprint)
        # Also fetch and cache the user profile (name + organisation) so reports
        # can be attributed correctly even when offline.
        try:
            self._fetch_and_save_profile()
        except Exception:
            pass   # profile is non-critical; reports just fall back to blanks
        return data

    def _fetch_and_save_profile(self):
        """Fetch the user's name and organisation from /auth/me and cache locally."""
        if not self._access_token:
            return
        import requests, json
        resp = requests.get(
            f"{self.api_base}/auth/me",
            headers={"Authorization": f"Bearer {self._access_token}"},
            timeout=10,
        )
        if resp.status_code == 200:
            me = resp.json()
            profile = {
                "full_name":    me.get("full_name", ""),
                "organisation": me.get("organisation", ""),
                "email":        me.get("email", ""),
            }
            try:
                APP_DIR.mkdir(parents=True, exist_ok=True)
                PROFILE_FILE.write_text(json.dumps(profile))
            except Exception:
                pass

    def register(self, email: str, password: str, full_name: str,
                 organisation: str = "") -> dict:
        """Create a new account."""
        try:
            resp = requests.post(
                f"{self.api_base}/auth/register",
                json={"email": email, "password": password,
                      "full_name": full_name, "organisation": organisation},
                timeout=10,
            )
            if resp.status_code == 201:
                return resp.json()
            raise APIError(_safe_detail(resp))
        except requests.exceptions.RequestException as e:
            raise APIError(_friendly_network_error(e))


# ── Login Dialog ──────────────────────────────────────────────────────────────

class LoginDialog:
    """
    Modal Tkinter dialog for login and activation.
    Tabs: Login | Create Account
    """

    BG    = "#0A1628"
    CARD  = "#1A2433"
    TEAL  = "#02C39A"
    WHITE = "#F1F5F9"
    MUTED = "#64748B"
    RED   = "#EF4444"
    INPUT = "#0D2040"

    def __init__(self, manager: LicenseManager, result: list):
        self._mgr    = manager
        self._result = result

        self._win = tk.Tk() if not tk._default_root else tk.Toplevel()
        self._win.title(f"{APP_NAME} — Activate")
        _set_window_icon(self._win)
        self._win.configure(bg=self.BG)
        self._win.geometry("420x500")
        self._win.resizable(False, False)
        self._win.grab_set()
        self._win.protocol("WM_DELETE_WINDOW", self._on_close)

        # Centre on screen
        self._win.update_idletasks()
        x = (self._win.winfo_screenwidth()  - 420) // 2
        y = (self._win.winfo_screenheight() - 500) // 2
        self._win.geometry(f"420x500+{x}+{y}")

        self._build()
        self._win.mainloop() if not isinstance(self._win, tk.Toplevel) else self._win.wait_window()

    def _lbl(self, parent, text, fg=None, font=None, **kw):
        return tk.Label(parent, text=text, bg=self.BG,
                        fg=fg or self.WHITE,
                        font=font or ("Segoe UI", 10), **kw)

    def _entry(self, parent, show=None):
        e = tk.Entry(parent, bg=self.INPUT, fg=self.WHITE,
                     insertbackground=self.TEAL,
                     relief="flat", font=("Segoe UI", 11),
                     bd=0, show=show)
        e.configure(highlightthickness=1,
                    highlightbackground=self.MUTED,
                    highlightcolor=self.TEAL)
        return e

    def _btn(self, parent, text, cmd, accent=False):
        bg = self.TEAL if accent else "#1E3A5F"
        fg = self.BG   if accent else self.WHITE
        b  = tk.Button(parent, text=text, command=cmd,
                       bg=bg, fg=fg, activebackground=bg,
                       activeforeground=fg,
                       relief="flat", font=("Segoe UI", 10, "bold"),
                       padx=14, pady=8, cursor="hand2")
        return b

    def _build(self):
        # Header
        hdr = tk.Frame(self._win, bg=self.BG, pady=20)
        hdr.pack(fill="x")
        self._lbl(hdr, APP_NAME,
                  font=("Segoe UI", 22, "bold"), fg=self.TEAL).pack()
        self._lbl(hdr, "Sign in to activate your license",
                  fg=self.MUTED, font=("Segoe UI", 9)).pack(pady=(2,0))

        # Notebook
        style = ttk.Style()
        style.theme_use("default")
        style.configure("TNotebook",        background=self.BG,  borderwidth=0)
        style.configure("TNotebook.Tab",    background=self.CARD, foreground=self.MUTED,
                        padding=[16, 6],    font=("Segoe UI", 10))
        style.map("TNotebook.Tab",
                  background=[("selected", self.BG)],
                  foreground=[("selected", self.TEAL)])

        nb = ttk.Notebook(self._win)
        nb.pack(fill="both", expand=True, padx=24, pady=(0,20))

        login_tab  = tk.Frame(nb, bg=self.BG)
        signup_tab = tk.Frame(nb, bg=self.BG)
        nb.add(login_tab,  text="Sign In")
        nb.add(signup_tab, text="Create Account")

        self._build_login(login_tab)
        self._build_signup(signup_tab)

    def _field(self, parent, label, show=None):
        self._lbl(parent, label, fg=self.MUTED,
                  font=("Segoe UI", 9)).pack(anchor="w", pady=(12,2))
        e = self._entry(parent, show=show)
        e.pack(fill="x", ipady=6)
        return e

    def _password_field(self, parent, label):
        """A password field with a Show/Hide toggle so users can check typos."""
        # Label row with the "Show" toggle on the right
        row = tk.Frame(parent, bg=self.BG)
        row.pack(fill="x", pady=(12,2))
        self._lbl(row, label, fg=self.MUTED,
                  font=("Segoe UI", 9)).pack(side="left")

        e = self._entry(parent, show="\u2022")
        e.pack(fill="x", ipady=6)

        # "Show" checkbutton that toggles the mask
        show_var = tk.IntVar(value=0)
        def _toggle():
            e.config(show="" if show_var.get() else "\u2022")
        chk = tk.Checkbutton(
            row, text="Show", variable=show_var, command=_toggle,
            bg=self.BG, fg=self.MUTED, selectcolor=self.INPUT,
            activebackground=self.BG, activeforeground=self.TEAL,
            font=("Segoe UI", 9), bd=0, highlightthickness=0,
            cursor="hand2",
        )
        chk.pack(side="right")
        return e

    def _build_login(self, parent):
        parent.columnconfigure(0, weight=1)
        self._login_email = self._field(parent, "Email address")
        self._login_pass  = self._password_field(parent, "Password")

        self._login_err = self._lbl(parent, "", fg=self.RED,
                                    font=("Segoe UI", 9))
        self._login_err.pack(anchor="w", pady=(6,0))

        self._btn(parent, "Sign In & Activate",
                  cmd=self._do_login, accent=True).pack(fill="x", pady=(16,4))

        self._lbl(parent,
                  "Don't have an account? Use the Create Account tab.",
                  fg=self.MUTED, font=("Segoe UI", 8)).pack(pady=(8,0))

        self._lbl(parent,
                  "After paying on our website, sign in here to activate.",
                  fg=self.MUTED, font=("Segoe UI", 8)).pack()

    def _build_signup(self, parent):
        self._reg_name  = self._field(parent, "Full name")
        self._reg_org   = self._field(parent, "Organisation (optional)")
        self._reg_email = self._field(parent, "Email address")
        self._reg_pass  = self._password_field(parent, "Password")

        self._reg_err = self._lbl(parent, "", fg=self.RED,
                                  font=("Segoe UI", 9))
        self._reg_err.pack(anchor="w", pady=(6,0))

        self._btn(parent, "Create Account",
                  cmd=self._do_register, accent=True).pack(fill="x", pady=(16,4))

        self._lbl(parent,
                  "After creating your account, purchase a subscription\n"
                  "at prorisk-analytics.netlify.app, then sign in on the Sign In tab.",
                  fg=self.MUTED, font=("Segoe UI", 8),
                  justify="left").pack(pady=(8,0))

    def _do_login(self):
        email = self._login_email.get().strip()
        pw    = self._login_pass.get()
        if not email or not pw:
            self._login_err.config(text="Please enter your email and password.")
            return
        self._login_err.config(text="Signing in…")
        self._win.update()
        try:
            self._mgr.login(email, pw)
            self._login_err.config(text="Activating device…")
            self._win.update()
            data = self._mgr.activate()
            plan    = data.get("plan", "")
            expires = data.get("expires_at", "")[:10]
            self._win.destroy()
            messagebox.showinfo(
                "Activated",
                f"ProRisk activated successfully!\n\n"
                f"Plan:    {plan.title()}\n"
                f"Expires: {expires}"
            )
            self._result[0] = True
        except APIError as e:
            self._login_err.config(text=str(e))

    def _do_register(self):
        name  = self._reg_name.get().strip()
        org   = self._reg_org.get().strip()
        email = self._reg_email.get().strip()
        pw    = self._reg_pass.get()
        if not email or not pw:
            self._reg_err.config(text="Email and password are required.")
            return
        if not name:
            self._reg_err.config(text="Please enter your full name (shown on reports).")
            return
        self._reg_err.config(text="Creating account…")
        self._win.update()
        try:
            self._mgr.register(email, pw, name, org)
            self._reg_err.config(
                text="Account created! Please purchase a subscription\n"
                     "at prorisk-analytics.netlify.app, then sign in.",
                fg=self.TEAL,
            )
        except APIError as e:
            self._reg_err.config(text=str(e))

    def _on_close(self):
        self._result[0] = False
        self._win.destroy()


# ── Standalone test ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    fp = get_fingerprint()
    print(f"Fingerprint: {fp}")
    lm = LicenseManager(api_base="http://localhost:8000")
    licensed = lm.check()
    print(f"Licensed: {licensed}")
