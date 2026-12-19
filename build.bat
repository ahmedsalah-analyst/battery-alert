@echo off
echo Installing PyInstaller...
pip install pyinstaller --quiet

echo.
echo Building Battery Alert.exe ...
rem everything (ui folder, pywebview backend, excludes) lives in the spec file
pyinstaller --noconfirm "Battery Alert.spec"

echo.
if exist "dist\Battery Alert.exe" (
    echo SUCCESS - dist\Battery Alert.exe
) else (
    echo FAILED - check the output above
)
pause
