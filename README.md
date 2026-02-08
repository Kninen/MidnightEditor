# Midnight Editor v1.0

A lightweight, dark-theme code and text editor built with Python and PySide6/Qt. Inspired by the original Win32 Notepad-style editors, with syntax highlighting, a folder sidebar, code minimap, and formatting for HTML, JSON, Python, JavaScript, and CSS.

**Creator:** Kaninen

---

## Features

### File

- **New** (Ctrl+N) — New document
- **Open** (Ctrl+O) — Open file(s)
- **Open Folder** — Browse and open files from a folder in the sidebar
- **Close Folder** — Hide the folder sidebar
- **Save** (Ctrl+S) / **Save As** (Ctrl+Shift+S)
- **Close tab** (Ctrl+W) / **Close all** (Ctrl+Shift+W)
- **Recent files** — Up to 10 recent files (submenu under File)
- **Print** (Ctrl+P)
- **Exit**

### Edit

- **Undo** (Ctrl+Z) / **Redo** (Ctrl+Y)
- **Cut** (Ctrl+X) / **Copy** (Ctrl+C) / **Paste** (Ctrl+V) / **Select All** (Ctrl+A)
- **Find** (Ctrl+F) / **Find Next** (F3) / **Find Previous** (Shift+F3) / **Replace** (Ctrl+H)
- **Go to Line** (Ctrl+G)
- **Duplicate line** (Ctrl+D)
- **Delete line** (Ctrl+Shift+K)
- **Indent** (Ctrl+]) / **Unindent** (Ctrl+[)
- **Toggle comment** (Ctrl+/) — Line or block comment by file type
- **Move line up** (Alt+Up) / **Move line down** (Alt+Down)
- **Convert case** — Upper / Lower / Title (selection)
- **Trim trailing whitespace**

### Format

- **Word wrap** — Toggle word wrap
- **Font** — Choose font family, size, bold, italic
- **Tidy** — Format/beautify document or selection for:
  - **HTML** — Pretty-print tags and attributes
  - **JSON** — Indented JSON
  - **Python** — Black or autopep8 (optional: `pip install black` or `autopep8`)
  - **JavaScript/TypeScript** — jsbeautifier (optional: `pip install jsbeautifier` or use npx)
  - **CSS** — Unminify/beautify
- **Unminify** — Beautify minified CSS (selection or whole document)
- **Minify** — Minify CSS (selection or whole document)

### View

- **Zoom In** (Ctrl++) / **Zoom Out** (Ctrl+-) / **Zoom Reset** (Ctrl+0)
- **Line numbers** — Show/hide and customize colors
- **Editor colors** — Current line indicator, document background, minimap colors
- **Tab size** — 1–16 spaces
- **Insert spaces** — Use spaces instead of Tab character
- **Show whitespace** — Visible spaces/tabs
- **Minimap** — Code minimap in the margin
- **Transparency** — Window opacity (30–255)

### Encoding & Line Endings

- **Encoding:** UTF-8, UTF-8 with BOM, UTF-16 LE, UTF-16 BE, ANSI (cp1252)  
  Encoding is detected on open and can be changed before save.
- **Line endings:** Windows (CRLF), Unix (LF), Classic Mac (CR)  
  Detected on open; applied on save.

### Other

- **Multi-tab** — Multiple documents in one window
- **Folder sidebar** — Tree view of an opened folder; click files to open
- **Syntax highlighting** — For HTML, Python, CSS, JavaScript, JSON, TypeScript/TSX, Markdown, XML, and more (see supported extensions below)
- **External file change detection** — Prompts to reload if the file was modified on disk (e.g. by another app)
- **Large file handling** — Warning at 5 MB, hard limit at 50 MB for opening
- **Portable mode** — Set `MIDNIGHT_EDITOR_PORTABLE=1` or create a `.midnight-editor-portable` file next to the app; settings are stored in `.midnight-editor/` next to the executable
- **Settings** — Persisted in `settings.json` (font, colors, tab size, recent files, encoding, line endings, etc.)

---

## Supported File Types

Open and edit: `.txt`, `.log`, `.md`, `.ini`, `.json`, `.html`, `.htm`, `.xhtml`, `.css`, `.js`, `.ts`, `.tsx`, `.php`, `.xml`, `.yml`, `.yaml`, `.sql`, `.sh`, `.c`, `.h`, `.cpp`, `.hpp`, `.py`, `.rc`, `.cmake`, `.cfg`, `.conf`, `.bat`, `.spec`, `.reg`, `.ps1`, `.psm1`, `.psd1`, `.ps1xml`, `.pssc`, `.psrc`, `.cdxml`.

Syntax highlighting is applied for HTML, Python, CSS, JavaScript, JSON, TypeScript/TSX, Markdown, XML, and related extensions.

---

## Requirements

- **Python 3** (e.g. 3.9+)
- **PySide6** ≥ 6.5.0

Optional (for **Format → Tidy**):

- **Python:** `pip install black` or `pip install autopep8`
- **JavaScript/TypeScript:** `pip install jsbeautifier` or use `npx js-beautify`

---

## Installation & Run

### From source

```bash
git clone <repo-url>
cd MidnightEditor
pip install -r requirements.txt
python notepad.py
```

### Windows executable

```powershell
# From Command Prompt: build_exe.bat
# From PowerShell you must use the current-directory prefix:
.\build_exe.bat
```

The executable is created in `dist\MidnightEditor.exe`. If the build fails with **PermissionError** (e.g. writing `struct.pyc`), close any running MidnightEditor.exe, delete the `build` folder, then run `.\build_exe.bat` again.

**Opening files by double-click (Windows):** Run MidnightEditor.exe, then use **File → Register for file types**. The app registers itself with Windows (no .reg file). Then go to **Settings → Apps → Default apps → Choose default apps by file type**, pick .txt (or another type), and select **Midnight Editor**. If registration fails or the app does not appear in the list, try **right‑click MidnightEditor.exe → Run as administrator**, then run **File → Register for file types** again. On Windows 11, custom/portable exes are not trusted by default; code‑signing the exe (e.g. with SignTool) reduces SmartScreen warnings and can help associations stick.

### Linux (Debian/Ubuntu/Mint) .deb

```bash
sudo apt install dpkg-dev debhelper
./build_deb.sh
sudo dpkg -i ../midnight-editor_1.0-1_all.deb
# Fix deps if needed: sudo apt install -f
```

Run from menu (e.g. Accessories/Development) or: `midnight-editor`

---

## Project Layout

| Item | Description |
|------|-------------|
| `notepad.py` | Main application |
| `requirements.txt` | Python dependencies (PySide6; optional formatters) |
| `MidnightEditor.spec` | PyInstaller spec for Windows build |
| `build_exe.bat` | Build Windows exe |
| `build_deb.sh` | Build .deb package |
| `debian/` | Debian packaging (changelog, control, desktop, etc.) |
| `icon.png` / `icon512.png` | Application icons |
| `Associate_with_MidnightEditor.reg` | Optional Windows file associations (edit exe path first) |
| `sample/` | Sample files for testing syntax highlighting |

---

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for the full text.
