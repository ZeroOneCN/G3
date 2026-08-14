@echo off
chcp 65001 >nul
REM ============================================================
REM  戴尔G3 G模式调用程式 - EXE打包脚本
REM  使用 PyInstaller 将 g_mode.py 编译为单一EXE文件
REM ============================================================

setlocal

echo ============================================================
echo   戴尔G3 G模式调用程式 - EXE打包
echo ============================================================
echo.

REM 检查Python是否可用
python --version >nul 2>&1
if errorlevel 1 (
    echo [错误] 未检测到Python，请先安装Python 3.8+ 并加入PATH。
    pause
    exit /b 1
)

REM 升级pip
echo [1/4] 升级 pip...
python -m pip install --upgrade pip

REM 安装依赖
echo.
echo [2/4] 安装依赖 (pyinstaller, WMI)...
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo [错误] 依赖安装失败，请检查网络或手动执行:
    echo        python -m pip install pyinstaller WMI
    pause
    exit /b 1
)

REM 清理旧构建
echo.
echo [3/4] 清理旧构建产物...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist g_mode.spec del /q g_mode.spec

REM PyInstaller 打包为单文件EXE（如需自定义图标，添加参数: --icon your.ico）
echo.
echo [4/4] 使用 PyInstaller 打包为单文件 EXE...
python -m PyInstaller ^
    --onefile ^
    --name g_mode ^
    --console ^
    --collect-all wmi ^
    --hidden-import wmi ^
    --hidden-import pywintypes ^
    --hidden-import win32com ^
    --hidden-import win32com.client ^
    --hidden-import pythoncom ^
    --clean ^
    --noconfirm ^
    g_mode.py

if errorlevel 1 (
    echo.
    echo [错误] 打包失败。可尝试简化命令:
    echo        python -m PyInstaller --onefile --name g_mode g_mode.py
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   打包成功！
echo   EXE 文件位于: dist\g_mode.exe
echo ============================================================
echo.
echo   使用方式:
echo     g_mode.exe            切换G模式（开<->关）
echo     g_mode.exe on         开启G模式
echo     g_mode.exe off        关闭G模式
echo     g_mode.exe status     查询当前状态
echo.
echo   注意: 首次运行会请求管理员权限(UAC)，请点击"是"
echo.
pause
endlocal
