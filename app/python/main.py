# ResQ - App Lab tarafi
# Bu App sadece MCU sketch'ini (sketch/sketch.ino) yuklemek ve calistirmak icin var.
# Goruntu isleme App Lab konteynerinde DEGIL, kartta ~/resq/resq_main.py ile calisir
# (MoveNet kutuphanesi App Lab'in Python 3.13 ortaminda calismiyor).
from arduino.app_utils import App

print("ResQ MCU uygulamasi calisiyor. Ana program: ~/resq/resq_main.py")
App.run()
