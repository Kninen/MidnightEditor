"""
Midnight Editor (PySide6)
-------------------------
Qt/PySide6 port of the previous tkinter implementation.

Run:
    python notepad.py

Dependency:
    pip install pyside6
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass, asdict
from pathlib import Path
import subprocess
from typing import Callable, Optional

if os.name == "nt":
    import winreg


try:
    from PySide6.QtCore import Qt, QEvent, QEventLoop, QDir, QRect, QSize, QRegularExpression, QTimer
    from PySide6.QtGui import (
        QAction,
        QActionGroup,
        QColor,
        QFont,
        QIcon,
        QImage,
        QKeySequence,
        QShortcut,
        QPainter,
        QPalette,
        QPixmap,
        QShowEvent,
        QSyntaxHighlighter,
        QTextCharFormat,
        QTextCursor,
        QTextDocument,
        QTextFormat,
        QTextOption,
    )
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtPrintSupport import QPrintDialog, QPrinter
    from PySide6.QtWidgets import (
        QApplication,
        QDialog,
        QDialogButtonBox,
        QColorDialog,
        QFileDialog,
        QFileSystemModel,
        QFormLayout,
        QGridLayout,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QMainWindow,
        QMenu,
        QMessageBox,
        QInputDialog,
        QPushButton,
        QScrollArea,
        QStatusBar,
        QSplitter,
        QTabBar,
        QTabWidget,
        QTreeView,
        QVBoxLayout,
        QWidget,
        QPlainTextEdit,
        QTextEdit,
        QCheckBox,
        QFontDialog,
        QSpinBox,
    )
except Exception:
    print("PySide6 is required. Install it with: pip install pyside6")
    raise


APP_TITLE = "Midnight Editor"
APP_VERSION = "1.0"
MAX_RECENT_FILES = 10
WARN_OPEN_BYTES = 5 * 1024 * 1024
HARD_OPEN_BYTES = 50 * 1024 * 1024
FOLDER_SIDEBAR_WIDTH = 250
OPENABLE_EXTENSIONS = frozenset(
    ".txt .log .md .ini .json .html .htm .xhtml .css .js .ts .tsx .php .xml .yml .yaml .sql .sh .c .h .cpp .hpp .py .rc .cmake .cfg .conf .bat .spec .reg .ps1 .psm1 .psd1 .ps1xml .pssc .psrc .cdxml".split()
)
# Extensions we offer for file association (excludes .bat to avoid breaking Windows 11 / cmd)
ASSOCIATION_EXTENSIONS = frozenset(OPENABLE_EXTENSIONS - {".bat"})


class Theme:
    LIGHT = "Light"
    DARK = "Dark"
    ALL = (LIGHT, DARK)


class Encoding:
    UTF8 = "UTF-8"
    UTF8_BOM = "UTF-8 with BOM"
    UTF16_LE = "UTF-16 LE"
    UTF16_BE = "UTF-16 BE"
    ANSI = "ANSI (cp1252)"
    ALL = (UTF8, UTF8_BOM, UTF16_LE, UTF16_BE, ANSI)


class LineEnding:
    CRLF = "Windows (CRLF)"
    LF = "Unix (LF)"
    CR = "Classic Mac (CR)"
    ALL = (CRLF, LF, CR)


def _app_dir() -> Path:
    here = Path(__file__).resolve().parent

    # Security hardening: avoid writing config next to the script by default.
    # Portable mode is opt-in via env var or marker file.
    portable_dir = here / ".midnight-editor"
    portable_enabled = (
        os.getenv("MIDNIGHT_EDITOR_PORTABLE", "").strip().lower() in {"1", "true", "yes", "on"}
        or (here / ".midnight-editor-portable").exists()
    )
    if portable_enabled:
        try:
            portable_dir.mkdir(exist_ok=True)
            return portable_dir
        except OSError:
            pass

    if os.name == "nt":
        base = os.getenv("APPDATA") or os.getenv("LOCALAPPDATA")
        if base:
            return Path(base) / "MidnightEditor"
        return Path.home() / "AppData" / "Roaming" / "MidnightEditor"

    xdg = os.getenv("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "midnight-editor"
    return Path.home() / ".midnight-editor"


SETTINGS_PATH = _app_dir() / "settings.json"


def _start_dir() -> Path:
    """Directory where the app (script or exe) lives. Used as fallback when last_open_dir is missing/invalid."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _winreg_exe_path() -> str | None:
    """Return exe path when running as frozen exe on Windows, else None."""
    if os.name != "nt":
        return None
    exe_path = sys.executable if getattr(sys, "frozen", False) else None
    if not exe_path or not Path(exe_path).exists():
        return None
    return str(Path(exe_path).resolve())


def _ensure_progid_and_app_win() -> bool:
    """Create ProgId and Applications keys if missing. Returns True on success."""
    if os.name != "nt":
        return False
    try:
        winreg  # noqa: B018
    except NameError:
        return False
    exe_path = _winreg_exe_path()
    if not exe_path:
        return False
    exe_name = Path(exe_path).name
    cmd = f'"{exe_path}" "%1"'
    H = winreg.HKEY_CURRENT_USER
    base = "Software\\Classes"

    def set_key(subkey: str, value_name: str, value: str) -> None:
        key = winreg.CreateKeyEx(H, f"{base}\\{subkey}", 0, winreg.KEY_SET_VALUE)
        try:
            winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, value)
        finally:
            winreg.CloseKey(key)

    set_key("MidnightEditorFile", "", "Midnight Editor Document")
    # Use the same icon as normal .txt files (Windows text document icon)
    set_key("MidnightEditorFile\\DefaultIcon", "", "%SystemRoot%\\System32\\imageres.dll,-102")
    app_key = winreg.CreateKeyEx(H, f"{base}\\MidnightEditorFile\\Application", 0, winreg.KEY_SET_VALUE)
    try:
        winreg.SetValueEx(app_key, "", 0, winreg.REG_SZ, "Midnight Editor")
        winreg.SetValueEx(app_key, "FriendlyAppName", 0, winreg.REG_SZ, "Midnight Editor")
    finally:
        winreg.CloseKey(app_key)
    set_key("MidnightEditorFile\\shell\\open\\command", "", cmd)
    set_key(f"Applications\\{exe_name}", "", "Midnight Editor")
    set_key(f"Applications\\{exe_name}\\shell\\open\\command", "", cmd)
    return True


def _set_extension_association_win(ext: str, associate: bool) -> bool:
    """Set or remove file association for one extension (e.g. '.txt'). Returns True on success."""
    if os.name != "nt":
        return False
    try:
        winreg  # noqa: B018
    except NameError:
        return False
    ext_key = ext if ext.startswith(".") else f".{ext}"
    H = winreg.HKEY_CURRENT_USER
    base = "Software\\Classes"
    full_ext = f"{base}\\{ext_key}"
    full_ow = f"{base}\\{ext_key}\\OpenWithProgids"
    if associate:
        if not _ensure_progid_and_app_win():
            return False
        key = winreg.CreateKeyEx(H, full_ext, 0, winreg.KEY_SET_VALUE)
        try:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "MidnightEditorFile")
        finally:
            winreg.CloseKey(key)
        ow_key = winreg.CreateKeyEx(H, full_ow, 0, winreg.KEY_SET_VALUE)
        try:
            winreg.SetValueEx(ow_key, "MidnightEditorFile", 0, winreg.REG_NONE, b"")
        finally:
            winreg.CloseKey(ow_key)
        return True
    else:
        try:
            key = winreg.OpenKey(H, full_ext, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE)
            try:
                val, _ = winreg.QueryValueEx(key, "")
                if val == "MidnightEditorFile":
                    winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "")
            finally:
                winreg.CloseKey(key)
        except OSError:
            pass
        try:
            ow_key = winreg.OpenKey(H, full_ow, 0, winreg.KEY_SET_VALUE)
            try:
                winreg.DeleteValue(ow_key, "MidnightEditorFile")
            except OSError:
                pass
            finally:
                winreg.CloseKey(ow_key)
        except OSError:
            pass
        return True


def _get_associated_extensions_win() -> set[str]:
    """Return set of extensions (e.g. '.txt') currently associated with Midnight Editor."""
    out: set[str] = set()
    if os.name != "nt":
        return out
    try:
        winreg  # noqa: B018
    except NameError:
        return out
    H = winreg.HKEY_CURRENT_USER
    base = "Software\\Classes"
    for ext in ASSOCIATION_EXTENSIONS:
        ext_key = ext if ext.startswith(".") else f".{ext}"
        try:
            key = winreg.OpenKey(H, f"{base}\\{ext_key}", 0, winreg.KEY_READ)
            try:
                val, _ = winreg.QueryValueEx(key, "")
                if val == "MidnightEditorFile":
                    out.add(ext_key)
            finally:
                winreg.CloseKey(key)
        except OSError:
            pass
    return out


def _unregister_all_file_associations_win() -> tuple[bool, str]:
    """Remove all file associations for Midnight Editor. Returns (success, message)."""
    if os.name != "nt":
        return False, "Only available on Windows."
    try:
        winreg  # noqa: B018
    except NameError:
        return False, "winreg not available."
    H = winreg.HKEY_CURRENT_USER
    base = "Software\\Classes"
    exe_path = _winreg_exe_path()
    exe_name = Path(exe_path).name if exe_path else "MidnightEditor.exe"
    for ext in ASSOCIATION_EXTENSIONS:
        ext_key = ext if ext.startswith(".") else f".{ext}"
        _set_extension_association_win(ext_key, False)
    try:
        for sub in (f"{base}\\MidnightEditorFile\\Application",
                    f"{base}\\MidnightEditorFile\\DefaultIcon",
                    f"{base}\\MidnightEditorFile\\shell\\open\\command",
                    f"{base}\\MidnightEditorFile\\shell\\open",
                    f"{base}\\MidnightEditorFile\\shell",
                    f"{base}\\MidnightEditorFile"):
            try:
                winreg.DeleteKey(H, sub)
            except OSError:
                pass
        for sub in (f"{base}\\Applications\\{exe_name}\\shell\\open\\command",
                    f"{base}\\Applications\\{exe_name}\\shell\\open",
                    f"{base}\\Applications\\{exe_name}\\shell",
                    f"{base}\\Applications\\{exe_name}"):
            try:
                winreg.DeleteKey(H, sub)
            except OSError:
                pass
    except OSError:
        pass
    return True, "All file associations for Midnight Editor have been removed."


def _register_file_associations_win(extensions: list[str] | None = None) -> tuple[bool, str]:
    """
    Register Midnight Editor with Windows for given extensions (e.g. ['.txt', '.py']).
    If extensions is None, register all ASSOCIATION_EXTENSIONS (excludes .bat).
    Returns (success, message). Only runs on Windows; when frozen (exe) uses sys.executable.
    """
    if os.name != "nt":
        return False, "Only available on Windows."
    try:
        winreg  # noqa: B018
    except NameError:
        return False, "winreg not available."
    if not _winreg_exe_path():
        return False, "Run the built MidnightEditor.exe, then use File → Register for file types. If registration fails when run from the exe, try right‑click MidnightEditor.exe → Run as administrator, then register again."
    exts = sorted(ASSOCIATION_EXTENSIONS) if extensions is None else [e if e.startswith(".") else f".{e}" for e in extensions]
    if not _ensure_progid_and_app_win():
        return False, "Could not create registry entries. Try running as administrator."
    for ext in exts:
        _set_extension_association_win(ext, True)
    return True, (
        "Registered. In Settings → Apps → Default apps → Choose default apps by file type, "
        "pick a type and select Midnight Editor. "
        "If Midnight Editor does not appear there, try running this app as administrator and registering again."
    )


@dataclass
class Settings:
    font_name: str = "Consolas"
    font_size: int = 16  # base size at 100%
    font_bold: bool = False
    font_italic: bool = False
    # Dark-only (kept for settings.json compatibility).
    theme: str = Theme.DARK
    word_wrap: bool = False
    show_line_numbers: bool = True
    line_number_bg: str = "#202020"
    line_number_fg: str = "#9AA0A6"
    current_line_indicator: str = "#0078D7"
    current_line_bg: str = "#242424"
    document_bg: str = "#1E1E1E"
    minimap_bg: str = "#1A1A1A"
    minimap_highlight_bg: str = "#0078D7"
    minimap_highlight_alpha: int = 80
    zoom_percent: int = 100
    window_opacity: int = 255  # 30..255
    tab_size: int = 4
    insert_spaces: bool = True
    show_whitespace: bool = False
    show_minimap: bool = False
    encoding: str = Encoding.UTF8
    line_ending: str = LineEnding.CRLF
    recent_files: list[str] = None  # type: ignore[assignment]
    last_open_dir: str = ""  # Last directory used in Open File / Open Folder; fallback is app dir.

    def __post_init__(self) -> None:
        if self.recent_files is None:
            self.recent_files = []
        # Dark-only
        self.theme = Theme.DARK
        if self.encoding not in Encoding.ALL:
            self.encoding = Encoding.UTF8
        if self.line_ending not in LineEnding.ALL:
            self.line_ending = LineEnding.CRLF
        self.zoom_percent = int(self.zoom_percent)
        self.window_opacity = int(self.window_opacity)
        self.tab_size = max(1, min(16, int(getattr(self, "tab_size", 4))))
        self.insert_spaces = bool(getattr(self, "insert_spaces", True))
        self.show_whitespace = bool(getattr(self, "show_whitespace", False))
        self.show_minimap = bool(getattr(self, "show_minimap", False))


def load_settings() -> Settings:
    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return Settings()

        # Migrate from old tkinter keys if present.
        font_bold = data.get("font_bold")
        font_italic = data.get("font_italic")
        if font_bold is None:
            font_bold = (data.get("font_weight") == "bold")
        if font_italic is None:
            font_italic = (data.get("font_slant") == "italic")

        filtered = {
            "font_name": data.get("font_name", "Consolas"),
            "font_size": data.get("font_size", 16),
            "font_bold": bool(font_bold),
            "font_italic": bool(font_italic),
            # Dark-only (ignore stored theme)
            "theme": Theme.DARK,
            "word_wrap": bool(data.get("word_wrap", False)),
            "show_line_numbers": bool(data.get("show_line_numbers", True)),
            "line_number_bg": data.get("line_number_bg", "#202020"),
            "line_number_fg": data.get("line_number_fg", "#9AA0A6"),
            "current_line_indicator": data.get("current_line_indicator", "#0078D7"),
            "current_line_bg": data.get("current_line_bg", "#242424"),
            "document_bg": data.get("document_bg", "#1E1E1E"),
            "minimap_bg": data.get("minimap_bg", "#1A1A1A"),
            "minimap_highlight_bg": data.get("minimap_highlight_bg", "#0078D7"),
            "minimap_highlight_alpha": max(0, min(255, int(data.get("minimap_highlight_alpha", 80)))),
            "zoom_percent": data.get("zoom_percent", 100),
            "window_opacity": data.get("window_opacity", 255),
            "tab_size": data.get("tab_size", 4),
            "insert_spaces": data.get("insert_spaces", True),
            "show_whitespace": data.get("show_whitespace", False),
            "show_minimap": data.get("show_minimap", False),
            "encoding": data.get("encoding", Encoding.UTF8),
            "line_ending": data.get("line_ending", LineEnding.CRLF),
            "recent_files": [p for p in (data.get("recent_files") or []) if isinstance(p, str)],
            "last_open_dir": (data.get("last_open_dir") or "").strip() if isinstance(data.get("last_open_dir"), str) else "",
        }
        return Settings(**filtered)
    except Exception:
        return Settings()


def _initial_open_dir(settings: Settings) -> str:
    """Directory to show in Open File / Open Folder dialog. Uses last_open_dir if it exists, else app directory."""
    d = (settings.last_open_dir or "").strip()
    if d:
        p = Path(d)
        try:
            if p.is_dir():
                return str(p.resolve())
        except OSError:
            pass
    return str(_start_dir())


def qcolor_from_str(value: str, fallback_hex: str) -> QColor:
    c = QColor(value)
    if c.isValid():
        return c
    return QColor(fallback_hex)


def apply_dark_mode(app: QApplication) -> None:
    # On Windows, set a default UI font so Qt doesn't fall back to old bitmap fonts (e.g. 8514oem)
    # that trigger "DirectWrite: CreateFontFaceFromHDC() failed" in qt.qpa.fonts.
    if os.name == "nt":
        try:
            app.setFont(QFont("Segoe UI", 9))
        except Exception:
            pass

    # A consistent dark UI across widgets on Windows usually works best with Fusion.
    try:
        app.setStyle("Fusion")
    except Exception:
        pass

    highlight = QColor("#0078D7")
    highlighted_text = QColor("#FFFFFF")

    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor("#202020"))
    pal.setColor(QPalette.ColorRole.WindowText, QColor("#D4D4D4"))
    pal.setColor(QPalette.ColorRole.Base, QColor("#1E1E1E"))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#202020"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#2A2A2A"))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor("#D4D4D4"))
    pal.setColor(QPalette.ColorRole.Text, QColor("#D4D4D4"))
    pal.setColor(QPalette.ColorRole.Button, QColor("#2A2A2A"))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor("#D4D4D4"))
    pal.setColor(QPalette.ColorRole.BrightText, QColor("#FFFFFF"))
    pal.setColor(QPalette.ColorRole.Link, QColor("#4DA3FF"))
    pal.setColor(QPalette.ColorRole.Highlight, highlight)
    pal.setColor(QPalette.ColorRole.HighlightedText, highlighted_text)
    app.setPalette(pal)

    # Dark blue theme: checkboxes (unchecked=dark blue, checked=accent), separators, text inputs
    app.setStyleSheet(
        "QCheckBox::indicator { background-color: #1a2a4a; border: 1px solid #2a3a5a; border-radius: 2px; width: 14px; height: 14px; }"
        "QCheckBox::indicator:checked { background-color: #0078D7; border-color: #0078D7; }"
        "QCheckBox::indicator:hover { border-color: #3a5a8a; }"
        "QMenu::separator { background-color: #606060; height: 1px; margin: 2px 4px; }"
        "QLineEdit { background-color: #1a2a4a; color: #ffffff; border: 1px solid #2a3a5a; border-radius: 2px; padding: 4px; selection-background-color: #0078D7; }"
        "QSpinBox { background-color: #1a2a4a; color: #ffffff; border: 1px solid #2a3a5a; border-radius: 2px; padding: 4px; selection-background-color: #0078D7; }"
    )


def save_settings(s: Settings) -> None:
    try:
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(SETTINGS_PATH, json.dumps(asdict(s), indent=2), encoding="utf-8")
    except Exception:
        pass


def _format_bytes(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    kb = n / 1024.0
    if kb < 1024:
        return f"{kb:.1f} KB"
    mb = kb / 1024.0
    if mb < 1024:
        return f"{mb:.1f} MB"
    gb = mb / 1024.0
    return f"{gb:.2f} GB"


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                # Best effort (some FS / environments may not support it).
                pass
        os.replace(tmp, path)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def atomic_write_text(path: Path, text: str, *, encoding: str = "utf-8") -> None:
    atomic_write_bytes(path, text.encode(encoding))


def detect_encoding(raw: bytes) -> str:
    if raw.startswith(b"\xEF\xBB\xBF"):
        return Encoding.UTF8_BOM
    if raw.startswith(b"\xFF\xFE"):
        return Encoding.UTF16_LE
    if raw.startswith(b"\xFE\xFF"):
        return Encoding.UTF16_BE
    try:
        raw.decode("utf-8")
        return Encoding.UTF8
    except UnicodeDecodeError:
        return Encoding.ANSI


def decode_bytes(raw: bytes, enc: str) -> str:
    if enc == Encoding.UTF8:
        return raw.decode("utf-8")
    if enc == Encoding.UTF8_BOM:
        return raw.decode("utf-8-sig")
    if enc == Encoding.UTF16_LE:
        return raw.decode("utf-16-le")
    if enc == Encoding.UTF16_BE:
        return raw.decode("utf-16-be")
    return raw.decode("cp1252", errors="replace")


def encode_text(text: str, enc: str) -> bytes:
    if enc == Encoding.UTF8:
        return text.encode("utf-8", errors="strict")
    if enc == Encoding.UTF8_BOM:
        return text.encode("utf-8-sig", errors="strict")
    if enc == Encoding.UTF16_LE:
        return text.encode("utf-16-le", errors="strict")
    if enc == Encoding.UTF16_BE:
        return text.encode("utf-16-be", errors="strict")
    # ANSI (cp1252): strict by default to prevent silent data loss.
    return text.encode("cp1252", errors="strict")


def detect_line_ending(text: str) -> str:
    if "\r\n" in text:
        return LineEnding.CRLF
    if "\r" in text:
        return LineEnding.CR
    return LineEnding.LF


def normalize_line_endings(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def apply_line_endings(text: str, le: str) -> str:
    if le == LineEnding.LF:
        return text
    if le == LineEnding.CR:
        return text.replace("\n", "\r")
    return text.replace("\n", "\r\n")


# --- CSS Un-minify / Minify (Format selection or whole document) ---
def _css_protect_strings(text: str) -> tuple[str, list[str]]:
    """Replace "..." and '...' with placeholders; return (modified_text, list of original strings)."""
    placeholders: list[str] = []
    def repl_double(m: re.Match) -> str:
        placeholders.append(m.group(0))
        return f"\x00CSS_PLACEHOLDER_{len(placeholders) - 1}\x00"
    def repl_single(m: re.Match) -> str:
        placeholders.append(m.group(0))
        return f"\x00CSS_PLACEHOLDER_{len(placeholders) - 1}\x00"
    t = re.sub(r'"(?:[^"\\]|\\.)*"', repl_double, text)
    t = re.sub(r"'(?:[^'\\]|\\.)*'", repl_single, t)
    return t, placeholders


def _css_restore_strings(text: str, placeholders: list[str]) -> str:
    for i, p in enumerate(placeholders):
        text = text.replace(f"\x00CSS_PLACEHOLDER_{i}\x00", p)
    return text


def unminify_css(css: str, indent: str = "  ") -> str:
    """Beautify minified CSS: newlines and indentation."""
    css = css.strip()
    if not css:
        return css
    t, placeholders = _css_protect_strings(css)
    # Add newlines at structural boundaries (respect parens so @media ( ... ) stays one block)
    brace_depth = 0
    paren_depth = 0
    out: list[str] = []
    i = 0
    while i < len(t):
        c = t[i]
        if c == "(":
            paren_depth += 1
            out.append(c)
            i += 1
        elif c == ")":
            paren_depth -= 1
            out.append(c)
            i += 1
        elif c == "{":
            brace_depth += 1
            out.append(c)
            out.append("\n")
            i += 1
        elif c == "}":
            brace_depth -= 1
            out.append("\n")
            out.append(c)
            out.append("\n")
            i += 1
        elif c == ";" and brace_depth >= 1 and paren_depth == 0:
            out.append(c)
            out.append("\n")
            i += 1
        else:
            out.append(c)
            i += 1
    t = "".join(out)
    # Collapse multiple newlines, trim lines
    lines = [line.strip() for line in t.splitlines()]
    # Remove empty lines between non-empty, but keep single blank between rule blocks if desired
    filtered: list[str] = []
    for line in lines:
        if line or (filtered and filtered[-1] != ""):
            filtered.append(line)
    # Indent by brace depth
    depth = 0
    result: list[str] = []
    for line in filtered:
        if line.startswith("}"):
            depth = max(0, depth - 1)
        result.append(indent * depth + line)
        for ch in line:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth = max(0, depth - 1)
    out_str = "\n".join(result).strip()
    return _css_restore_strings(out_str, placeholders)


def minify_css(css: str) -> str:
    """Minify CSS: remove unnecessary whitespace and comments."""
    css = css.strip()
    if not css:
        return css
    t, placeholders = _css_protect_strings(css)
    # Remove /* ... */ comments
    t = re.sub(r"/\*.*?\*/", "", t, flags=re.DOTALL)
    # Collapse whitespace to single space
    t = re.sub(r"\s+", " ", t)
    # Remove space around ; { }
    t = re.sub(r"\s*;\s*", ";", t)
    t = re.sub(r"\s*\{\s*", "{", t)
    t = re.sub(r"\s*\}\s*", "}", t)
    t = re.sub(r"\s*:\s*", ": ", t)  # keep one space after :
    t = t.strip()
    return _css_restore_strings(t, placeholders)


# --- Tidy / Format for HTML, JSON, Python, JS, CSS (like Notepad++ TextFX) ---
# Returns formatted string, or None on error / unsupported.
TIDY_RESULT = Optional[str]
TIDY_FN = Callable[[str], TIDY_RESULT]
_last_python_tidy_error: Optional[str] = None  # surfaced when frozen exe format fails

# Inline/void HTML elements that don't get a newline after opening tag
HTML_INLINE = frozenset(
    "area base br col embed hr img input link meta param source track wbr".split()
)


def tidy_html(html: str, indent_str: str = "  ") -> TIDY_RESULT:
    """Simple HTML tidy: indent tags, newlines. Preserves content."""
    html = html.strip()
    if not html:
        return html
    try:
        # Protect script/style content so we don't add newlines inside them
        protected: list[str] = []

        def protect_script(m: re.Match) -> str:
            protected.append(m.group(0))
            return f"\x00TIDY_PROT_{len(protected) - 1}\x00"

        t = re.sub(r"<script[^>]*>.*?</script>", protect_script, html, flags=re.DOTALL | re.IGNORECASE)
        t = re.sub(r"<style[^>]*>.*?</style>", protect_script, t, flags=re.DOTALL | re.IGNORECASE)
        # Find tags and build output with newlines and indent
        depth = 0
        out: list[str] = []
        i = 0
        while i < len(t):
            if t[i] == "<":
                # Skip to end of tag
                j = i
                while j < len(t) and t[j] != ">":
                    j += 1
                if j >= len(t):
                    out.append(t[i:])
                    break
                tag_content = t[i : j + 1]
                # Trim whitespace before this tag
                while out and out[-1].strip() == "":
                    out.pop()
                # Closing tag: decrease depth, newline, indent, tag
                if tag_content.startswith("</"):
                    depth = max(0, depth - 1)
                    out.append("\n")
                    out.append(indent_str * depth)
                    out.append(tag_content)
                # Opening tag
                else:
                    # Check if inline/void
                    tag_match = re.match(r"<\s*(\w+)", tag_content, re.IGNORECASE)
                    tag_name = (tag_match.group(1).lower() if tag_match else "")
                    out.append("\n")
                    out.append(indent_str * depth)
                    out.append(tag_content)
                    if tag_name and tag_name not in HTML_INLINE and not tag_content.rstrip().endswith("/>"):
                        depth += 1
                i = j + 1
            else:
                # Text: collect until next <
                j = t.find("<", i)
                if j < 0:
                    text = t[i:].strip()
                    if text:
                        out.append("\n")
                        out.append(indent_str * depth)
                        out.append(text)
                    break
                text = t[i:j].strip()
                if text:
                    out.append("\n")
                    out.append(indent_str * depth)
                    out.append(text)
                i = j
        result = "".join(out).strip()
        for idx, p in enumerate(protected):
            result = result.replace(f"\x00TIDY_PROT_{idx}\x00", p)
        return result
    except Exception:
        return None


def tidy_json(text: str, indent: int = 2) -> TIDY_RESULT:
    """Format JSON with indentation."""
    text = text.strip()
    if not text:
        return text
    try:
        obj = json.loads(text)
        return json.dumps(obj, indent=indent, ensure_ascii=False)
    except Exception:
        return None


def tidy_python(text: str) -> TIDY_RESULT:
    """Format Python with black or autopep8 (in-process first, then subprocess when not frozen)."""
    global _last_python_tidy_error
    _last_python_tidy_error = None
    text = text.strip()
    if not text:
        return text
    frozen = getattr(sys, "frozen", False)
    # In frozen exe, black may fail if cache dir is read-only; use a writable temp dir.
    if frozen:
        os.environ.pop("BLACK_CACHE_DIR", None)
        cache_dir = os.path.join(tempfile.gettempdir(), "black_cache")
        try:
            os.makedirs(cache_dir, exist_ok=True)
            os.environ["BLACK_CACHE_DIR"] = cache_dir
        except Exception:
            pass
    # In frozen exe, black's mypyc .pyd files need a runtime module PyInstaller doesn't bundle;
    # try autopep8 first (pure Python) so formatting works. Otherwise prefer black then autopep8.
    if frozen:
        try:
            import autopep8
            return autopep8.fix_code(text)
        except Exception as e:
            _last_python_tidy_error = str(e)
    try:
        import black
        return black.format_str(text, mode=black.Mode())
    except Exception as e:
        if frozen:
            _last_python_tidy_error = _last_python_tidy_error or str(e)
        pass
    if not frozen:
        try:
            import autopep8
            return autopep8.fix_code(text)
        except Exception:
            pass
    # When not frozen, fall back to subprocess in case formatter is in another env.
    if not frozen:
        for cmd in (["python", "-m", "black", "-q", "-"], [sys.executable, "-m", "black", "-q", "-"],
                    ["python", "-m", "autopep8", "-"], [sys.executable, "-m", "autopep8", "-"]):
            try:
                r = subprocess.run(
                    cmd, input=text.encode("utf-8"), capture_output=True, timeout=10, cwd=os.getcwd()
                )
                if r.returncode == 0 and r.stdout:
                    return r.stdout.decode("utf-8", errors="replace").rstrip()
            except (OSError, Exception):
                continue
    return None


def tidy_js(text: str) -> TIDY_RESULT:
    """Format JavaScript with jsbeautifier (bundled when frozen) or npx js-beautify."""
    text = text.strip()
    if not text:
        return text
    try:
        import jsbeautifier  # type: ignore[import-untyped]
        opts = jsbeautifier.default_options()
        opts.indent_size = 2
        return jsbeautifier.beautify(text, opts)
    except Exception:
        pass
    if not getattr(sys, "frozen", False):
        try:
            r = subprocess.run(
                ["npx", "--yes", "js-beautify", "--stdin"],
                input=text.encode("utf-8"),
                capture_output=True,
                timeout=15,
                cwd=os.getcwd(),
            )
            if r.returncode == 0 and r.stdout:
                return r.stdout.decode("utf-8", errors="replace").rstrip()
        except (OSError, Exception):
            pass
    return None


def _tidy_for_extension(ext: str) -> Optional[TIDY_FN]:
    """Return the tidy function for this file extension, or None."""
    ext = ext.lower()
    if ext in (".html", ".htm", ".xhtml"):
        return tidy_html
    if ext == ".json":
        return tidy_json
    if ext == ".py":
        return tidy_python
    if ext in (".js", ".mjs", ".cjs", ".ts", ".tsx"):
        return tidy_js
    if ext == ".css":
        return unminify_css  # CSS "tidy" = unminify
    return None


class LineNumberArea(QWidget):
    def __init__(self, editor: "CodeEditor") -> None:
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:  # type: ignore[override]
        return QSize(self._editor.line_number_area_width(), 0)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        self._editor.line_number_area_paint_event(event)


# --- HTML syntax highlighting (Notepad++ style) ---
# Colors chosen to match a dark theme; tag brackets <>, tag names, attributes, values, comments.
HTML_TAG_BRACKET = QColor("#808080")       # < and >
HTML_TAG_NAME = QColor("#569CD6")         # div, span, etc.
HTML_ATTR_NAME = QColor("#9CDCFE")        # class, id, href
HTML_ATTR_VALUE = QColor("#CE9178")       # "value" or 'value'
HTML_COMMENT = QColor("#6A9955")          # <!-- ... -->


class HtmlHighlighter(QSyntaxHighlighter):
    """Highlights HTML tags, attributes, values, and comments so < and > get distinct colors."""

    def __init__(self, parent: QTextDocument) -> None:
        super().__init__(parent)
        self._fmt_bracket = self._make_format(HTML_TAG_BRACKET)
        self._fmt_tag = self._make_format(HTML_TAG_NAME)
        self._fmt_attr = self._make_format(HTML_ATTR_NAME)
        self._fmt_value = self._make_format(HTML_ATTR_VALUE)
        self._fmt_comment = self._make_format(HTML_COMMENT)

    @staticmethod
    def _make_format(color: QColor) -> QTextCharFormat:
        fmt = QTextCharFormat()
        fmt.setForeground(color)
        return fmt

    def highlightBlock(self, text: str) -> None:
        # 1) Comments: <!-- ... --> (non-greedy, single line)
        comment_ranges: list[tuple[int, int]] = []
        for m in re.finditer(r"<!--.*?-->", text):
            comment_ranges.append((m.start(), m.end()))
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_comment)

        def inside_comment(idx: int) -> bool:
            return any(s <= idx < e for s, e in comment_ranges)

        # 2) Tags: < ... > (skip if < is inside a comment)
        pos = 0
        while True:
            open_ = text.find("<", pos)
            if open_ < 0:
                break
            if inside_comment(open_):
                pos = open_ + 1
                continue
            close_ = text.find(">", open_)
            if close_ < 0:
                break
            inner = text[open_ + 1 : close_]
            # Bracket <
            self.setFormat(open_, 1, self._fmt_bracket)
            # Optional / and tag name
            tag_match = re.match(r"\s*(/?)(\w+)", inner)
            if tag_match:
                slash_len = len(tag_match.group(1))
                name_len = len(tag_match.group(2))
                start = open_ + 1
                if slash_len:
                    start += slash_len
                self.setFormat(start, name_len, self._fmt_tag)
            # Attribute name = "value" or 'value' in the rest of inner
            rest_start = tag_match.end(2) if tag_match else 0
            rest = inner[rest_start:]
            for attr_m in re.finditer(r"\s+(\w+)\s*=\s*([\"'])(.*?)\2", rest):
                attr_start = open_ + 1 + rest_start + attr_m.start(1)
                self.setFormat(attr_start, len(attr_m.group(1)), self._fmt_attr)
                value_start = open_ + 1 + rest_start + attr_m.start(3)
                self.setFormat(value_start, len(attr_m.group(3)), self._fmt_value)
            # Bracket >
            self.setFormat(close_, 1, self._fmt_bracket)
            pos = close_ + 1


# --- Shared syntax highlight colors (dark theme) ---
SYNTAX_KEYWORD = QColor("#569CD6")
SYNTAX_STRING = QColor("#CE9178")
SYNTAX_COMMENT = QColor("#6A9955")
SYNTAX_NUMBER = QColor("#B5CEA8")
SYNTAX_FUNCTION = QColor("#DCDCAA")
SYNTAX_DECORATOR = QColor("#C586C0")


def _make_highlight_format(color: QColor) -> QTextCharFormat:
    fmt = QTextCharFormat()
    fmt.setForeground(color)
    return fmt


# --- Python ---
PYTHON_KEYWORDS = frozenset(
    (
        "and", "as", "assert", "async", "await", "break", "class", "continue", "def", "del",
        "elif", "else", "except", "finally", "for", "from", "global", "if", "import", "in",
        "is", "lambda", "nonlocal", "not", "or", "pass", "raise", "return", "try", "while",
        "with", "yield", "True", "False", "None",
    )
)


class PythonHighlighter(QSyntaxHighlighter):
    def __init__(self, parent: QTextDocument) -> None:
        super().__init__(parent)
        self._fmt_keyword = _make_highlight_format(SYNTAX_KEYWORD)
        self._fmt_string = _make_highlight_format(SYNTAX_STRING)
        self._fmt_comment = _make_highlight_format(SYNTAX_COMMENT)
        self._fmt_number = _make_highlight_format(SYNTAX_NUMBER)
        self._fmt_function = _make_highlight_format(SYNTAX_FUNCTION)
        self._fmt_decorator = _make_highlight_format(SYNTAX_DECORATOR)

    def highlightBlock(self, text: str) -> None:
        # Comments (# to EOL)
        for m in re.finditer(r"#.*$", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_comment)
        # Strings: triple-quoted on one line, then double/single quoted
        for m in re.finditer(r'""".*?"""', text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_string)
        for m in re.finditer(r"'''.*?'''", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_string)
        for m in re.finditer(r'"(?:[^"\\]|\\.)*"', text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_string)
        for m in re.finditer(r"'(?:[^'\\]|\\.)*'", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_string)
        # Rest of line (skip comment) for keywords/numbers/decorators/def/class
        comment_end = text.find("#")
        comment_end = len(text) if comment_end < 0 else comment_end
        # Numbers
        for m in re.finditer(r"\b[0-9]+\.?[0-9]*\b", text[:comment_end]):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_number)
        # Keywords (whole words, not inside strings – simple: whole line before #)
        for m in re.finditer(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\b", text[:comment_end]):
            if m.group(1) in PYTHON_KEYWORDS:
                self.setFormat(m.start(), m.end() - m.start(), self._fmt_keyword)
        # Decorators @...
        for m in re.finditer(r"@[a-zA-Z_][a-zA-Z0-9_.]*", text[:comment_end]):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_decorator)
        # def name( and class Name(
        for m in re.finditer(r"\b(def|class)\s+([a-zA-Z_][a-zA-Z0-9_]*)", text[:comment_end]):
            self.setFormat(m.start(2), m.end(2) - m.start(2), self._fmt_function)


# --- CSS ---
class CssHighlighter(QSyntaxHighlighter):
    def __init__(self, parent: QTextDocument) -> None:
        super().__init__(parent)
        self._fmt_comment = _make_highlight_format(SYNTAX_COMMENT)
        self._fmt_string = _make_highlight_format(SYNTAX_STRING)
        self._fmt_property = _make_highlight_format(HTML_ATTR_NAME)  # property names
        self._fmt_value = _make_highlight_format(SYNTAX_STRING)      # values (reuse string color)
        self._fmt_selector = _make_highlight_format(SYNTAX_FUNCTION)  # selectors

    def highlightBlock(self, text: str) -> None:
        # Comments /* ... */
        for m in re.finditer(r"/\*.*?\*/", text, re.DOTALL):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_comment)
        # Strings "..." or '...'
        for m in re.finditer(r'["\'].*?["\']', text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_string)
        # property: value;  (property name before :)
        for m in re.finditer(r"([a-zA-Z-]+)\s*:", text):
            self.setFormat(m.start(1), m.end(1) - m.start(1), self._fmt_property)
        # Selectors: word before { (simplified: first word on line before {)
        for m in re.finditer(r"([.#]?[a-zA-Z_-][a-zA-Z0-9_.-]*)\s*\{", text):
            self.setFormat(m.start(1), m.end(1) - m.start(1), self._fmt_selector)


# --- JavaScript ---
JS_KEYWORDS = frozenset(
    (
        "break", "case", "catch", "class", "const", "continue", "debugger", "default",
        "delete", "do", "else", "export", "extends", "finally", "for", "function", "if",
        "import", "in", "instanceof", "let", "new", "return", "super", "switch", "this",
        "throw", "try", "typeof", "var", "void", "while", "with", "yield", "async", "await",
        "true", "false", "null",
    )
)


class JavascriptHighlighter(QSyntaxHighlighter):
    def __init__(self, parent: QTextDocument) -> None:
        super().__init__(parent)
        self._fmt_keyword = _make_highlight_format(SYNTAX_KEYWORD)
        self._fmt_string = _make_highlight_format(SYNTAX_STRING)
        self._fmt_comment = _make_highlight_format(SYNTAX_COMMENT)
        self._fmt_number = _make_highlight_format(SYNTAX_NUMBER)
        self._fmt_function = _make_highlight_format(SYNTAX_FUNCTION)

    def highlightBlock(self, text: str) -> None:
        # Single-line comments
        for m in re.finditer(r"//.*$", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_comment)
        # Multi-line /* ... */ (single line only in this block)
        for m in re.finditer(r"/\*.*?\*/", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_comment)
        # Strings: "..." '...' `...`
        for m in re.finditer(r'["\'`](?:[^"\'`\\]|\\.)*["\'`]', text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_string)
        # Numbers
        for m in re.finditer(r"\b[0-9]+\.?[0-9]*\b", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_number)
        # Keywords
        for m in re.finditer(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\b", text):
            if m.group(1) in JS_KEYWORDS:
                self.setFormat(m.start(), m.end() - m.start(), self._fmt_keyword)
        # function name(
        for m in re.finditer(r"\bfunction\s+([a-zA-Z_][a-zA-Z0-9_]*)", text):
            self.setFormat(m.start(1), m.end(1) - m.start(1), self._fmt_function)


# --- PHP (keywords, strings, comments; optional HTML can be complex, skip for simplicity) ---
PHP_KEYWORDS = frozenset(
    (
        "abstract", "and", "array", "as", "break", "callable", "case", "catch", "class",
        "clone", "const", "continue", "declare", "default", "die", "do", "echo", "else",
        "elseif", "empty", "enddeclare", "endfor", "endforeach", "endif", "endswitch",
        "endwhile", "eval", "exit", "extends", "final", "finally", "for", "foreach",
        "function", "global", "goto", "if", "implements", "include", "include_once",
        "instanceof", "insteadof", "interface", "isset", "list", "namespace", "new",
        "or", "print", "private", "protected", "public", "require", "require_once",
        "return", "static", "switch", "throw", "trait", "try", "unset", "use", "var",
        "while", "xor", "yield", "true", "false", "null",
    )
)


class PhpHighlighter(QSyntaxHighlighter):
    def __init__(self, parent: QTextDocument) -> None:
        super().__init__(parent)
        self._fmt_keyword = _make_highlight_format(SYNTAX_KEYWORD)
        self._fmt_string = _make_highlight_format(SYNTAX_STRING)
        self._fmt_comment = _make_highlight_format(SYNTAX_COMMENT)
        self._fmt_number = _make_highlight_format(SYNTAX_NUMBER)
        self._fmt_variable = _make_highlight_format(HTML_ATTR_VALUE)  # $var
        self._fmt_tag = _make_highlight_format(HTML_TAG_BRACKET)     # <?php ?>

    def highlightBlock(self, text: str) -> None:
        # PHP open/close tags
        for m in re.finditer(r"<\?php|\?>", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_tag)
        # Single-line // and # comments
        for m in re.finditer(r"(?://|#).*$", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_comment)
        for m in re.finditer(r"/\*.*?\*/", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_comment)
        # Strings "..." '...' (simple)
        for m in re.finditer(r'["\'].*?["\']', text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_string)
        # Variables $var
        for m in re.finditer(r"\$[a-zA-Z_][a-zA-Z0-9_]*", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_variable)
        # Numbers
        for m in re.finditer(r"\b[0-9]+\.?[0-9]*\b", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_number)
        # Keywords
        for m in re.finditer(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\b", text):
            if m.group(1) in PHP_KEYWORDS:
                self.setFormat(m.start(), m.end() - m.start(), self._fmt_keyword)


# --- JSON ---
class JsonHighlighter(QSyntaxHighlighter):
    def __init__(self, parent: QTextDocument) -> None:
        super().__init__(parent)
        self._fmt_key = _make_highlight_format(HTML_ATTR_NAME)   # key before :
        self._fmt_string = _make_highlight_format(SYNTAX_STRING)
        self._fmt_number = _make_highlight_format(SYNTAX_NUMBER)
        self._fmt_literal = _make_highlight_format(SYNTAX_KEYWORD)  # true, false, null

    def highlightBlock(self, text: str) -> None:
        for m in re.finditer(r'("(?:[^"\\]|\\.)*")\s*:', text):
            self.setFormat(m.start(1), m.end(1) - m.start(1), self._fmt_key)  # key only
        for m in re.finditer(r'"(?:[^"\\]|\\.)*"(?!\s*:)', text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_string)
        for m in re.finditer(r"\b[0-9]+\.?[0-9]*([eE][+-]?[0-9]+)?\b", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_number)
        for m in re.finditer(r"\b(true|false|null)\b", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_literal)


# --- Markdown ---
class MarkdownHighlighter(QSyntaxHighlighter):
    def __init__(self, parent: QTextDocument) -> None:
        super().__init__(parent)
        self._fmt_header = _make_highlight_format(SYNTAX_KEYWORD)
        self._fmt_bold = _make_highlight_format(SYNTAX_FUNCTION)
        self._fmt_code = _make_highlight_format(SYNTAX_STRING)
        self._fmt_link = _make_highlight_format(HTML_ATTR_VALUE)
        self._fmt_comment = _make_highlight_format(SYNTAX_COMMENT)

    def highlightBlock(self, text: str) -> None:
        # Headers # ## ###
        for m in re.finditer(r"^#{1,6}\s+.+", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_header)
        # Inline code `...`
        for m in re.finditer(r"`[^`]+`", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_code)
        # Bold **...**
        for m in re.finditer(r"\*\*[^*]+\*\*", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_bold)
        for m in re.finditer(r"__[^_]+__", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_bold)
        # Links [text](url)
        for m in re.finditer(r"\[([^\]]+)\]\(([^)]+)\)", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_link)
        # Fenced code block line (```)
        if re.match(r"^```", text.strip()):
            self.setFormat(0, len(text), self._fmt_comment)


# --- TypeScript (JS + type/interface/type keyword and : type) ---
TS_KEYWORDS = JS_KEYWORDS | frozenset(
    ("type", "interface", "implements", "enum", "namespace", "abstract", "declare", "readonly", "keyof")
)


class TypeScriptHighlighter(QSyntaxHighlighter):
    def __init__(self, parent: QTextDocument) -> None:
        super().__init__(parent)
        self._fmt_keyword = _make_highlight_format(SYNTAX_KEYWORD)
        self._fmt_string = _make_highlight_format(SYNTAX_STRING)
        self._fmt_comment = _make_highlight_format(SYNTAX_COMMENT)
        self._fmt_number = _make_highlight_format(SYNTAX_NUMBER)
        self._fmt_function = _make_highlight_format(SYNTAX_FUNCTION)
        self._fmt_type = _make_highlight_format(SYNTAX_DECORATOR)  # type names

    def highlightBlock(self, text: str) -> None:
        for m in re.finditer(r"//.*$", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_comment)
        for m in re.finditer(r"/\*.*?\*/", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_comment)
        for m in re.finditer(r'["\'`](?:[^"\'`\\]|\\.)*["\'`]', text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_string)
        for m in re.finditer(r"\b[0-9]+\.?[0-9]*\b", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_number)
        for m in re.finditer(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\b", text):
            if m.group(1) in TS_KEYWORDS:
                self.setFormat(m.start(), m.end() - m.start(), self._fmt_keyword)
        for m in re.finditer(r"\bfunction\s+([a-zA-Z_][a-zA-Z0-9_]*)", text):
            self.setFormat(m.start(1), m.end(1) - m.start(1), self._fmt_function)
        for m in re.finditer(r":\s*([A-Za-z_][A-Za-z0-9_<>,\s\[\]]*?)(?=[;),\]}\n])", text):
            self.setFormat(m.start(1), m.end(1) - m.start(1), self._fmt_type)


# --- XML (same style as HTML) ---
class XmlHighlighter(QSyntaxHighlighter):
    def __init__(self, parent: QTextDocument) -> None:
        super().__init__(parent)
        self._fmt_bracket = self._make_format(HTML_TAG_BRACKET)
        self._fmt_tag = self._make_format(HTML_TAG_NAME)
        self._fmt_attr = self._make_format(HTML_ATTR_NAME)
        self._fmt_value = self._make_format(HTML_ATTR_VALUE)
        self._fmt_comment = self._make_format(HTML_COMMENT)

    @staticmethod
    def _make_format(color: QColor) -> QTextCharFormat:
        fmt = QTextCharFormat()
        fmt.setForeground(color)
        return fmt

    def highlightBlock(self, text: str) -> None:
        for m in re.finditer(r"<!--.*?-->", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_comment)
        pos = 0
        while True:
            open_ = text.find("<", pos)
            if open_ < 0:
                break
            close_ = text.find(">", open_)
            if close_ < 0:
                break
            inner = text[open_ + 1 : close_]
            self.setFormat(open_, 1, self._fmt_bracket)
            tag_match = re.match(r"\s*(/?)(\S+)", inner)
            if tag_match:
                start = open_ + 1 + len(tag_match.group(1)) if tag_match.group(1) else open_ + 1
                self.setFormat(start, len(tag_match.group(2)), self._fmt_tag)
            rest_start = tag_match.end(2) if tag_match else 0
            rest = inner[rest_start:]
            for attr_m in re.finditer(r"\s+(\w+)\s*=\s*([\"'])(.*?)\2", rest):
                attr_start = open_ + 1 + rest_start + attr_m.start(1)
                self.setFormat(attr_start, len(attr_m.group(1)), self._fmt_attr)
                value_start = open_ + 1 + rest_start + attr_m.start(3)
                self.setFormat(value_start, len(attr_m.group(3)), self._fmt_value)
            self.setFormat(close_, 1, self._fmt_bracket)
            pos = close_ + 1


# --- YAML ---
class YamlHighlighter(QSyntaxHighlighter):
    def __init__(self, parent: QTextDocument) -> None:
        super().__init__(parent)
        self._fmt_key = _make_highlight_format(HTML_ATTR_NAME)
        self._fmt_string = _make_highlight_format(SYNTAX_STRING)
        self._fmt_number = _make_highlight_format(SYNTAX_NUMBER)
        self._fmt_comment = _make_highlight_format(SYNTAX_COMMENT)
        self._fmt_list = _make_highlight_format(SYNTAX_KEYWORD)  # - item

    def highlightBlock(self, text: str) -> None:
        for m in re.finditer(r"#.*$", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_comment)
        for m in re.finditer(r"^\s*-\s+", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_list)
        for m in re.finditer(r'([a-zA-Z_][a-zA-Z0-9_]*)\s*:', text):
            self.setFormat(m.start(1), m.end(1) - m.start(1), self._fmt_key)
        for m in re.finditer(r'["\'].*?["\']', text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_string)
        for m in re.finditer(r"\b[0-9]+\.?[0-9]*\b", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_number)


# --- SQL ---
SQL_KEYWORDS = frozenset(
    (
        "select", "from", "where", "and", "or", "not", "in", "like", "between", "is", "null",
        "insert", "into", "values", "update", "set", "delete", "create", "table", "drop",
        "alter", "index", "view", "join", "inner", "left", "right", "outer", "on", "as",
        "order", "by", "group", "having", "limit", "offset", "asc", "desc", "distinct",
        "primary", "key", "foreign", "references", "default", "unique", "constraint",
        "union", "all", "case", "when", "then", "else", "end", "exists", "between",
        "true", "false",
    )
)


class SqlHighlighter(QSyntaxHighlighter):
    def __init__(self, parent: QTextDocument) -> None:
        super().__init__(parent)
        self._fmt_keyword = _make_highlight_format(SYNTAX_KEYWORD)
        self._fmt_string = _make_highlight_format(SYNTAX_STRING)
        self._fmt_comment = _make_highlight_format(SYNTAX_COMMENT)
        self._fmt_number = _make_highlight_format(SYNTAX_NUMBER)

    def highlightBlock(self, text: str) -> None:
        for m in re.finditer(r"--.*$", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_comment)
        for m in re.finditer(r"/\*.*?\*/", text, re.DOTALL):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_comment)
        for m in re.finditer(r"'[^']*'", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_string)
        for m in re.finditer(r"\b[0-9]+\.?[0-9]*\b", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_number)
        for m in re.finditer(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\b", text):
            if m.group(1).lower() in SQL_KEYWORDS:
                self.setFormat(m.start(), m.end() - m.start(), self._fmt_keyword)


# --- Shell / Bash ---
SHELL_KEYWORDS = frozenset(
    (
        "if", "then", "else", "elif", "fi", "for", "while", "do", "done", "case", "esac",
        "function", "return", "export", "local", "readonly", "declare", "typeset",
        "true", "false", "exit", "break", "continue", "in", "and", "or", "not",
    )
)


class ShellHighlighter(QSyntaxHighlighter):
    def __init__(self, parent: QTextDocument) -> None:
        super().__init__(parent)
        self._fmt_keyword = _make_highlight_format(SYNTAX_KEYWORD)
        self._fmt_string = _make_highlight_format(SYNTAX_STRING)
        self._fmt_comment = _make_highlight_format(SYNTAX_COMMENT)
        self._fmt_variable = _make_highlight_format(HTML_ATTR_VALUE)

    def highlightBlock(self, text: str) -> None:
        for m in re.finditer(r"#.*$", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_comment)
        for m in re.finditer(r'"(?:[^"\\]|\\.)*"', text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_string)
        for m in re.finditer(r"'(?:[^'\\]|\\.)*'", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_string)
        for m in re.finditer(r"\$[a-zA-Z_][a-zA-Z0-9_]*", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_variable)
        for m in re.finditer(r"\$\{[^}]+\}", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_variable)
        for m in re.finditer(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\b", text):
            if m.group(1) in SHELL_KEYWORDS:
                self.setFormat(m.start(), m.end() - m.start(), self._fmt_keyword)


# --- C / C++ ---
CPP_KEYWORDS = frozenset(
    (
        "auto", "break", "case", "const", "continue", "default", "do", "else", "enum",
        "extern", "for", "goto", "if", "inline", "register", "return", "sizeof", "static",
        "struct", "switch", "typedef", "union", "volatile", "while", "class", "namespace",
        "template", "typename", "public", "private", "protected", "virtual", "throw",
        "try", "catch", "new", "delete", "true", "false", "nullptr", "and", "or", "not",
    )
)


class CppHighlighter(QSyntaxHighlighter):
    def __init__(self, parent: QTextDocument) -> None:
        super().__init__(parent)
        self._fmt_keyword = _make_highlight_format(SYNTAX_KEYWORD)
        self._fmt_string = _make_highlight_format(SYNTAX_STRING)
        self._fmt_comment = _make_highlight_format(SYNTAX_COMMENT)
        self._fmt_number = _make_highlight_format(SYNTAX_NUMBER)
        self._fmt_preprocessor = _make_highlight_format(SYNTAX_DECORATOR)

    def highlightBlock(self, text: str) -> None:
        for m in re.finditer(r"//.*$", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_comment)
        for m in re.finditer(r"/\*.*?\*/", text, re.DOTALL):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_comment)
        for m in re.finditer(r'"(?:[^"\\]|\\.)*"', text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_string)
        for m in re.finditer(r"'(?:[^'\\]|\\.)'", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_string)
        for m in re.finditer(r"#\s*[a-zA-Z]+", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_preprocessor)
        for m in re.finditer(r"\b[0-9]+\.?[0-9]*([uUlLfF]+)?\b", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_number)
        for m in re.finditer(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\b", text):
            if m.group(1) in CPP_KEYWORDS:
                self.setFormat(m.start(), m.end() - m.start(), self._fmt_keyword)


# --- INI / Config ---
class IniHighlighter(QSyntaxHighlighter):
    def __init__(self, parent: QTextDocument) -> None:
        super().__init__(parent)
        self._fmt_section = _make_highlight_format(SYNTAX_KEYWORD)
        self._fmt_key = _make_highlight_format(HTML_ATTR_NAME)
        self._fmt_value = _make_highlight_format(SYNTAX_STRING)
        self._fmt_comment = _make_highlight_format(SYNTAX_COMMENT)

    def highlightBlock(self, text: str) -> None:
        for m in re.finditer(r"^\s*[;#].*$", text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_comment)
        for m in re.finditer(r"^\s*\[([^\]]+)\]\s*$", text):
            self.setFormat(m.start(1), m.end(1) - m.start(1), self._fmt_section)
        for m in re.finditer(r"^\s*([a-zA-Z_][a-zA-Z0-9_.]*)\s*=", text):
            self.setFormat(m.start(1), m.end(1) - m.start(1), self._fmt_key)
        for m in re.finditer(r"=\s*(.*)$", text):
            val = m.group(1).strip()
            if val:
                self.setFormat(m.start(1) + m.group(1).index(val), len(val), self._fmt_value)


def _highlighter_for_file(file_path: Optional[Path]) -> Optional[type]:
    """Return the highlighter class to use for this file, or None for plain text."""
    if file_path is None:
        return None
    suf = file_path.suffix.lower()
    if suf in (".html", ".htm", ".xhtml"):
        return HtmlHighlighter
    if suf == ".py":
        return PythonHighlighter
    if suf == ".css":
        return CssHighlighter
    if suf in (".js", ".mjs", ".cjs"):
        return JavascriptHighlighter
    if suf == ".php":
        return PhpHighlighter
    if suf == ".json":
        return JsonHighlighter
    if suf in (".md", ".markdown"):
        return MarkdownHighlighter
    if suf in (".ts", ".tsx"):
        return TypeScriptHighlighter
    if suf == ".xml":
        return XmlHighlighter
    if suf in (".yml", ".yaml"):
        return YamlHighlighter
    if suf == ".sql":
        return SqlHighlighter
    if suf in (".sh", ".bash"):
        return ShellHighlighter
    if suf in (".c", ".h", ".cpp", ".hpp", ".cc", ".cxx"):
        return CppHighlighter
    if suf in (".ini", ".cfg", ".conf"):
        return IniHighlighter
    return None


BRACKET_PAIRS = {"(": ")", ")": "(", "[": "]", "]": "[", "{": "}", "}": "{", "<": ">", ">": "<"}
BRACKET_OPEN = frozenset("([{<")


class CodeEditor(QPlainTextEdit):
    def __init__(self) -> None:
        super().__init__()
        self._line_numbers_visible = True
        self._line_number_area = LineNumberArea(self)
        self._line_number_area_update_pending = False
        self._find_selection: Optional[QTextEdit.ExtraSelection] = None
        self._current_line_selection: Optional[QTextEdit.ExtraSelection] = None
        self._bracket_selection: Optional[QTextEdit.ExtraSelection] = None
        self._gutter_bg = QColor("#202020")
        self._gutter_fg = QColor("#9AA0A6")
        self._current_line_indicator_color = QColor("#0078D7")
        self._current_line_bg_color = QColor("#242424")
        self._tab_size = 4
        self._insert_spaces = True

        self.blockCountChanged.connect(self._update_line_number_area_width)
        self.updateRequest.connect(self._update_line_number_area)
        self.document().contentsChanged.connect(self._schedule_line_number_area_update)
        self.cursorPositionChanged.connect(self._highlight_current_line)
        self.cursorPositionChanged.connect(self._highlight_matching_bracket)

        self._update_line_number_area_width(0)
        self._highlight_current_line()
        self._highlight_matching_bracket()

    def set_line_numbers_visible(self, visible: bool) -> None:
        self._line_numbers_visible = bool(visible)
        self._update_line_number_area_width(0)
        self._line_number_area.setVisible(self._line_numbers_visible)
        self._line_number_area.update()

    def line_numbers_visible(self) -> bool:
        return self._line_numbers_visible

    def set_gutter_colors(self, *, bg: QColor, fg: QColor) -> None:
        self._gutter_bg = bg if bg.isValid() else QColor("#202020")
        self._gutter_fg = fg if fg.isValid() else QColor("#9AA0A6")
        self._line_number_area.update()

    def set_current_line_colors(self, *, indicator: QColor, line_bg: QColor) -> None:
        self._current_line_indicator_color = indicator if indicator.isValid() else QColor("#0078D7")
        self._current_line_bg_color = line_bg if line_bg.isValid() else QColor("#242424")
        self._highlight_current_line()
        self._line_number_area.update()

    def set_document_bg(self, color: QColor) -> None:
        if not color.isValid():
            color = QColor("#1E1E1E")
        pal = self.viewport().palette()
        pal.setColor(QPalette.ColorRole.Base, color)
        self.viewport().setPalette(pal)
        self.viewport().setAutoFillBackground(True)

    def refresh_line_number_margin(self) -> None:
        """Recompute line number area width (e.g. after font/zoom change)."""
        self._update_line_number_area_width(0)

    def line_number_area_width(self) -> int:
        if not self._line_numbers_visible:
            return 0
        digits = 1
        max_lines = max(1, self.blockCount())
        while max_lines >= 10:
            max_lines //= 10
            digits += 1
        # padding + digit width
        space = 12 + self.fontMetrics().horizontalAdvance("9") * digits
        return space

    def _update_line_number_area_width(self, _new_block_count: int) -> None:
        margin = self.line_number_area_width()
        self.setViewportMargins(margin, 0, 0, 0)
        QTimer.singleShot(0, self._deferred_line_number_area_update)

    def _deferred_line_number_area_update(self) -> None:
        if not self._line_numbers_visible:
            return
        cr = self.contentsRect()
        margin = self.line_number_area_width()
        self._line_number_area.setGeometry(QRect(cr.left(), cr.top(), margin, cr.height()))
        self._line_number_area.update()

    def _schedule_line_number_area_update(self) -> None:
        if not self._line_numbers_visible:
            return
        if self._line_number_area_update_pending:
            return
        self._line_number_area_update_pending = True
        def do_update() -> None:
            self._line_number_area_update_pending = False
            if self._line_numbers_visible:
                self._line_number_area.update()
        QTimer.singleShot(0, do_update)

    def _update_line_number_area(self, rect: QRect, dy: int) -> None:
        if not self._line_numbers_visible:
            return
        if dy:
            self._line_number_area.scroll(0, dy)
        self._line_number_area.update()
        if rect.contains(self.viewport().rect()):
            self._update_line_number_area_width(0)

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if not self._line_numbers_visible:
            return
        cr = self.contentsRect()
        self._line_number_area.setGeometry(QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height()))

    def line_number_area_paint_event(self, event) -> None:
        if not self._line_numbers_visible:
            return
        painter = QPainter(self._line_number_area)
        painter.fillRect(event.rect(), self._gutter_bg)
        # Use same font (and size) as editor text so line numbers scale with zoom and Format → Font.
        painter.setFont(self.font())

        current_block = self.textCursor().block()
        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = int(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + int(self.blockBoundingRect(block).height())

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                # Current line indicator at the start (before line number)
                if block == current_block:
                    painter.fillRect(0, top, 3, bottom - top, self._current_line_indicator_color)
                number = str(block_number + 1)
                painter.setPen(self._gutter_fg)
                painter.drawText(
                    0,
                    top,
                    self._line_number_area.width() - 6,
                    self.fontMetrics().height(),
                    Qt.AlignmentFlag.AlignRight,
                    number,
                )
            block = block.next()
            block_number += 1
            top = bottom
            bottom = top + int(self.blockBoundingRect(block).height())

    def _highlight_current_line(self) -> None:
        sel = QTextEdit.ExtraSelection()
        sel.cursor = self.textCursor()
        sel.cursor.clearSelection()
        sel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        sel.format.setBackground(self._current_line_bg_color)
        self._current_line_selection = sel
        self._apply_extra_selections()

    def _highlight_matching_bracket(self) -> None:
        self._bracket_selection = None
        cur = self.textCursor()
        if cur.hasSelection():
            self._apply_extra_selections()
            return
        pos = cur.position()
        doc = self.document()
        if pos < 0 or pos >= doc.characterCount():
            self._apply_extra_selections()
            return
        char = doc.toPlainText()[pos: pos + 1] if pos < doc.characterCount() else ""
        if char not in BRACKET_PAIRS:
            pos -= 1
            if pos < 0:
                self._apply_extra_selections()
                return
            char = doc.toPlainText()[pos: pos + 1]
        if char not in BRACKET_PAIRS:
            self._apply_extra_selections()
            return
        other = BRACKET_PAIRS[char]
        step = 1 if char in BRACKET_OPEN else -1
        depth = 1
        i = pos + step
        text = doc.toPlainText()
        n = len(text)
        while 0 <= i < n:
            c = text[i]
            if c == char:
                depth += 1
            elif c == other:
                depth -= 1
                if depth == 0:
                    sel = QTextEdit.ExtraSelection()
                    match_cur = QTextCursor(doc)
                    match_cur.setPosition(i)
                    match_cur.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor)
                    sel.cursor = match_cur
                    sel.format.setBackground(QColor("#4A4A2A"))
                    sel.format.setForeground(QColor("#DCDCAA"))
                    self._bracket_selection = sel
                    break
            i += step
        self._apply_extra_selections()

    def set_tab_settings(self, tab_size: int, insert_spaces: bool) -> None:
        self._tab_size = max(1, min(16, tab_size))
        self._insert_spaces = bool(insert_spaces)
        fm = self.fontMetrics()
        space_w = fm.horizontalAdvance(" ")
        self.setTabStopDistance(space_w * self._tab_size)

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            cur = self.textCursor()
            if not cur.hasSelection() and self._insert_spaces and key == Qt.Key.Key_Tab:
                self.insertPlainText(" " * self._tab_size)
                return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            cur = self.textCursor()
            cur.insertBlock()
            return
        super().keyPressEvent(event)

    def _apply_extra_selections(self) -> None:
        sels: list[QTextEdit.ExtraSelection] = []
        if self._current_line_selection is not None:
            sels.append(self._current_line_selection)
        if self._find_selection is not None:
            sels.append(self._find_selection)
        if self._bracket_selection is not None:
            sels.append(self._bracket_selection)
        self.setExtraSelections(sels)

    def set_find_highlight(self, cursor: Optional[QTextCursor]) -> None:
        if cursor is None or cursor.isNull() or not cursor.hasSelection():
            self._find_selection = None
            self._apply_extra_selections()
            return
        fmt = QTextCharFormat()
        fmt.setBackground(QColor("#0078D7"))
        fmt.setForeground(QColor("#FFFFFF"))
        sel = QTextEdit.ExtraSelection()
        sel.cursor = cursor
        sel.format = fmt
        self._find_selection = sel
        self._apply_extra_selections()

    def clear_find_highlight(self) -> None:
        self._find_selection = None
        self._apply_extra_selections()


MINIMAP_WIDTH = 80
MINIMAP_MAX_STRIPS = 500
MINIMAP_UPDATE_MS = 40
MINIMAP_MAX_FONT_PX = 10


class MinimapWidget(QWidget):
    """Miniature view of the entire document on the right; click to jump. Optimized for large files."""

    def __init__(self, editor: CodeEditor, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._editor = editor
        self.setFixedWidth(MINIMAP_WIDTH)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Click to jump to position in file")
        self._cache: Optional[QImage] = None
        self._cache_revision = -1
        self._cache_size = QSize(0, 0)
        self._bg_color = QColor("#1A1A1A")
        self._highlight_color = QColor(0, 120, 215, 80)
        self._paint_timer = QTimer(self)
        self._paint_timer.setSingleShot(True)
        self._paint_timer.timeout.connect(self.update)
        doc = editor.document()
        doc.contentsChanged.connect(self._schedule_update)
        editor.verticalScrollBar().valueChanged.connect(self._schedule_update)
        editor.blockCountChanged.connect(self._schedule_update)

    def _schedule_update(self) -> None:
        if not self._paint_timer.isActive():
            self._paint_timer.start(MINIMAP_UPDATE_MS)

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._cache = None

    def set_colors(self, *, bg: QColor, highlight: QColor) -> None:
        self._bg_color = bg if bg.isValid() else QColor("#1A1A1A")
        self._highlight_color = highlight if highlight.isValid() else QColor(0, 120, 215, 80)
        self._cache = None
        self.update()

    def _build_cache(self, doc: QTextDocument, block_count: int, w: int, h: int) -> QImage:
        img = QImage(w, h, QImage.Format.Format_RGB32)
        img.fill(self._bg_color.rgb())
        painter = QPainter(img)
        painter.setPen(QColor("#808080"))
        step = max(1, block_count // MINIMAP_MAX_STRIPS) if block_count > MINIMAP_MAX_STRIPS else 1
        num_strips = (block_count + step - 1) // step
        strip_h = max(1, h // num_strips) if num_strips else 1
        small_font = QFont(self._editor.font())
        font_px = min(MINIMAP_MAX_FONT_PX, max(1, strip_h - 1))
        small_font.setPixelSize(font_px)
        painter.setFont(small_font)
        for line in range(0, block_count, step):
            block = doc.findBlockByLineNumber(line)
            if not block.isValid():
                break
            y_px = int(line * h / block_count)
            h_px = max(1, int((line + step) * h / block_count) - y_px)
            text = block.text()[:80]
            painter.drawText(
                QRect(2, y_px, w - 4, h_px),
                Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextSingleLine,
                text,
            )
        painter.end()
        return img

    def paintEvent(self, event) -> None:  # type: ignore[override]
        doc = self._editor.document()
        block_count = max(1, doc.blockCount())
        rev = doc.revision()
        sz = self.size()
        if self._cache is None or self._cache.size() != sz or self._cache_revision != rev:
            self._cache = self._build_cache(doc, block_count, sz.width(), sz.height())
            self._cache_revision = rev
            self._cache_size = sz
        painter = QPainter(self)
        painter.drawImage(0, 0, self._cache)
        block = self._editor.firstVisibleBlock()
        if block.isValid() and block_count > 0:
            visible_lines = max(1, self._editor.viewport().height() // self._editor.fontMetrics().height())
            viewport_y = int((block.blockNumber() / block_count) * self.height())
            viewport_h = max(2, int((visible_lines / block_count) * self.height()))
            painter.fillRect(0, viewport_y, self.width(), viewport_h, self._highlight_color)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        doc = self._editor.document()
        block_count = max(1, doc.blockCount())
        line_0 = int((event.position().y() / self.height()) * block_count)
        line_0 = max(0, min(line_0, block_count - 1))
        block = doc.findBlockByLineNumber(line_0)
        if block.isValid():
            cur = QTextCursor(block)
            self._editor.setTextCursor(cur)
            self._editor.centerCursor()


@dataclass
class DocumentTab:
    editor: CodeEditor
    file_path: Optional[Path]
    encoding: str
    line_ending: str
    display_name: str
    disk_mtime_ns: Optional[int] = None
    disk_size: Optional[int] = None
    syntax_highlighter: Optional[QSyntaxHighlighter] = None  # e.g. HtmlHighlighter for .html


class LineNumberColorsDialog(QDialog):
    DEFAULT_BG = "#202020"
    DEFAULT_FG = "#9AA0A6"

    def __init__(self, parent: QWidget, *, bg: QColor, fg: QColor) -> None:
        super().__init__(parent)
        self.setWindowTitle("Line number colors")
        self.result: Optional[tuple[QColor, QColor]] = None

        self._bg = bg if bg.isValid() else QColor(self.DEFAULT_BG)
        self._fg = fg if fg.isValid() else QColor(self.DEFAULT_FG)

        self.lbl_bg = QLabel()
        self.lbl_fg = QLabel()
        self._style_swatch(self.lbl_bg)
        self._style_swatch(self.lbl_fg)

        btn_pick_bg = QPushButton("Choose…")
        btn_pick_fg = QPushButton("Choose…")
        btn_defaults = QPushButton("Defaults")

        btn_pick_bg.clicked.connect(self._pick_bg)
        btn_pick_fg.clicked.connect(self._pick_fg)
        btn_defaults.clicked.connect(self._defaults)

        form = QFormLayout()
        form.addRow("Background:", self._row_widget(self.lbl_bg, btn_pick_bg))
        form.addRow("Text:", self._row_widget(self.lbl_fg, btn_pick_fg))

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)

        root = QVBoxLayout()
        root.addLayout(form)
        root.addWidget(btn_defaults, alignment=Qt.AlignmentFlag.AlignLeft)
        root.addWidget(buttons)
        self.setLayout(root)

        self._refresh()

    def _row_widget(self, swatch: QLabel, btn: QPushButton) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(swatch, 1)
        lay.addWidget(btn, 0)
        return w

    def _style_swatch(self, lbl: QLabel) -> None:
        lbl.setMinimumWidth(120)
        lbl.setMinimumHeight(22)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

    def _refresh(self) -> None:
        self.lbl_bg.setText(self._bg.name())
        self.lbl_fg.setText(self._fg.name())
        self.lbl_bg.setStyleSheet(
            f"QLabel {{ background: {self._bg.name()}; color: #FFFFFF; border: 1px solid #3A3A3A; border-radius: 3px; }}"
        )
        self.lbl_fg.setStyleSheet(
            f"QLabel {{ background: #1E1E1E; color: {self._fg.name()}; border: 1px solid #3A3A3A; border-radius: 3px; }}"
        )

    def _pick_bg(self) -> None:
        c = QColorDialog.getColor(self._bg, self, "Line number background")
        if c.isValid():
            self._bg = c
            self._refresh()

    def _pick_fg(self) -> None:
        c = QColorDialog.getColor(self._fg, self, "Line number text")
        if c.isValid():
            self._fg = c
            self._refresh()

    def _defaults(self) -> None:
        self._bg = QColor(self.DEFAULT_BG)
        self._fg = QColor(self.DEFAULT_FG)
        self._refresh()

    def _ok(self) -> None:
        self.result = (self._bg, self._fg)
        self.accept()


class EditorColorsDialog(QDialog):
    """Dialog to change current line indicator, current line background, document background, minimap colors."""

    DEFAULTS = {
        "current_line_indicator": "#0078D7",
        "current_line_bg": "#242424",
        "document_bg": "#1E1E1E",
        "minimap_bg": "#1A1A1A",
        "minimap_highlight_bg": "#0078D7",
        "minimap_highlight_alpha": 80,
    }

    def __init__(
        self,
        parent: QWidget,
        *,
        current_line_indicator: QColor,
        current_line_bg: QColor,
        document_bg: QColor,
        minimap_bg: QColor,
        minimap_highlight_bg: QColor,
        minimap_highlight_alpha: int,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Editor & minimap colors")
        self.result: Optional[dict] = None

        self._current_line_indicator = current_line_indicator if current_line_indicator.isValid() else QColor(self.DEFAULTS["current_line_indicator"])
        self._current_line_bg = current_line_bg if current_line_bg.isValid() else QColor(self.DEFAULTS["current_line_bg"])
        self._document_bg = document_bg if document_bg.isValid() else QColor(self.DEFAULTS["document_bg"])
        self._minimap_bg = minimap_bg if minimap_bg.isValid() else QColor(self.DEFAULTS["minimap_bg"])
        self._minimap_highlight_bg = minimap_highlight_bg if minimap_highlight_bg.isValid() else QColor(self.DEFAULTS["minimap_highlight_bg"])
        self._minimap_highlight_alpha = max(0, min(255, minimap_highlight_alpha))

        self._swatches: dict[str, QLabel] = {}
        form = QFormLayout()
        rows = [
            ("Current line indicator (bar):", "_current_line_indicator", lambda: self._pick("current_line_indicator")),
            ("Current line background:", "_current_line_bg", lambda: self._pick("current_line_bg")),
            ("Document background:", "_document_bg", lambda: self._pick("document_bg")),
            ("Minimap background:", "_minimap_bg", lambda: self._pick("minimap_bg")),
            ("Minimap highlight:", "_minimap_highlight_bg", lambda: self._pick("minimap_highlight")),
        ]
        for label_text, attr, picker in rows:
            lbl = QLabel()
            lbl.setMinimumWidth(120)
            lbl.setMinimumHeight(22)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            btn = QPushButton("Choose…")
            btn.clicked.connect(picker)
            w = QWidget()
            lay = QHBoxLayout(w)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.addWidget(lbl, 1)
            lay.addWidget(btn, 0)
            self._swatches[attr] = lbl
            form.addRow(label_text, w)

        alpha_label = QLabel("Minimap highlight opacity (0–255):")
        self._alpha_spin = QSpinBox()
        self._alpha_spin.setRange(0, 255)
        self._alpha_spin.setValue(self._minimap_highlight_alpha)
        form.addRow(alpha_label, self._alpha_spin)

        btn_defaults = QPushButton("Defaults")
        btn_defaults.clicked.connect(self._defaults)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)

        root = QVBoxLayout()
        root.addLayout(form)
        root.addWidget(btn_defaults, alignment=Qt.AlignmentFlag.AlignLeft)
        root.addWidget(buttons)
        self.setLayout(root)
        self._refresh()

    def _pick(self, key: str) -> None:
        titles = {
            "current_line_indicator": "Current line indicator",
            "current_line_bg": "Current line background",
            "document_bg": "Document background",
            "minimap_bg": "Minimap background",
            "minimap_highlight": "Minimap highlight",
        }
        attr = {"current_line_indicator": "_current_line_indicator", "current_line_bg": "_current_line_bg",
                "document_bg": "_document_bg", "minimap_bg": "_minimap_bg", "minimap_highlight": "_minimap_highlight_bg"}[key]
        c = QColorDialog.getColor(getattr(self, attr), self, titles[key])
        if c.isValid():
            setattr(self, attr, c)
            self._refresh()

    def _refresh(self) -> None:
        for attr, lbl in self._swatches.items():
            color = getattr(self, attr)
            if isinstance(color, QColor):
                lbl.setText(color.name())
                lbl.setStyleSheet(
                    f"QLabel {{ background: {color.name()}; color: #FFFFFF; border: 1px solid #3A3A3A; border-radius: 3px; }}"
                )
            else:
                lbl.setText("")
        self._alpha_spin.setValue(self._minimap_highlight_alpha)

    def _defaults(self) -> None:
        self._current_line_indicator = QColor(self.DEFAULTS["current_line_indicator"])
        self._current_line_bg = QColor(self.DEFAULTS["current_line_bg"])
        self._document_bg = QColor(self.DEFAULTS["document_bg"])
        self._minimap_bg = QColor(self.DEFAULTS["minimap_bg"])
        self._minimap_highlight_bg = QColor(self.DEFAULTS["minimap_highlight_bg"])
        self._minimap_highlight_alpha = self.DEFAULTS["minimap_highlight_alpha"]
        self._refresh()

    def _ok(self) -> None:
        self._minimap_highlight_alpha = self._alpha_spin.value()
        self.result = {
            "current_line_indicator": self._current_line_indicator.name(),
            "current_line_bg": self._current_line_bg.name(),
            "document_bg": self._document_bg.name(),
            "minimap_bg": self._minimap_bg.name(),
            "minimap_highlight_bg": self._minimap_highlight_bg.name(),
            "minimap_highlight_alpha": self._minimap_highlight_alpha,
        }
        self.accept()


class FindReplaceDialog(QDialog):
    def __init__(self, parent: "MainWindow") -> None:
        super().__init__(parent)
        self.win = parent
        self.setWindowTitle("Find / Replace")
        self.setModal(False)

        self.edit_find = QLineEdit()
        self.edit_replace = QLineEdit()
        self.chk_case = QCheckBox("Match case")
        self.chk_whole_word = QCheckBox("Whole word")
        self.chk_regex = QCheckBox("Regular expression")
        self.chk_regex.setToolTip(
            "Find/Replace use regex patterns. Common: . (any char), * + ? (repeat), [ ] (class), ( ) (group), | (or), \\d \\w \\s.\n"
            "In Replace, use \\1, \\2, ... for capture groups from ( )."
        )

        btn_find_next = QPushButton("Find next")
        btn_find_prev = QPushButton("Find previous")
        btn_replace = QPushButton("Replace")
        btn_replace_all = QPushButton("Replace all")

        btn_find_next.clicked.connect(self.find_next)
        btn_find_prev.clicked.connect(self.find_previous)
        btn_replace.clicked.connect(self.replace_one)
        btn_replace_all.clicked.connect(self.replace_all)

        form = QFormLayout()
        form.addRow("Find:", self.edit_find)
        form.addRow("Replace:", self.edit_replace)
        form.addRow("", self.chk_case)
        form.addRow("", self.chk_whole_word)
        form.addRow("", self.chk_regex)

        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(btn_find_next)
        row.addWidget(btn_find_prev)
        row.addWidget(btn_replace)
        row.addWidget(btn_replace_all)

        root = QVBoxLayout()
        root.addLayout(form)
        root.addLayout(row)
        self.setLayout(root)

    def showEvent(self, event: QEvent) -> None:
        super().showEvent(event)
        self.edit_find.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        self.edit_find.selectAll()

    def _flags(self, backward: bool = False) -> QTextDocument.FindFlags:
        flags = QTextDocument.FindFlags()
        if self.chk_case.isChecked():
            flags |= QTextDocument.FindFlag.FindCaseSensitively
        if self.chk_whole_word.isChecked():
            flags |= QTextDocument.FindFlag.FindWholeWords
        if backward:
            flags |= QTextDocument.FindFlag.FindBackward
        return flags

    def find_next(self) -> None:
        needle = self.edit_find.text()
        if not needle:
            return
        self.win.find_text = needle
        self.win.replace_text = self.edit_replace.text()
        found = self.win.find_next(needle, self._flags(backward=False), self.chk_regex.isChecked())
        if not found:
            QMessageBox.information(self, "Find", "Text not found.")

    def find_previous(self) -> None:
        needle = self.edit_find.text()
        if not needle:
            return
        self.win.find_text = needle
        self.win.replace_text = self.edit_replace.text()
        found = self.win.find_next(needle, self._flags(backward=True), self.chk_regex.isChecked())
        if not found:
            QMessageBox.information(self, "Find", "Text not found.")

    def replace_one(self) -> None:
        needle = self.edit_find.text()
        if not needle:
            return
        repl = self.edit_replace.text()
        self.win.find_text = needle
        self.win.replace_text = repl
        ed = self.win.current_editor()
        if ed is None:
            return
        cur = ed.textCursor()
        if self.chk_regex.isChecked():
            rx = QRegularExpression(needle)
            if not rx.isValid():
                self.find_next()
                return
            flags = self._flags(backward=False)
            if cur.hasSelection():
                cur.setPosition(cur.selectionEnd())
            found = ed.document().find(rx, cur, flags)
            if found.isNull():
                start = QTextCursor(ed.document())
                start.movePosition(QTextCursor.MoveOperation.Start)
                found = ed.document().find(rx, start, flags)
            if not found.isNull():
                matched = found.selectedText().replace("\u2029", "\n")
                try:
                    new_text = re.sub(needle, repl, matched, count=1)
                except Exception:
                    new_text = repl
                found.insertText(new_text)
                ed.setTextCursor(found)
                ed.document().setModified(True)
            self.find_next()
            return
        selected = cur.selectedText().replace("\u2029", "\n")
        same = selected == needle
        if not self.chk_case.isChecked():
            same = selected.lower() == needle.lower()
        if same and cur.hasSelection():
            cur.insertText(repl)
            ed.setTextCursor(cur)
            ed.document().setModified(True)
            self.find_next()
        else:
            self.find_next()

    def replace_all(self) -> None:
        needle = self.edit_find.text()
        if not needle:
            return
        repl = self.edit_replace.text()
        self.win.find_text = needle
        self.win.replace_text = repl
        ed = self.win.current_editor()
        if ed is None:
            return
        full = ed.toPlainText()
        if self.chk_regex.isChecked():
            try:
                new_text = re.sub(needle, repl, full)
                if new_text != full:
                    ed.setPlainText(new_text)
                    ed.document().setModified(True)
            except Exception:
                pass
        elif self.chk_case.isChecked():
            count = full.count(needle)
            if count:
                ed.setPlainText(full.replace(needle, repl))
                ed.document().setModified(True)
        else:
            needle_l = needle.lower()
            full_l = full.lower()
            out = []
            i = 0
            count = 0
            while True:
                j = full_l.find(needle_l, i)
                if j < 0:
                    out.append(full[i:])
                    break
                out.append(full[i:j])
                out.append(repl)
                count += 1
                i = j + len(needle)
            if count:
                ed.setPlainText("".join(out))
                ed.document().setModified(True)
        QMessageBox.information(self, "Replace all", "Done.")


class FileAssociationsDialog(QDialog):
    """Dialog to enable/disable file type associations per extension. Changes apply when each checkbox is toggled."""
    def __init__(self, parent: "MainWindow") -> None:
        super().__init__(parent)
        self.setWindowTitle("Register for file types")
        self.setModal(False)
        self._checkboxes: dict[str, QCheckBox] = {}
        self._updating = False  # block apply when we set state from code
        exts = sorted(ASSOCIATION_EXTENSIONS, key=lambda x: (x.lower(), x))
        grid = QGridLayout()
        cols = 6
        for i, ext in enumerate(exts):
            chk = QCheckBox(ext if ext.startswith(".") else f".{ext}", self)
            chk.stateChanged.connect(self._on_check_changed)
            self._checkboxes[ext if ext.startswith(".") else f".{ext}"] = chk
            row, col = i // cols, i % cols
            grid.addWidget(chk, row, col)
        inner = QWidget()
        inner.setLayout(grid)
        scroll = QScrollArea()
        scroll.setWidget(inner)
        scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(200)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        btn_unregister = QPushButton("Unregister all")
        btn_unregister.clicked.connect(self._on_unregister_all)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.accept)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_row.addWidget(btn_unregister)
        btn_row.addWidget(btn_close)
        root = QVBoxLayout(self)
        root.addWidget(QLabel("Check a file type to open it with Midnight Editor; uncheck to remove the association. Changes apply immediately."))
        root.addWidget(scroll)
        root.addLayout(btn_row)
        self._refresh_states()

    def _refresh_states(self) -> None:
        """Load current association state from registry into checkboxes."""
        self._updating = True
        try:
            associated = _get_associated_extensions_win()
            for ext_key, chk in self._checkboxes.items():
                chk.setChecked(ext_key in associated)
        finally:
            self._updating = False

    def _on_check_changed(self, _state: int) -> None:
        if self._updating:
            return
        for ext_key, chk in self._checkboxes.items():
            if chk == self.sender():
                _set_extension_association_win(ext_key, chk.isChecked())
                break

    def _on_unregister_all(self) -> None:
        ok, msg = _unregister_all_file_associations_win()
        QMessageBox.information(self, "File associations", msg)
        self._refresh_states()


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings = load_settings()

        self.find_text: str = ""
        self.replace_text: str = ""

        self._untitled_counter = 1
        self._docs_by_editor: dict[CodeEditor, DocumentTab] = {}
        self._minimap_by_editor: dict[CodeEditor, MinimapWidget] = {}
        self._folder_root: Optional[Path] = None

        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab_index)
        self.tabs.currentChanged.connect(self._on_current_tab_changed)

        self._fs_model = QFileSystemModel()
        self._fs_model.setRootPath("")
        self._fs_model.setFilter(QDir.Filter.NoDot | QDir.Filter.NoDotDot | QDir.Filter.AllDirs | QDir.Filter.Files)
        self._folder_tree = QTreeView()
        self._folder_tree.setModel(self._fs_model)
        self._folder_tree.setRootIndex(self._fs_model.index(""))
        self._folder_tree.setHeaderHidden(True)
        self._folder_tree.hideColumn(1)
        self._folder_tree.hideColumn(2)
        self._folder_tree.hideColumn(3)
        self._folder_tree.setAnimated(True)
        self._folder_tree.setIndentation(12)
        self._folder_tree.setMinimumWidth(0)
        self._folder_tree.doubleClicked.connect(self._on_folder_tree_double_clicked)
        self._folder_tree.setStyleSheet(
            "QTreeView { background-color: #252525; color: #D4D4D4; border: none; }"
            "QTreeView::item:hover { background-color: #2D2D2D; }"
            "QTreeView::item:selected { background-color: #0078D7; color: #FFFFFF; }"
        )
        self._folder_title_label = QLabel("")
        self._folder_title_label.setStyleSheet(
            "QLabel { background-color: #252525; color: #D4D4D4; padding: 6px 8px; "
            "font-weight: bold; border-bottom: 1px solid #333; }"
        )
        self._folder_title_label.setMinimumHeight(28)
        self._folder_container = QWidget()
        self._folder_container.setMinimumWidth(0)
        self._folder_container.setVisible(False)
        folder_layout = QVBoxLayout(self._folder_container)
        folder_layout.setContentsMargins(0, 0, 0, 0)
        folder_layout.addWidget(self._folder_title_label)
        folder_layout.addWidget(self._folder_tree, 1)
        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter.addWidget(self._folder_container)
        self._splitter.addWidget(self.tabs)
        self._splitter.setStretchFactor(0, 0)
        self._splitter.setStretchFactor(1, 1)
        self._splitter.setSizes([0, 1])
        self.setCentralWidget(self._splitter)
        self._tab_close_active_bg = "#1E3A5F"   # dark blue for active tab close button
        self._tab_close_inactive_bg = "#252525"  # darker grey for inactive tab close button
        self._apply_tab_bar_close_button_stylesheet()

        self.status = QStatusBar()
        self.status_label = QLabel("")
        self.status.addPermanentWidget(self.status_label, 1)
        self.setStatusBar(self.status)

        self.find_dialog = FindReplaceDialog(self)

        self._build_actions()
        self._build_menus()
        self.act_word_wrap.setChecked(bool(self.settings.word_wrap))
        self.act_line_numbers.setChecked(bool(self.settings.show_line_numbers))
        self.act_insert_spaces.setChecked(bool(self.settings.insert_spaces))
        self.act_show_whitespace.setChecked(bool(self.settings.show_whitespace))
        self.act_show_minimap.setChecked(bool(self.settings.show_minimap))
        self._apply_icon()
        self._apply_opacity()

        self._rebuild_recent_menu()

        # Start with an empty tab
        self.file_new()
        self.act_close_folder.setEnabled(False)

        # Check periodically if the current file was modified by another application (Notepad++ style)
        self._external_change_timer = QTimer(self)
        self._external_change_timer.timeout.connect(self._check_external_file_change)
        self._external_change_timer.start(3000)  # every 3 seconds
        self._skip_next_external_change_check = False  # skip once after user chooses Reload/Keep current
        self._first_show_done = False  # re-apply editor colors once after first show (document bg can be overwritten by style)

        # F11: toggle fullscreen
        QShortcut(QKeySequence(Qt.Key_F11), self).activated.connect(self._toggle_fullscreen)

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not self._first_show_done:
            self._first_show_done = True
            self._apply_global_editor_settings_to_all()

    def _on_folder_tree_double_clicked(self, index) -> None:
        path = Path(self._fs_model.filePath(index))
        if not path.is_file():
            return
        suf = path.suffix.lower()
        if suf not in OPENABLE_EXTENSIONS:
            return
        self.file_open_path(path)

    # ---- Tab helpers ----

    def current_editor(self) -> Optional[CodeEditor]:
        w = self.tabs.currentWidget()
        if w is None:
            return None
        return getattr(w, "_editor", w) if isinstance(w, CodeEditor) else getattr(w, "_editor", None)

    def current_doc(self) -> Optional[DocumentTab]:
        ed = self.current_editor()
        if ed is None:
            return None
        return self._docs_by_editor.get(ed)

    def _new_untitled_name(self) -> str:
        name = f"Untitled {self._untitled_counter}"
        self._untitled_counter += 1
        return name

    def _tab_text_for(self, doc: DocumentTab) -> str:
        star = "*" if doc.editor.document().isModified() else ""
        return f"{doc.display_name}{star}"

    def _tab_tooltip_for(self, doc: DocumentTab) -> str:
        """Full file path for saved files; empty for unsaved (Untitled) so no path is shown."""
        if doc.file_path is None:
            return ""
        return str(doc.file_path.resolve())

    def _tab_index_of_editor(self, editor: CodeEditor) -> int:
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if getattr(w, "_editor", w) is editor:
                return i
        return -1

    def _update_tab_label(self, editor: CodeEditor) -> None:
        doc = self._docs_by_editor.get(editor)
        if not doc:
            return
        idx = self._tab_index_of_editor(editor)
        if idx >= 0:
            self.tabs.setTabText(idx, self._tab_text_for(doc))
            self.tabs.setTabToolTip(idx, self._tab_tooltip_for(doc))

    def _create_tab(
        self,
        *,
        file_path: Optional[Path],
        text: str,
        encoding: str,
        line_ending: str,
        display_name: Optional[str] = None,
        make_current: bool = True,
    ) -> DocumentTab:
        ed = CodeEditor()
        ed.setPlainText(text)
        ed.document().setModified(False)

        doc = DocumentTab(
            editor=ed,
            file_path=file_path,
            encoding=encoding if encoding in Encoding.ALL else Encoding.UTF8,
            line_ending=line_ending if line_ending in LineEnding.ALL else LineEnding.CRLF,
            display_name=display_name or (file_path.name if file_path else self._new_untitled_name()),
        )
        self._docs_by_editor[ed] = doc

        # HTML syntax highlighting when opening .html / .htm / .xhtml (Notepad++ style)
        highlighter_cls = _highlighter_for_file(file_path)
        if highlighter_cls is not None:
            doc.syntax_highlighter = highlighter_cls(ed.document())

        # Apply global editor settings to this tab
        self._apply_font_and_zoom_to(ed)
        self._apply_word_wrap_to(ed)
        self._apply_line_numbers_to(ed)
        self._apply_line_number_colors_to(ed)
        self._apply_editor_colors_to(ed)
        self._apply_selection_colors_to(ed)
        self._apply_tab_and_whitespace_to(ed)

        # Signals
        ed.cursorPositionChanged.connect(self._update_status)
        ed.textChanged.connect(self._update_status)
        ed.document().modificationChanged.connect(lambda _m, e=ed: self._on_editor_modified(e))

        container = QWidget()
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(ed, 1)
        minimap = MinimapWidget(ed, container)
        self._minimap_by_editor[ed] = minimap
        show_minimap = bool(self.settings.show_minimap)
        minimap.setVisible(show_minimap)
        minimap.setFixedWidth(MINIMAP_WIDTH if show_minimap else 0)
        layout.addWidget(minimap)
        self._apply_minimap_colors_to(ed)
        container._editor = ed  # type: ignore[attr-defined]

        idx = self.tabs.addTab(container, self._tab_text_for(doc))
        self.tabs.setTabToolTip(idx, self._tab_tooltip_for(doc))
        close_btn = self._make_tab_close_button(idx)
        self.tabs.tabBar().setTabButton(idx, QTabBar.RightSide, close_btn)
        if make_current:
            self.tabs.setCurrentIndex(idx)
        self._update_tab_close_button_styles()
        return doc

    def _on_editor_modified(self, editor: CodeEditor) -> None:
        self._update_tab_label(editor)
        if editor is self.current_editor():
            self._update_title()
        self._update_status()

    def _on_current_tab_changed(self, _idx: int) -> None:
        self._sync_encoding_lineending_checks()
        self._update_title()
        self._update_status()
        self._update_tab_close_button_styles()

    def _apply_tab_bar_close_button_stylesheet(self) -> None:
        """Stylesheet for tab bar; inactive tabs darker than active; close buttons blue/grey."""
        self.tabs.setStyleSheet("QTabWidget::pane { border: 0; }")
        bar = self.tabs.tabBar()
        bar.setStyleSheet(
            "QTabBar::tab {"
            "  background-color: #181818; color: #A0A0A0; padding: 6px 12px 6px 8px;"
            "  margin-right: 2px; border: none;"
            "}"
            "QTabBar::tab:selected {"
            "  background-color: #252525; color: #D4D4D4;"
            "  border: none; border-left: 3px solid #0078D7;"
            "}"
            "QTabBar::tab:selected:hover {"
            "  background-color: #252525;"
            "}"
            "QTabBar::tab:hover:!selected {"
            "  background-color: #1E1E1E;"
            "}"
            "QTabBar QPushButton#tabCloseActive {"
            "  background-color: #0078D7; color: #FFFFFF; border: none; border-radius: 2px;"
            "  min-width: 16px; max-width: 16px; min-height: 16px; max-height: 16px;"
            "  font-size: 14px; padding: 0;"
            "}"
            "QTabBar QPushButton#tabCloseActive:hover {"
            "  background-color: #1084D8; color: #FFFFFF;"
            "}"
            "QTabBar QPushButton#tabCloseActive:pressed {"
            "  background-color: #006CBE; color: #FFFFFF;"
            "}"
            "QTabBar QPushButton#tabCloseInactive {"
            "  background-color: #252525; color: #A0A0A0; border: none; border-radius: 2px;"
            "  min-width: 16px; max-width: 16px; min-height: 16px; max-height: 16px;"
            "  font-size: 14px; padding: 0;"
            "}"
            "QTabBar QPushButton#tabCloseInactive:hover {"
            "  background-color: #0078D7; color: #FFFFFF;"
            "}"
            "QTabBar QPushButton#tabCloseInactive:pressed {"
            "  background-color: #006CBE; color: #FFFFFF;"
            "}"
        )

    def _make_tab_close_button(self, index: int) -> QPushButton:
        """Our own close button (text ×) so Fusion cannot override with orange; styled via tab bar QSS."""
        bar = self.tabs.tabBar()
        btn = QPushButton("\u00D7", bar)  # Unicode × (times)
        btn.setFixedSize(16, 16)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip("Close")
        btn.setObjectName("tabCloseInactive")
        btn.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        btn.clicked.connect(lambda: self._close_tab_of_button(btn))
        return btn

    def _close_tab_of_button(self, close_btn: QPushButton) -> None:
        """Close the tab that owns this close button (index can change when tabs are removed)."""
        bar = self.tabs.tabBar()
        for i in range(bar.count()):
            if bar.tabButton(i, QTabBar.RightSide) is close_btn:
                self.close_tab_index(i)
                return

    def _update_tab_close_button_styles(self) -> None:
        """Set close button object names so tab bar stylesheet applies (active=blue, inactive=grey)."""
        bar = self.tabs.tabBar()
        current = self.tabs.currentIndex()
        for i in range(bar.count()):
            btn = bar.tabButton(i, QTabBar.RightSide)
            if btn is not None:
                btn.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
                name = "tabCloseActive" if i == current else "tabCloseInactive"
                btn.setObjectName(name)
                btn.style().unpolish(btn)
                btn.style().polish(btn)

    # ---- UI setup ----

    def _apply_icon(self) -> None:
        """Set window icon from icon.ico/icon.png in app folder, src/, or PyInstaller bundle."""
        try:
            bases = []
            if getattr(sys, "frozen", False) and getattr(sys, "_MEIPASS", ""):
                bases.append(Path(sys._MEIPASS))
            bases.append(Path(__file__).resolve().parent)
            for base in bases:
                for path in (base / "icon.ico", base / "icon.png", base / "src" / "icon.ico", base / "src" / "icon.png"):
                    if path.exists():
                        self.setWindowIcon(QIcon(str(path)))
                        return
        except Exception:
            pass

    def _build_actions(self) -> None:
        # File
        self.act_new = QAction("New", self)
        self.act_open = QAction("Open…", self)
        self.act_open_folder = QAction("Open Folder…", self)
        self.act_close_folder = QAction("Close Folder", self)
        self.act_save = QAction("Save", self)
        self.act_save_as = QAction("Save As…", self)
        self.act_close_tab = QAction("Close tab", self)
        self.act_close_all = QAction("Close all", self)
        self.act_exit = QAction("Exit", self)

        self.act_new.setShortcut(QKeySequence.New)
        self.act_open.setShortcut(QKeySequence.Open)
        self.act_save.setShortcut(QKeySequence.Save)
        self.act_save_as.setShortcut(QKeySequence.SaveAs)
        self.act_close_tab.setShortcut(QKeySequence("Ctrl+W"))
        self.act_close_all.setShortcut(QKeySequence("Ctrl+Shift+W"))

        self.act_new.triggered.connect(self.file_new)
        self.act_open.triggered.connect(self.file_open)
        self.act_open_folder.triggered.connect(self.file_open_folder)
        self.act_close_folder.triggered.connect(self.file_close_folder)
        self.act_save.triggered.connect(self.file_save)
        self.act_save_as.triggered.connect(self.file_save_as)
        self.act_close_tab.triggered.connect(self.close_current_tab)
        self.act_close_all.triggered.connect(self.close_all_tabs)
        self.act_exit.triggered.connect(self.close)

        # Edit
        self.act_undo = QAction("Undo", self)
        self.act_redo = QAction("Redo", self)
        self.act_cut = QAction("Cut", self)
        self.act_copy = QAction("Copy", self)
        self.act_paste = QAction("Paste", self)
        self.act_select_all = QAction("Select All", self)
        self.act_find = QAction("Find…", self)
        self.act_find_next = QAction("Find next", self)
        self.act_find_prev = QAction("Find previous", self)
        self.act_replace = QAction("Replace…", self)
        self.act_goto = QAction("Go to line…", self)
        self.act_duplicate_line = QAction("Duplicate line", self)
        self.act_delete_line = QAction("Delete line", self)
        self.act_indent = QAction("Indent", self)
        self.act_unindent = QAction("Unindent", self)
        self.act_toggle_comment = QAction("Toggle comment", self)
        self.act_upper_case = QAction("UPPERCASE", self)
        self.act_lower_case = QAction("lowercase", self)
        self.act_title_case = QAction("Title Case", self)
        self.act_trim_trailing = QAction("Trim trailing whitespace", self)
        self.act_move_line_up = QAction("Move line up", self)
        self.act_move_line_down = QAction("Move line down", self)

        self.act_undo.setShortcut(QKeySequence.Undo)
        self.act_redo.setShortcut(QKeySequence.Redo)
        self.act_cut.setShortcut(QKeySequence.Cut)
        self.act_copy.setShortcut(QKeySequence.Copy)
        self.act_paste.setShortcut(QKeySequence.Paste)
        self.act_select_all.setShortcut(QKeySequence.SelectAll)
        self.act_find.setShortcut(QKeySequence.Find)
        self.act_replace.setShortcut(QKeySequence.Replace)
        self.act_find_next.setShortcut(QKeySequence(Qt.Key_F3))
        self.act_find_prev.setShortcut(QKeySequence(Qt.Key_Shift + Qt.Key_F3))
        self.act_goto.setShortcut(QKeySequence("Ctrl+G"))
        self.act_duplicate_line.setShortcut(QKeySequence("Ctrl+D"))
        self.act_delete_line.setShortcut(QKeySequence("Ctrl+Shift+K"))
        self.act_indent.setShortcut(QKeySequence("Ctrl+]"))
        self.act_unindent.setShortcut(QKeySequence("Ctrl+["))
        self.act_toggle_comment.setShortcut(QKeySequence("Ctrl+/"))
        self.act_move_line_up.setShortcut(QKeySequence("Alt+Up"))
        self.act_move_line_down.setShortcut(QKeySequence("Alt+Down"))

        self.act_undo.triggered.connect(lambda: self.current_editor() and self.current_editor().undo())
        self.act_redo.triggered.connect(lambda: self.current_editor() and self.current_editor().redo())
        self.act_cut.triggered.connect(lambda: self.current_editor() and self.current_editor().cut())
        self.act_copy.triggered.connect(lambda: self.current_editor() and self.current_editor().copy())
        self.act_paste.triggered.connect(lambda: self.current_editor() and self.current_editor().paste())
        self.act_select_all.triggered.connect(lambda: self.current_editor() and self.current_editor().selectAll())
        self.act_find.triggered.connect(self.edit_find)
        self.act_find_next.triggered.connect(self.edit_find_next)
        self.act_find_prev.triggered.connect(self.edit_find_previous)
        self.act_replace.triggered.connect(self.edit_replace)
        self.act_goto.triggered.connect(self.edit_goto)
        self.act_duplicate_line.triggered.connect(self.edit_duplicate_line)
        self.act_delete_line.triggered.connect(self.edit_delete_line)
        self.act_indent.triggered.connect(self.edit_indent)
        self.act_unindent.triggered.connect(self.edit_unindent)
        self.act_toggle_comment.triggered.connect(self.edit_toggle_comment)
        self.act_upper_case.triggered.connect(lambda: self.edit_convert_case("upper"))
        self.act_lower_case.triggered.connect(lambda: self.edit_convert_case("lower"))
        self.act_title_case.triggered.connect(lambda: self.edit_convert_case("title"))
        self.act_trim_trailing.triggered.connect(self.edit_trim_trailing)
        self.act_move_line_up.triggered.connect(self.edit_move_line_up)
        self.act_move_line_down.triggered.connect(self.edit_move_line_down)

        # Format
        self.act_word_wrap = QAction("Word wrap", self)
        self.act_word_wrap.setCheckable(True)
        self.act_word_wrap.triggered.connect(self.toggle_word_wrap)
        self.act_font = QAction("Font…", self)
        self.act_font.triggered.connect(self.format_font)
        self.act_tidy = QAction("Tidy / Format selection", self)
        self.act_tidy.triggered.connect(self.format_tidy)
        self.act_unminify = QAction("Un-minify selection (CSS)", self)
        self.act_unminify.triggered.connect(self.format_unminify)
        self.act_minify = QAction("Minify selection (CSS)", self)
        self.act_minify.triggered.connect(self.format_minify)

        # View
        self.act_zoom_in = QAction("Zoom in", self)
        self.act_zoom_out = QAction("Zoom out", self)
        self.act_zoom_reset = QAction("Reset zoom", self)
        self.act_zoom_in.setShortcut(QKeySequence("Ctrl++"))
        self.act_zoom_out.setShortcut(QKeySequence("Ctrl+-"))
        self.act_zoom_reset.setShortcut(QKeySequence("Ctrl+0"))
        self.act_zoom_in.triggered.connect(self.zoom_in)
        self.act_zoom_out.triggered.connect(self.zoom_out)
        self.act_zoom_reset.triggered.connect(self.zoom_reset)

        self.act_line_numbers = QAction("Line numbers", self)
        self.act_line_numbers.setCheckable(True)
        self.act_line_numbers.triggered.connect(self.toggle_line_numbers)

        self.act_line_number_colors = QAction("Line number colors…", self)
        self.act_line_number_colors.triggered.connect(self.view_line_number_colors)

        self.act_editor_colors = QAction("Editor & minimap colors…", self)
        self.act_editor_colors.triggered.connect(self.view_editor_colors)

        self.act_tab_size = QAction("Tab size…", self)
        self.act_tab_size.triggered.connect(self.view_tab_size)
        self.act_insert_spaces = QAction("Insert spaces for tab", self)
        self.act_insert_spaces.setCheckable(True)
        self.act_insert_spaces.triggered.connect(self.toggle_insert_spaces)
        self.act_show_whitespace = QAction("Show whitespace", self)
        self.act_show_whitespace.setCheckable(True)
        self.act_show_whitespace.triggered.connect(self.toggle_show_whitespace)

        self.act_show_minimap = QAction("Code minimap", self)
        self.act_show_minimap.setCheckable(True)
        self.act_show_minimap.triggered.connect(self.toggle_minimap)

        self.act_transparency = QAction("Window transparency…", self)
        self.act_transparency.triggered.connect(self.view_transparency)

        self.act_print = QAction("Print…", self)
        self.act_print.setShortcut(QKeySequence.Print)
        self.act_print.triggered.connect(self.file_print)

        self.act_register_file_types = QAction("Register for file types…", self)
        self.act_register_file_types.triggered.connect(self._on_register_file_types)
        if os.name != "nt":
            self.act_register_file_types.setEnabled(False)

        # Help
        self.act_about = QAction("About", self)
        self.act_about.triggered.connect(self.help_about)

    def _build_menus(self) -> None:
        mb = self.menuBar()

        m_file = mb.addMenu("File")
        m_file.addAction(self.act_new)
        m_file.addAction(self.act_open)
        m_file.addAction(self.act_open_folder)
        m_file.addAction(self.act_close_folder)
        m_file.addSeparator()
        m_file.addAction(self.act_save)
        m_file.addAction(self.act_save_as)
        m_file.addSeparator()
        m_file.addAction(self.act_close_tab)
        m_file.addAction(self.act_close_all)
        m_file.addSeparator()
        self.menu_recent = m_file.addMenu("Recent files")
        m_file.addSeparator()
        m_file.addAction(self.act_print)
        if os.name == "nt":
            m_file.addAction(self.act_register_file_types)
        m_file.addSeparator()
        m_file.addAction(self.act_exit)

        m_edit = mb.addMenu("Edit")
        m_edit.addAction(self.act_undo)
        m_edit.addAction(self.act_redo)
        m_edit.addSeparator()
        m_edit.addAction(self.act_cut)
        m_edit.addAction(self.act_copy)
        m_edit.addAction(self.act_paste)
        m_edit.addAction(self.act_select_all)
        m_edit.addSeparator()
        m_edit.addAction(self.act_find)
        m_edit.addAction(self.act_find_next)
        m_edit.addAction(self.act_find_prev)
        m_edit.addAction(self.act_replace)
        m_edit.addSeparator()
        m_edit.addAction(self.act_goto)
        m_edit.addSeparator()
        m_edit.addAction(self.act_duplicate_line)
        m_edit.addAction(self.act_delete_line)
        m_edit.addAction(self.act_indent)
        m_edit.addAction(self.act_unindent)
        m_edit.addAction(self.act_toggle_comment)
        m_edit.addSeparator()
        sub_case = m_edit.addMenu("Convert case")
        sub_case.addAction(self.act_upper_case)
        sub_case.addAction(self.act_lower_case)
        sub_case.addAction(self.act_title_case)
        m_edit.addSeparator()
        m_edit.addAction(self.act_trim_trailing)
        m_edit.addSeparator()
        m_edit.addAction(self.act_move_line_up)
        m_edit.addAction(self.act_move_line_down)

        m_fmt = mb.addMenu("Format")
        m_fmt.addAction(self.act_word_wrap)
        m_fmt.addSeparator()
        m_fmt.addAction(self.act_font)
        m_fmt.addSeparator()
        m_fmt.addAction(self.act_tidy)
        m_fmt.addAction(self.act_unminify)
        m_fmt.addAction(self.act_minify)

        m_view = mb.addMenu("View")
        m_view.addAction(self.act_zoom_in)
        m_view.addAction(self.act_zoom_out)
        m_view.addAction(self.act_zoom_reset)
        m_view.addSeparator()
        m_view.addAction(self.act_line_numbers)
        m_view.addAction(self.act_line_number_colors)
        m_view.addAction(self.act_editor_colors)
        m_view.addSeparator()
        m_view.addAction(self.act_tab_size)
        m_view.addAction(self.act_insert_spaces)
        m_view.addAction(self.act_show_whitespace)
        m_view.addAction(self.act_show_minimap)
        m_view.addSeparator()
        m_view.addAction(self.act_transparency)

        self.menu_encoding = mb.addMenu("Encoding")
        self.grp_encoding = QActionGroup(self)
        self.grp_encoding.setExclusive(True)
        self.enc_actions: dict[str, QAction] = {}
        for enc in Encoding.ALL:
            a = QAction(enc, self)
            a.setCheckable(True)
            a.triggered.connect(lambda _chk=False, e=enc: self.set_encoding(e))
            self.grp_encoding.addAction(a)
            self.menu_encoding.addAction(a)
            self.enc_actions[enc] = a

        self.menu_le = mb.addMenu("Line endings")
        self.grp_le = QActionGroup(self)
        self.grp_le.setExclusive(True)
        self.le_actions: dict[str, QAction] = {}
        for le in LineEnding.ALL:
            a = QAction(le, self)
            a.setCheckable(True)
            a.triggered.connect(lambda _chk=False, l=le: self.set_line_ending(l))
            self.grp_le.addAction(a)
            self.menu_le.addAction(a)
            self.le_actions[le] = a

        m_help = mb.addMenu("Help")
        m_help.addAction(self.act_about)

        self._sync_encoding_lineending_checks()

    # ---- State + status ----

    def _update_title(self) -> None:
        doc = self.current_doc()
        title = f"{APP_TITLE} v{APP_VERSION}"
        if not doc:
            self.setWindowTitle(title)
            return
        self.setWindowTitle(f"{self._tab_text_for(doc)} - {title}")

    def _update_status(self) -> None:
        doc = self.current_doc()
        ed = self.current_editor()
        if not doc or not ed:
            self.status_label.setText("")
            return
        cur = ed.textCursor()
        line = cur.blockNumber() + 1
        col = cur.positionInBlock() + 1
        self.status_label.setText(
            f"Ln {line}, Col {col}   |   {doc.encoding}   |   {doc.line_ending}   |   Zoom {self.settings.zoom_percent}%"
        )

    def _confirm_discard_doc(self, doc: DocumentTab) -> bool:
        if not doc.editor.document().isModified():
            return True
        res = QMessageBox.question(
            self,
            "Unsaved changes",
            f"Save changes to '{doc.display_name}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
        )
        if res == QMessageBox.StandardButton.Cancel:
            return False
        if res == QMessageBox.StandardButton.Yes:
            # Save this tab
            return self._save_doc(doc)
        return True

    # ---- Recent files ----

    def _add_recent_file(self, path: Path) -> None:
        p = str(path)
        items = [x for x in (self.settings.recent_files or []) if x and x != p]
        items.insert(0, p)
        self.settings.recent_files = items[:MAX_RECENT_FILES]
        save_settings(self.settings)
        self._rebuild_recent_menu()

    def _rebuild_recent_menu(self) -> None:
        self.menu_recent.clear()
        existing = [p for p in (self.settings.recent_files or []) if Path(p).exists()]
        self.settings.recent_files = existing[:MAX_RECENT_FILES]
        save_settings(self.settings)

        if not self.settings.recent_files:
            a = QAction("(empty)", self)
            a.setEnabled(False)
            self.menu_recent.addAction(a)
            return

        for p in self.settings.recent_files:
            a = QAction(p, self)
            a.triggered.connect(lambda _chk=False, pp=p: self.file_open_path(Path(pp)))
            self.menu_recent.addAction(a)
        self.menu_recent.addSeparator()
        a_clear = QAction("Clear", self)
        a_clear.triggered.connect(self._clear_recent)
        self.menu_recent.addAction(a_clear)

    def _clear_recent(self) -> None:
        self.settings.recent_files = []
        save_settings(self.settings)
        self._rebuild_recent_menu()

    # ---- Encoding / line endings (per tab) ----

    def _sync_encoding_lineending_checks(self) -> None:
        doc = self.current_doc()
        enc = doc.encoding if doc else self.settings.encoding
        le = doc.line_ending if doc else self.settings.line_ending
        if enc in self.enc_actions:
            self.enc_actions[enc].setChecked(True)
        if le in self.le_actions:
            self.le_actions[le].setChecked(True)

    def set_encoding(self, enc: str) -> None:
        doc = self.current_doc()
        if not doc:
            return
        doc.encoding = enc
        # remember as default for new tabs
        self.settings.encoding = enc
        save_settings(self.settings)
        self._sync_encoding_lineending_checks()
        self._update_status()

    def set_line_ending(self, le: str) -> None:
        doc = self.current_doc()
        if not doc:
            return
        doc.line_ending = le
        self.settings.line_ending = le
        save_settings(self.settings)
        self._sync_encoding_lineending_checks()
        self._update_status()

    # ---- Appearance (global) ----

    def _apply_opacity(self) -> None:
        val = max(30, min(255, int(self.settings.window_opacity)))
        self.settings.window_opacity = val
        self.setWindowOpacity(val / 255.0)
        save_settings(self.settings)

    def _apply_selection_colors_to(self, ed: CodeEditor) -> None:
        epal = ed.palette()
        epal.setColor(QPalette.ColorRole.Highlight, QColor("#0078D7"))
        epal.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
        ed.setPalette(epal)

    def _apply_word_wrap_to(self, ed: CodeEditor) -> None:
        if self.settings.word_wrap:
            ed.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        else:
            ed.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)

    def _apply_font_and_zoom_to(self, ed: CodeEditor) -> None:
        zp = max(25, min(500, int(self.settings.zoom_percent)))
        base = max(6, int(self.settings.font_size))
        size = max(6, int(round(base * (zp / 100.0))))
        f = QFont(self.settings.font_name, pointSize=size)
        f.setBold(bool(self.settings.font_bold))
        f.setItalic(bool(self.settings.font_italic))
        ed.setFont(f)
        ed.refresh_line_number_margin()

    def _apply_line_numbers_to(self, ed: CodeEditor) -> None:
        ed.set_line_numbers_visible(bool(self.settings.show_line_numbers))

    def _apply_line_number_colors_to(self, ed: CodeEditor) -> None:
        bg = qcolor_from_str(self.settings.line_number_bg, LineNumberColorsDialog.DEFAULT_BG)
        fg = qcolor_from_str(self.settings.line_number_fg, LineNumberColorsDialog.DEFAULT_FG)
        ed.set_gutter_colors(bg=bg, fg=fg)

    def _apply_editor_colors_to(self, ed: CodeEditor) -> None:
        indicator = qcolor_from_str(self.settings.current_line_indicator, EditorColorsDialog.DEFAULTS["current_line_indicator"])
        line_bg = qcolor_from_str(self.settings.current_line_bg, EditorColorsDialog.DEFAULTS["current_line_bg"])
        doc_bg = qcolor_from_str(self.settings.document_bg, EditorColorsDialog.DEFAULTS["document_bg"])
        ed.set_current_line_colors(indicator=indicator, line_bg=line_bg)
        ed.set_document_bg(doc_bg)

    def _apply_minimap_colors_to(self, ed: CodeEditor) -> None:
        minimap = self._minimap_by_editor.get(ed)
        if minimap is None:
            return
        bg = qcolor_from_str(self.settings.minimap_bg, EditorColorsDialog.DEFAULTS["minimap_bg"])
        highlight_base = qcolor_from_str(self.settings.minimap_highlight_bg, EditorColorsDialog.DEFAULTS["minimap_highlight_bg"])
        alpha = max(0, min(255, int(self.settings.minimap_highlight_alpha)))
        highlight = QColor(highlight_base.red(), highlight_base.green(), highlight_base.blue(), alpha)
        minimap.set_colors(bg=bg, highlight=highlight)

    def _apply_global_editor_settings_to_all(self) -> None:
        for ed in list(self._docs_by_editor.keys()):
            self._apply_font_and_zoom_to(ed)
            self._apply_word_wrap_to(ed)
            self._apply_line_numbers_to(ed)
            self._apply_line_number_colors_to(ed)
            self._apply_editor_colors_to(ed)
            self._apply_minimap_colors_to(ed)
            self._apply_selection_colors_to(ed)
            self._apply_tab_and_whitespace_to(ed)
        self._update_status()

    def _apply_tab_and_whitespace_to(self, ed: CodeEditor) -> None:
        ed.set_tab_settings(self.settings.tab_size, self.settings.insert_spaces)
        opt = ed.document().defaultTextOption()
        if self.settings.show_whitespace:
            opt.setFlags(opt.flags() | QTextOption.Flag.ShowTabsAndSpaces)
        else:
            opt.setFlags(opt.flags() & ~QTextOption.Flag.ShowTabsAndSpaces)
        ed.document().setDefaultTextOption(opt)

    def toggle_word_wrap(self) -> None:
        self.settings.word_wrap = not self.settings.word_wrap
        self.act_word_wrap.setChecked(bool(self.settings.word_wrap))
        save_settings(self.settings)
        self._apply_global_editor_settings_to_all()

    def zoom_in(self) -> None:
        self.settings.zoom_percent = min(500, int(self.settings.zoom_percent) + 10)
        save_settings(self.settings)
        self._apply_global_editor_settings_to_all()

    def zoom_out(self) -> None:
        self.settings.zoom_percent = max(25, int(self.settings.zoom_percent) - 10)
        save_settings(self.settings)
        self._apply_global_editor_settings_to_all()

    def zoom_reset(self) -> None:
        self.settings.zoom_percent = 100
        save_settings(self.settings)
        self._apply_global_editor_settings_to_all()

    def toggle_line_numbers(self) -> None:
        self.settings.show_line_numbers = not bool(self.settings.show_line_numbers)
        self.act_line_numbers.setChecked(bool(self.settings.show_line_numbers))
        save_settings(self.settings)
        self._apply_global_editor_settings_to_all()

    def view_line_number_colors(self) -> None:
        current_bg = qcolor_from_str(self.settings.line_number_bg, LineNumberColorsDialog.DEFAULT_BG)
        current_fg = qcolor_from_str(self.settings.line_number_fg, LineNumberColorsDialog.DEFAULT_FG)
        dlg = LineNumberColorsDialog(self, bg=current_bg, fg=current_fg)
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.result:
            return
        bg, fg = dlg.result
        self.settings.line_number_bg = bg.name()
        self.settings.line_number_fg = fg.name()
        save_settings(self.settings)
        self._apply_global_editor_settings_to_all()

    def view_editor_colors(self) -> None:
        indicator = qcolor_from_str(self.settings.current_line_indicator, EditorColorsDialog.DEFAULTS["current_line_indicator"])
        line_bg = qcolor_from_str(self.settings.current_line_bg, EditorColorsDialog.DEFAULTS["current_line_bg"])
        doc_bg = qcolor_from_str(self.settings.document_bg, EditorColorsDialog.DEFAULTS["document_bg"])
        minimap_bg = qcolor_from_str(self.settings.minimap_bg, EditorColorsDialog.DEFAULTS["minimap_bg"])
        minimap_hl = qcolor_from_str(self.settings.minimap_highlight_bg, EditorColorsDialog.DEFAULTS["minimap_highlight_bg"])
        dlg = EditorColorsDialog(
            self,
            current_line_indicator=indicator,
            current_line_bg=line_bg,
            document_bg=doc_bg,
            minimap_bg=minimap_bg,
            minimap_highlight_bg=minimap_hl,
            minimap_highlight_alpha=int(self.settings.minimap_highlight_alpha),
        )
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.result:
            return
        r = dlg.result
        self.settings.current_line_indicator = r["current_line_indicator"]
        self.settings.current_line_bg = r["current_line_bg"]
        self.settings.document_bg = r["document_bg"]
        self.settings.minimap_bg = r["minimap_bg"]
        self.settings.minimap_highlight_bg = r["minimap_highlight_bg"]
        self.settings.minimap_highlight_alpha = r["minimap_highlight_alpha"]
        save_settings(self.settings)
        self._apply_global_editor_settings_to_all()

    def view_tab_size(self) -> None:
        val, ok = QInputDialog.getInt(
            self,
            "Tab size",
            "Tab size (1–16):",
            self.settings.tab_size,
            1,
            16,
            1,
        )
        if not ok:
            return
        self.settings.tab_size = max(1, min(16, val))
        save_settings(self.settings)
        self._apply_global_editor_settings_to_all()

    def toggle_insert_spaces(self) -> None:
        self.settings.insert_spaces = not self.settings.insert_spaces
        self.act_insert_spaces.setChecked(bool(self.settings.insert_spaces))
        save_settings(self.settings)
        self._apply_global_editor_settings_to_all()

    def toggle_show_whitespace(self) -> None:
        self.settings.show_whitespace = not self.settings.show_whitespace
        self.act_show_whitespace.setChecked(bool(self.settings.show_whitespace))
        save_settings(self.settings)
        self._apply_global_editor_settings_to_all()

    def toggle_minimap(self) -> None:
        self.settings.show_minimap = not self.settings.show_minimap
        self.act_show_minimap.setChecked(bool(self.settings.show_minimap))
        show = bool(self.settings.show_minimap)
        for ed, minimap in self._minimap_by_editor.items():
            minimap.setVisible(show)
            minimap.setFixedWidth(MINIMAP_WIDTH if show else 0)
        save_settings(self.settings)

    def file_print(self) -> None:
        ed = self.current_editor()
        if ed is None:
            return
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        dlg = QPrintDialog(printer, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            ed.print_(printer)

    def view_transparency(self) -> None:
        val, ok = QInputDialog.getInt(
            self,
            "Transparency",
            "Window opacity (30..255):",
            int(self.settings.window_opacity),
            30,
            255,
        )
        if not ok:
            return
        self.settings.window_opacity = int(val)
        self._apply_opacity()

    def format_font(self) -> None:
        ed = self.current_editor()
        current = ed.font() if ed else QFont(self.settings.font_name, self.settings.font_size)
        ok, font = QFontDialog.getFont(current, self, "Font")
        if not ok:
            return
        self.settings.font_name = font.family()
        self.settings.font_size = int(font.pointSize() or self.settings.font_size)
        self.settings.font_bold = bool(font.bold())
        self.settings.font_italic = bool(font.italic())
        save_settings(self.settings)
        self._apply_global_editor_settings_to_all()

    def format_tidy(self) -> None:
        """Tidy / format selection or document (HTML, JSON, Python, JS, CSS)."""
        ed = self.current_editor()
        doc = self.current_doc()
        if ed is None:
            return
        ext = doc.file_path.suffix if doc and doc.file_path else ""
        tidy_fn = _tidy_for_extension(ext)
        if tidy_fn is None:
            QMessageBox.information(
                self,
                "Tidy / Format",
                "No formatter for this file type.\n\n"
                "Save the file with extension: .html, .json, .py, .js, .ts, .tsx, or .css",
            )
            return
        cur = ed.textCursor()
        if cur.hasSelection():
            text = cur.selectedText().replace("\u2029", "\n")
        else:
            text = ed.toPlainText()
        try:
            result = tidy_fn(text)
        except Exception:
            result = None
        if result is None:
            msg = (
                "Could not format.\n\n"
                "• HTML/JSON/CSS: check syntax.\n"
                "• Python: install black or autopep8 (pip install black).\n"
                "• JS/TS: install js-beautify (npx js-beautify) or pip install jsbeautifier"
            )
            if getattr(sys, "frozen", False) and ext == ".py" and _last_python_tidy_error:
                msg += "\n\nDetails: " + _last_python_tidy_error
            QMessageBox.warning(self, "Tidy / Format", msg)
            return
        if cur.hasSelection():
            cur.insertText(result)
        else:
            ed.setPlainText(result)
        ed.document().setModified(True)

    def format_unminify(self) -> None:
        """Un-minify (beautify) CSS in selection or whole document."""
        ed = self.current_editor()
        if ed is None:
            return
        cur = ed.textCursor()
        if cur.hasSelection():
            text = cur.selectedText().replace("\u2029", "\n")
            try:
                result = unminify_css(text)
            except Exception:
                QMessageBox.warning(self, "Un-minify", "Could not un-minify the selection (invalid or non-CSS?).")
                return
            cur.insertText(result)
        else:
            text = ed.toPlainText()
            try:
                result = unminify_css(text)
            except Exception:
                QMessageBox.warning(self, "Un-minify", "Could not un-minify the document (invalid or non-CSS?).")
                return
            ed.setPlainText(result)
        ed.document().setModified(True)

    def format_minify(self) -> None:
        """Minify CSS in selection or whole document."""
        ed = self.current_editor()
        if ed is None:
            return
        cur = ed.textCursor()
        if cur.hasSelection():
            text = cur.selectedText().replace("\u2029", "\n")
            try:
                result = minify_css(text)
            except Exception:
                QMessageBox.warning(self, "Minify", "Could not minify the selection (invalid or non-CSS?).")
                return
            cur.insertText(result)
        else:
            text = ed.toPlainText()
            try:
                result = minify_css(text)
            except Exception:
                QMessageBox.warning(self, "Minify", "Could not minify the document (invalid or non-CSS?).")
                return
            ed.setPlainText(result)
        ed.document().setModified(True)

    # ---- Find / replace / goto ----

    def edit_find(self) -> None:
        self.find_dialog.edit_find.setText(self.find_text)
        self.find_dialog.edit_replace.setText(self.replace_text)
        self.find_dialog.show()
        self.find_dialog.raise_()
        self.find_dialog.activateWindow()

    def edit_replace(self) -> None:
        self.edit_find()

    def edit_find_next(self) -> None:
        if not self.find_text:
            self.edit_find()
            return
        self.find_dialog.edit_find.setText(self.find_text)
        self.find_dialog.find_next()

    def edit_find_previous(self) -> None:
        if not self.find_text:
            self.edit_find()
            return
        self.find_dialog.edit_find.setText(self.find_text)
        self.find_dialog.find_previous()

    def find_next(self, needle: str, flags: QTextDocument.FindFlags, use_regex: bool = False) -> bool:
        ed = self.current_editor()
        if ed is None:
            return False
        cur = ed.textCursor()
        backward = bool(flags & QTextDocument.FindFlag.FindBackward)
        if use_regex:
            try:
                rx = QRegularExpression(needle)
                if not rx.isValid():
                    return False
                found = ed.document().find(rx, cur, flags)
            except Exception:
                return False
        else:
            found = ed.document().find(needle, cur, flags)
        if found.isNull():
            start = QTextCursor(ed.document())
            if backward:
                start.movePosition(QTextCursor.MoveOperation.End)
            else:
                start.movePosition(QTextCursor.MoveOperation.Start)
            if use_regex:
                found = ed.document().find(QRegularExpression(needle), start, flags)
            else:
                found = ed.document().find(needle, start, flags)
        if found.isNull():
            return False
        ed.setTextCursor(found)
        ed.set_find_highlight(found)
        ed.setFocus(Qt.FocusReason.OtherFocusReason)
        return True

    def edit_goto(self) -> None:
        ed = self.current_editor()
        if ed is None:
            return
        max_line = max(1, ed.document().blockCount())
        line, ok = QInputDialog.getInt(self, "Go to line", "Line number:", 1, 1, max_line, 1)
        if not ok:
            return
        line = max(1, min(line, max_line))
        block = ed.document().findBlockByNumber(line - 1)
        pos = block.position() if block.isValid() else 0
        cur = ed.textCursor()
        cur.setPosition(pos)
        ed.setTextCursor(cur)
        ed.setFocus(Qt.FocusReason.OtherFocusReason)
        self._update_status()

    def edit_duplicate_line(self) -> None:
        ed = self.current_editor()
        if ed is None:
            return
        cur = ed.textCursor()
        cur.select(QTextCursor.SelectionType.BlockUnderCursor)
        text = cur.selectedText().replace("\u2029", "\n")
        if not text.endswith("\n"):
            text += "\n"
        cur.clearSelection()
        cur.movePosition(QTextCursor.MoveOperation.EndOfBlock)
        cur.insertText("\n" + text)
        ed.document().setModified(True)

    def edit_delete_line(self) -> None:
        ed = self.current_editor()
        if ed is None:
            return
        cur = ed.textCursor()
        cur.select(QTextCursor.SelectionType.BlockUnderCursor)
        cur.removeSelectedText()
        cur.deletePreviousChar()  # remove newline
        ed.document().setModified(True)

    def edit_indent(self) -> None:
        ed = self.current_editor()
        if ed is None:
            return
        cur = ed.textCursor()
        indent = self.settings.tab_size * (" " if self.settings.insert_spaces else "\t")
        if cur.hasSelection():
            start = cur.selectionStart()
            end = cur.selectionEnd()
            cur.setPosition(start)
            cur.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            start_block = cur.blockNumber()
            cur.setPosition(end)
            cur.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            end_block = cur.blockNumber()
            cur.beginEditBlock()
            for _ in range(end_block - start_block + 1):
                cur.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                cur.insertText(indent)
                cur.movePosition(QTextCursor.MoveOperation.Down)
            cur.endEditBlock()
        else:
            cur.insertText(indent)
        ed.document().setModified(True)

    def edit_unindent(self) -> None:
        ed = self.current_editor()
        if ed is None:
            return
        cur = ed.textCursor()
        tab_size = self.settings.tab_size

        def unindent_line(c: QTextCursor) -> None:
            c.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            block_text = c.block().text()
            remove = 0
            if self.settings.insert_spaces:
                for c in block_text[:tab_size]:
                    if c == " ":
                        remove += 1
                    else:
                        break
            else:
                if block_text.startswith("\t"):
                    remove = 1
            if remove:
                for _ in range(remove):
                    c.deleteChar()

        if cur.hasSelection():
            start = cur.selectionStart()
            end = cur.selectionEnd()
            cur.setPosition(start)
            cur.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            start_block = cur.blockNumber()
            cur.setPosition(end)
            cur.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            end_block = cur.blockNumber()
            cur.beginEditBlock()
            for _ in range(end_block - start_block + 1):
                unindent_line(cur)
                cur.movePosition(QTextCursor.MoveOperation.Down)
            cur.endEditBlock()
        else:
            unindent_line(cur)
        ed.document().setModified(True)

    def _comment_prefix_for_extension(self, ext: str) -> tuple[Optional[str], Optional[str], Optional[str]]:
        """Return (line_comment, block_start, block_end) e.g. ('#', None, None) or (None, '/*', '*/')."""
        ext = ext.lower()
        if ext in (".py", ".sh", ".bash", ".yml", ".yaml", ".sql", ".ini", ".cfg", ".conf", ".r", ".rb"):
            return ("#", None, None)
        if ext in (".js", ".mjs", ".cjs", ".ts", ".tsx", ".java", ".c", ".h", ".cpp", ".hpp", ".cc", ".cxx", ".php", ".cs"):
            return ("//", None, None)
        if ext == ".css":
            return (None, "/*", "*/")
        if ext in (".html", ".htm", ".xhtml", ".xml"):
            return (None, "<!--", "-->")
        return ("#", None, None)

    def edit_toggle_comment(self) -> None:
        ed = self.current_editor()
        doc = self.current_doc()
        if ed is None:
            return
        cur = ed.textCursor()
        ext = doc.file_path.suffix if doc and doc.file_path else ""
        line_c, block_start, block_end = self._comment_prefix_for_extension(ext)
        if cur.hasSelection():
            start = cur.selectionStart()
            end = cur.selectionEnd()
            cur.setPosition(start)
            cur.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            start_block = cur.blockNumber()
            cur.setPosition(end)
            cur.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            end_block = cur.blockNumber()
        else:
            start_block = end_block = cur.blockNumber()
        lines: list[str] = []
        block = ed.document().findBlockByNumber(start_block)
        while block.isValid() and block.blockNumber() <= end_block:
            lines.append(block.text())
            block = block.next()
        if line_c:
            # Line comment: if all non-empty lines have comment, uncomment; else comment
            non_empty = [l for l in lines if l.strip()]
            all_commented = all(l.lstrip().startswith(line_c) for l in non_empty) if non_empty else False
            new_lines = []
            for l in lines:
                stripped = l.lstrip()
                if not stripped:
                    new_lines.append(l)
                    continue
                if all_commented and stripped.startswith(line_c):
                    after = stripped[len(line_c):]
                    if after.startswith(" "):
                        after = after[1:]
                    new_lines.append(l[: len(l) - len(stripped)] + after)
                elif not all_commented:
                    new_lines.append(l[: len(l) - len(stripped)] + line_c + " " + stripped)
                else:
                    new_lines.append(l)
            cur.setPosition(ed.document().findBlockByNumber(start_block).position())
            cur.movePosition(QTextCursor.MoveOperation.Down, QTextCursor.MoveMode.KeepAnchor, end_block - start_block)
            cur.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
            cur.insertText("\n".join(new_lines))
        elif block_start and block_end:
            full = "\n".join(lines)
            if full.strip().startswith(block_start) and full.strip().endswith(block_end):
                inner = full.strip()[len(block_start): -len(block_end)].strip()
                new_lines = inner.split("\n")
            else:
                new_lines = [block_start + " " + l.strip() + " " + block_end if l.strip() else l for l in lines]
            cur.setPosition(ed.document().findBlockByNumber(start_block).position())
            cur.movePosition(QTextCursor.MoveOperation.Down, QTextCursor.MoveMode.KeepAnchor, end_block - start_block)
            cur.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
            cur.insertText("\n".join(new_lines))
        ed.document().setModified(True)

    def edit_convert_case(self, mode: str) -> None:
        ed = self.current_editor()
        if ed is None:
            return
        cur = ed.textCursor()
        if not cur.hasSelection():
            cur.select(QTextCursor.SelectionType.WordUnderCursor)
        if not cur.hasSelection():
            return
        text = cur.selectedText()
        if mode == "upper":
            new_text = text.upper()
        elif mode == "lower":
            new_text = text.lower()
        else:
            new_text = text.title()
        cur.insertText(new_text)
        ed.document().setModified(True)

    def edit_trim_trailing(self) -> None:
        ed = self.current_editor()
        if ed is None:
            return
        text = ed.toPlainText()
        lines = text.split("\n")
        new_lines = [line.rstrip() for line in lines]
        if lines != new_lines:
            ed.setPlainText("\n".join(new_lines))
            ed.document().setModified(True)

    def edit_move_line_up(self) -> None:
        ed = self.current_editor()
        if ed is None:
            return
        cur = ed.textCursor()
        block = cur.block()
        if block.blockNumber() == 0:
            return
        prev = block.previous()
        if not prev.isValid():
            return
        cur.select(QTextCursor.SelectionType.BlockUnderCursor)
        text = cur.selectedText().replace("\u2029", "\n")
        cur.removeSelectedText()
        cur.deletePreviousChar()
        cur.setPosition(prev.position())
        cur.insertText(text + "\n")
        cur.movePosition(QTextCursor.MoveOperation.Up)
        ed.setTextCursor(cur)
        ed.document().setModified(True)

    def edit_move_line_down(self) -> None:
        ed = self.current_editor()
        if ed is None:
            return
        cur = ed.textCursor()
        block = cur.block()
        next_block = block.next()
        if not next_block.isValid():
            return
        cur.select(QTextCursor.SelectionType.BlockUnderCursor)
        text = cur.selectedText().replace("\u2029", "\n")
        cur.removeSelectedText()
        cur.deleteChar()
        cur.setPosition(next_block.position())
        cur.insertText("\n" + text)
        ed.setTextCursor(cur)
        ed.document().setModified(True)

    # ---- File IO (per tab) ----

    def file_new(self) -> None:
        # New tab, defaults from settings
        self._create_tab(
            file_path=None,
            text="",
            encoding=self.settings.encoding,
            line_ending=self.settings.line_ending,
            display_name=self._new_untitled_name(),
            make_current=True,
        )
        self._sync_encoding_lineending_checks()
        self._update_title()
        self._update_status()

    def file_open(self) -> None:
        initial = _initial_open_dir(self.settings)
        p, _ = QFileDialog.getOpenFileName(
            self,
            "Open",
            initial,
            "Text files (*.txt *.log *.md *.ini *.json *.html *.htm *.xhtml *.css *.js *.ts *.tsx *.php *.xml *.yml *.yaml *.sql *.sh *.c *.h *.cpp *.hpp *.py *.rc *.cmake *.cfg *.conf *.bat *.spec *.reg *.ps1 *.psm1 *.psd1 *.ps1xml *.pssc *.psrc *.cdxml);;All files (*.*)",
        )
        if not p:
            return
        self.settings.last_open_dir = str(Path(p).resolve().parent)
        save_settings(self.settings)
        self.file_open_path(Path(p))

    def file_open_folder(self) -> None:
        initial = _initial_open_dir(self.settings)
        p = QFileDialog.getExistingDirectory(self, "Open Folder", initial)
        if not p:
            return
        path = Path(p)
        self.settings.last_open_dir = str(path.resolve())
        save_settings(self.settings)
        self._folder_root = path
        self._folder_title_label.setText(path.name)
        self._folder_title_label.setToolTip(str(path.resolve()))
        self._fs_model.setRootPath(p)
        self._folder_tree.setRootIndex(self._fs_model.index(p))
        self._folder_container.setVisible(True)
        self._splitter.setSizes([FOLDER_SIDEBAR_WIDTH, 99999])
        self.act_close_folder.setEnabled(True)

    def file_close_folder(self) -> None:
        self._folder_root = None
        self._folder_title_label.setText("")
        self._folder_title_label.setToolTip("")
        self._fs_model.setRootPath("")
        self._folder_tree.setRootIndex(self._fs_model.index(""))
        self._folder_container.setVisible(False)
        self._splitter.setSizes([0, 1])
        self.act_close_folder.setEnabled(False)

    def file_open_path(self, path: Path) -> None:
        # If already open, focus the tab.
        for ed, doc in self._docs_by_editor.items():
            if doc.file_path and doc.file_path.resolve() == path.resolve():
                idx = self._tab_index_of_editor(ed)
                if idx >= 0:
                    self.tabs.setCurrentIndex(idx)
                return

        try:
            try:
                size = path.stat().st_size
            except OSError:
                size = None

            if size is not None and size > HARD_OPEN_BYTES:
                QMessageBox.critical(
                    self,
                    "Open",
                    "File is too large to open safely.\n\n"
                    f"{path}\n\n"
                    f"Size: {_format_bytes(int(size))}\n"
                    f"Limit: {_format_bytes(HARD_OPEN_BYTES)}",
                )
                return

            if size is not None and size > WARN_OPEN_BYTES:
                res = QMessageBox.warning(
                    self,
                    "Open large file",
                    "This file is large and may make the app slow or unresponsive.\n\n"
                    f"{path}\n\n"
                    f"Size: {_format_bytes(int(size))}\n\n"
                    "Open anyway?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if res != QMessageBox.StandardButton.Yes:
                    return

            raw = path.read_bytes()
        except OSError as e:
            QMessageBox.critical(self, "Open", f"Failed to open file:\n{path}\n\n{e}")
            return

        enc = detect_encoding(raw)
        try:
            text = decode_bytes(raw, enc)
        except Exception as e:
            QMessageBox.critical(self, "Open", f"Failed to decode file:\n{path}\n\n{e}")
            return

        doc = self._create_tab(
            file_path=path,
            text=normalize_line_endings(text),
            encoding=enc,
            line_ending=detect_line_ending(text),
            display_name=path.name,
            make_current=True,
        )
        try:
            st = path.stat()
            doc.disk_mtime_ns = getattr(st, "st_mtime_ns", int(st.st_mtime * 1_000_000_000))
            doc.disk_size = int(st.st_size)
        except OSError:
            doc.disk_mtime_ns = None
            doc.disk_size = None
        doc.editor.clear_find_highlight()
        self._add_recent_file(path)
        self._sync_encoding_lineending_checks()
        self._update_title()
        self._update_status()

    def _disk_signature(self, path: Path) -> Optional[tuple[int, int]]:
        try:
            st = path.stat()
            mtime_ns = getattr(st, "st_mtime_ns", int(st.st_mtime * 1_000_000_000))
            return (int(mtime_ns), int(st.st_size))
        except OSError:
            return None

    def _check_external_file_change(self) -> None:
        """If the current tab's file was modified by another application, prompt to reload or keep buffer (Notepad++ style)."""
        if self._skip_next_external_change_check:
            self._skip_next_external_change_check = False
            return
        doc = self.current_doc()
        if doc is None or doc.file_path is None:
            return
        current = self._disk_signature(doc.file_path)
        if current is None:
            return  # file deleted or inaccessible
        if doc.disk_mtime_ns is None or doc.disk_size is None:
            return
        if (doc.disk_mtime_ns, doc.disk_size) == current:
            return
        # File on disk changed - set skip before showing so when dialog closes and focus returns we don't re-prompt
        self._skip_next_external_change_check = True
        msg = QMessageBox(self)
        msg.setWindowTitle("File modified by another application")
        msg.setIcon(QMessageBox.Icon.Question)
        if doc.editor.document().isModified():
            msg.setText(
                "This file has been modified by another application.\n\n"
                "You have unsaved changes in this tab.\n\n"
                "Reload from disk (discard your changes)? Or keep your version (overwrite file on next save)?"
            )
        else:
            msg.setText(
                "This file has been modified by another application.\n\n"
                "Reload from disk or keep your current buffer?"
            )
        btn_reload = msg.addButton("Reload", QMessageBox.ButtonRole.AcceptRole)
        btn_keep = msg.addButton("Keep current", QMessageBox.ButtonRole.RejectRole)
        msg.setDefaultButton(btn_reload)
        msg.exec()
        clicked = msg.clickedButton()
        if clicked == btn_reload:
            try:
                raw = doc.file_path.read_bytes()
            except OSError as e:
                QMessageBox.critical(
                    self,
                    "Reload",
                    f"Could not read file:\n{doc.file_path}\n\n{e}",
                )
                return
            enc = detect_encoding(raw)
            try:
                text = decode_bytes(raw, enc)
            except Exception as e:
                QMessageBox.critical(
                    self,
                    "Reload",
                    f"Could not decode file:\n{doc.file_path}\n\n{e}",
                )
                return
            doc.editor.setPlainText(normalize_line_endings(text))
            doc.encoding = enc
            doc.line_ending = detect_line_ending(text)
            doc.disk_mtime_ns = current[0]
            doc.disk_size = current[1]
            doc.editor.document().setModified(False)
            self._sync_encoding_lineending_checks()
            self._update_title()
            self._update_status()
        else:
            # Keep current: update stored signature so we don't prompt again until file changes again
            doc.disk_mtime_ns = current[0]
            doc.disk_size = current[1]

    def _confirm_overwrite_if_changed(self, doc: DocumentTab) -> str:
        if doc.file_path is None:
            return "overwrite"

        previous = None
        if doc.disk_mtime_ns is not None and doc.disk_size is not None:
            previous = (int(doc.disk_mtime_ns), int(doc.disk_size))
        if previous is None:
            return "overwrite"

        current = self._disk_signature(doc.file_path)
        if previous is not None and current is not None and current == previous:
            return "overwrite"

        # If we cannot stat the file anymore, or it changed, warn before overwriting.
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Icon.Warning)
        msg.setWindowTitle("File changed on disk")
        if current is None:
            msg.setText("The file could not be read from disk.")
            msg.setInformativeText(f"{doc.file_path}\n\nSaving may overwrite or recreate the file.")
        else:
            msg.setText("The file has changed on disk since it was opened.")
            msg.setInformativeText(f"{doc.file_path}\n\nSaving now will overwrite those changes.")

        btn_overwrite = msg.addButton("Overwrite", QMessageBox.ButtonRole.AcceptRole)
        btn_save_as = msg.addButton("Save As…", QMessageBox.ButtonRole.ActionRole)
        btn_cancel = msg.addButton(QMessageBox.StandardButton.Cancel)
        msg.setDefaultButton(btn_cancel)
        msg.exec()

        clicked = msg.clickedButton()
        if clicked == btn_overwrite:
            return "overwrite"
        if clicked == btn_save_as:
            return "save_as"
        return "cancel"

    def _save_doc(self, doc: DocumentTab) -> bool:
        if doc.file_path is None:
            return self._save_doc_as(doc)

        decision = self._confirm_overwrite_if_changed(doc)
        if decision == "cancel":
            return False
        if decision == "save_as":
            return self._save_doc_as(doc)

        text = doc.editor.toPlainText()
        text = apply_line_endings(text, doc.line_ending)
        try:
            data = encode_text(text, doc.encoding)
        except UnicodeEncodeError:
            msg = QMessageBox(self)
            msg.setIcon(QMessageBox.Icon.Warning)
            msg.setWindowTitle("Encoding error")
            msg.setText("This file contains characters that cannot be saved with the selected encoding.")
            msg.setInformativeText(f"Encoding: {doc.encoding}\n\nChoose how to proceed.")

            btn_utf8 = msg.addButton("Save as UTF-8", QMessageBox.ButtonRole.AcceptRole)
            btn_replace = msg.addButton("Save with replacement", QMessageBox.ButtonRole.DestructiveRole)
            btn_cancel = msg.addButton(QMessageBox.StandardButton.Cancel)
            msg.setDefaultButton(btn_cancel)
            msg.exec()

            clicked = msg.clickedButton()
            if clicked == btn_cancel:
                return False
            if clicked == btn_utf8:
                doc.encoding = Encoding.UTF8
                self._sync_encoding_lineending_checks()
                self._update_status()
                data = encode_text(text, doc.encoding)
            else:
                codec = {
                    Encoding.UTF8: "utf-8",
                    Encoding.UTF8_BOM: "utf-8-sig",
                    Encoding.UTF16_LE: "utf-16-le",
                    Encoding.UTF16_BE: "utf-16-be",
                    Encoding.ANSI: "cp1252",
                }.get(doc.encoding, "utf-8")
                data = text.encode(codec, errors="replace")
        try:
            atomic_write_bytes(doc.file_path, data)
        except OSError as e:
            QMessageBox.critical(self, "Save", f"Failed to save file:\n{doc.file_path}\n\n{e}")
            return False
        try:
            st = doc.file_path.stat()
            doc.disk_mtime_ns = getattr(st, "st_mtime_ns", int(st.st_mtime * 1_000_000_000))
            doc.disk_size = int(st.st_size)
        except OSError:
            doc.disk_mtime_ns = None
            doc.disk_size = None
        doc.editor.document().setModified(False)
        doc.editor.clear_find_highlight()
        self._add_recent_file(doc.file_path)
        self._update_tab_label(doc.editor)
        return True

    def _save_doc_as(self, doc: DocumentTab) -> bool:
        p, _ = QFileDialog.getSaveFileName(
            self,
            "Save As",
            str(doc.file_path) if doc.file_path else f"{doc.display_name}.txt",
            "Text files (*.txt);;All files (*.*)",
        )
        if not p:
            return False
        doc.file_path = Path(p)
        doc.display_name = doc.file_path.name
        doc.disk_mtime_ns = None
        doc.disk_size = None
        ok = self._save_doc(doc)
        self._update_tab_label(doc.editor)
        self._update_title()
        return ok

    def file_save(self) -> bool:
        doc = self.current_doc()
        if not doc:
            return False
        ok = self._save_doc(doc)
        self._update_title()
        return ok

    def file_save_as(self) -> bool:
        doc = self.current_doc()
        if not doc:
            return False
        ok = self._save_doc_as(doc)
        self._update_title()
        return ok

    # ---- Tab closing ----

    def close_tab_index(self, index: int) -> None:
        w = self.tabs.widget(index)
        ed = getattr(w, "_editor", w)
        if not isinstance(ed, CodeEditor):
            self.tabs.removeTab(index)
            return
        doc = self._docs_by_editor.get(ed)
        if doc and not self._confirm_discard_doc(doc):
            return
        self._docs_by_editor.pop(ed, None)
        self._minimap_by_editor.pop(ed, None)
        self.tabs.removeTab(index)
        w.deleteLater()
        self._update_tab_close_button_styles()
        if self.tabs.count() == 0:
            self.file_new()

    def close_current_tab(self) -> None:
        idx = self.tabs.currentIndex()
        if idx >= 0:
            self.close_tab_index(idx)

    def close_all_tabs(self) -> None:
        # Close from end to start
        for idx in range(self.tabs.count() - 1, -1, -1):
            w = self.tabs.widget(idx)
            ed = getattr(w, "_editor", w)
            if isinstance(ed, CodeEditor):
                doc = self._docs_by_editor.get(ed)
                if doc and not self._confirm_discard_doc(doc):
                    return
                self._docs_by_editor.pop(ed, None)
                self._minimap_by_editor.pop(ed, None)
            self.tabs.removeTab(idx)
            if w:
                w.deleteLater()
        # Leave one empty tab
        self.file_new()

    # ---- Help ----

    def _on_register_file_types(self) -> None:
        if os.name != "nt":
            QMessageBox.warning(self, "File associations", "Only available on Windows.")
            return
        if not _winreg_exe_path():
            QMessageBox.warning(
                self,
                "File associations",
                "Run the built MidnightEditor.exe, then use File → Register for file types. "
                "If registration fails, try right‑click MidnightEditor.exe → Run as administrator.",
            )
            return
        dlg = FileAssociationsDialog(self)
        dlg.show()

    def help_about(self) -> None:
        msg = QMessageBox(self)
        msg.setWindowTitle("About")
        # Use icon512.png scaled to 80x80 if available (app dir or PyInstaller bundle).
        icon_path = None
        try:
            bases = []
            if getattr(sys, "frozen", False) and getattr(sys, "_MEIPASS", ""):
                bases.append(Path(sys._MEIPASS))
            bases.append(Path(__file__).resolve().parent)
            for base in bases:
                for name in ("icon512.png", "icon.png"):
                    p = base / name
                    if p.exists():
                        icon_path = p
                        break
                if icon_path is not None:
                    break
        except Exception:
            pass
        set_custom_icon = False
        if icon_path is not None:
            img = QImage(str(icon_path))
            if not img.isNull():
                pix = QPixmap.fromImage(
                    img.scaled(80, 80, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                )
                if not pix.isNull():
                    msg.setIconPixmap(pix)
                    set_custom_icon = True
        if not set_custom_icon:
            msg.setIcon(QMessageBox.Icon.Information)
        msg.setText(
            f"<h3>{APP_TITLE} v{APP_VERSION}</h3>"
            "<p>A lightweight Notepad-style code and text editor with a dark theme, "
            "built in Python with PySide6/Qt. Supports syntax highlighting, a folder sidebar, "
            "code minimap, and formatting (HTML, JSON, Python, JS, CSS).</p>"
            "<p><b>Creator:</b> Kaninen</p>"
            "<p><b>License:</b> MIT License.</p>"
            "<p>Inspired by the original Win32 C++ project.</p>"
        )
        msg.setTextFormat(Qt.TextFormat.RichText)
        msg.exec()

    # ---- Qt overrides ----

    def changeEvent(self, event) -> None:  # type: ignore[override]
        super().changeEvent(event)
        if event.type() != QEvent.Type.ActivationChange:
            return
        if self.isActiveWindow():
            self._external_change_timer.start(3000)
            # Defer check so it runs after any dialog-close handling; avoids re-prompt right after Reload/Keep current
            QTimer.singleShot(0, self._check_external_file_change)
        else:
            self._external_change_timer.stop()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        for idx in range(self.tabs.count() - 1, -1, -1):
            w = self.tabs.widget(idx)
            ed = getattr(w, "_editor", w)
            if not isinstance(ed, CodeEditor):
                continue
            doc = self._docs_by_editor.get(ed)
            if doc and not self._confirm_discard_doc(doc):
                event.ignore()
                return
        save_settings(self.settings)
        event.accept()


SINGLE_INSTANCE_SERVER_NAME = "MidnightEditor_SingleInstance"


def _try_send_to_existing_instance(file_paths: list[Path]) -> bool:
    """If another instance is running, send it the paths and return True. Else return False."""
    try:
        socket = QLocalSocket()
        socket.connectToServer(SINGLE_INSTANCE_SERVER_NAME)
        if not socket.waitForConnected(500):
            return False
        # Send one path per line (UTF-8)
        data = "\n".join(str(p.resolve()) for p in file_paths) + "\n"
        socket.write(data.encode("utf-8"))
        socket.flush()
        socket.disconnectFromServer()
        if socket.state() != QLocalSocket.LocalSocketState.UnconnectedState:
            socket.waitForDisconnected(500)
        return True
    except Exception:
        return False


def _install_single_instance_server(app: QApplication, win: "MainWindow") -> None:
    """Listen for other instances; when they send file paths, open them in win and raise."""
    server = QLocalServer(win)
    if not server.listen(SINGLE_INSTANCE_SERVER_NAME):
        return
    _server_data: dict[QLocalSocket, bytearray] = {}

    def on_new_connection() -> None:
        sock = server.nextPendingConnection()
        if sock is None:
            return
        _server_data[sock] = bytearray()

        def on_ready_read() -> None:
            _server_data[sock].extend(sock.readAll().data())

        def on_disconnected() -> None:
            try:
                raw = bytes(_server_data[sock]).decode("utf-8", errors="replace").strip()
                for line in raw.splitlines():
                    line = line.strip()
                    if line:
                        p = Path(line)
                        if p.exists() and p.is_file():
                            win.file_open_path(p)
                win.raise_()
                win.activateWindow()
            finally:
                _server_data.pop(sock, None)
                sock.deleteLater()

        sock.readyRead.connect(on_ready_read)
        sock.disconnected.connect(on_disconnected)

    server.newConnection.connect(on_new_connection)


def main() -> int:
    # Suppress qt.qpa.fonts warnings when Font dialog enumerates system fonts (e.g. 8514oem on Windows).
    # Must be set before QApplication is created.
    os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.fonts=false")

    if not getattr(sys, "frozen", False):
        try:
            os.chdir(Path(__file__).resolve().parent)
        except OSError:
            pass

    app = QApplication(sys.argv)
    apply_dark_mode(app)

    # Collect file paths from command line (e.g. "Open with MidnightEditor.exe")
    file_paths = [Path(arg) for arg in sys.argv[1:] if Path(arg).exists() and Path(arg).is_file()]

    # If another instance is already running, send it our file paths (or just bring it to front)
    if _try_send_to_existing_instance(file_paths):
        return 0

    win = MainWindow()
    win.resize(900, 650)
    win.show()

    _install_single_instance_server(app, win)

    for p in file_paths:
        win.file_open_path(p)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

