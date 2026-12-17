@echo off
title Reality & Romance RPG
echo Iniciando o jogo... Nao feche esta janela enquanto estiver jogando!
start "" cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:5000"
python app.py
pause