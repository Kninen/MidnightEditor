@echo off
echo.
echo ================================================
echo   Building MidnightEditor.exe
echo ================================================
echo.

:: Install requirements
python -c "import PySide6" 2>nul || (
    echo Installing packages...
    pip install -r requirements.txt
)

:: Install PyInstaller if missing
python -c "import PyInstaller" 2>nul || (
    echo Installing PyInstaller...
    pip install pyinstaller
)

:: Optional: install formatters so they are bundled into the exe (Format ^> Tidy)
:: autopep8 is used first when frozen (pure Python); black uses mypyc and fails in PyInstaller.
echo Installing optional formatters for exe (jsbeautifier, black, autopep8)...
pip install jsbeautifier black autopep8

:: Clean old builds
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

:: Build using spec (icon512.png = Windows icon, icon.png = bundled for app)
pyinstaller MidnightEditor.spec

echo.
echo SUCCESS!
echo Your app is in: dist\MidnightEditor.exe
echo.
echo To open files with the exe: double-click a file after associating
echo it with MidnightEditor (Right-click file - Open with - Choose another app
echo - Browse to dist\MidnightEditor.exe - Always use this app).
echo Or use Associate_with_MidnightEditor.reg (edit the exe path first).
echo.
pause
