@echo off
chcp 65001 >nul
echo ==== 1/3 安装依赖 ====
pip install -r requirements.txt || goto :err
echo ==== 2/3 安装 Chromium ====
playwright install chromium || goto :err
echo ==== 3/3 打包 ====
pyinstaller -F -w -n 四叶草课程助手 auto.py || goto :err
echo.
echo 完成，产物在 dist\四叶草课程助手.exe
pause
exit /b 0
:err
echo.
echo 构建失败，请检查上面的报错。
pause
exit /b 1
