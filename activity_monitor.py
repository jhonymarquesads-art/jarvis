
import win32gui
import time

def obter_janela_ativa():
    janela = win32gui.GetForegroundWindow()
    titulo = win32gui.GetWindowText(janela)

    return titulo

while True:
    atividade = obter_janela_ativa()

    print("Janela ativa:", atividade)

    time.sleep(5)
