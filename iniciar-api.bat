@echo off
rem Inicia somente a interface/API do EFD-Reinf neste computador.
rem Nao inicia o worker. Para encerrar: Ctrl+C ou fechar esta janela.
cd /d "%~dp0"
if not exist ".venv\Scripts\uvicorn.exe" (
  echo Ambiente virtual nao encontrado em "%~dp0.venv". Refaca a instalacao.
  pause
  exit /b 1
)
echo.
echo  EFD-Reinf - interface local (producao restrita)
echo  Abra no navegador: http://localhost:8000/login
echo  Mantenha esta janela aberta. Para encerrar: Ctrl+C.
echo.
".venv\Scripts\uvicorn.exe" reinf_service.main:app --host 127.0.0.1 --port 8000
echo.
echo O servico foi encerrado. Se a mensagem acima fala em porta em uso,
echo ja existe outra copia aberta na porta 8000.
pause
