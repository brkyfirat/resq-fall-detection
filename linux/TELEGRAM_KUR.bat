@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === ResQ: Telegram kurulumu ===
set "KART=192.168.1.17"
set /p "KART=Kartin IP adresi (Enter = %KART%): "
echo.
echo [1/2] Dosyalar karta kopyalaniyor. Kartin sifresini girin (ekranda gorunmez).
scp resq_main.py telegram_kur.py arduino@%KART%:/home/arduino/
if errorlevel 1 goto hata
echo.
echo [2/2] Kurulum basliyor. Once kartin sifresi, sonra bot token'i sorulacak.
echo      Token'i yapistirmak icin pencereye SAG TIKLAYIN.
ssh -t arduino@%KART% "cp ~/resq/resq_main.py ~/resq/resq_main.py.yedek; mv ~/resq_main.py ~/telegram_kur.py ~/resq/ && python3 ~/resq/telegram_kur.py && echo Program yeniden baslatiliyor... && sudo systemctl restart resq && sleep 8 && systemctl --no-pager status resq | tail -n 12"
if errorlevel 1 goto hata
echo.
echo TAMAM. Simdi kumandadaki B tusuna basin: Telegram'a ACIL mesaji gelmeli.
pause
exit /b 0
:hata
echo.
echo HATA olustu. Bu pencerenin ekran goruntusunu gonderin.
pause
exit /b 1
