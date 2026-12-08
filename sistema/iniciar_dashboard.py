"""
Liga o servidor do dashboard e abre o navegador.

    python iniciar_dashboard.py

Para desligar: Ctrl + C no terminal.
"""
import sys
import threading
import webbrowser
from pathlib import Path

import uvicorn

PORTA = 8000

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    tem_front = (Path(__file__).resolve().parent / "frontend").exists()
    endereco = f"http://127.0.0.1:{PORTA}/" + ("" if tem_front else "docs")
    threading.Timer(1.5, lambda: webbrowser.open(endereco)).start()
    print(f"Dashboard em {endereco}  (Ctrl + C para desligar)")
    uvicorn.run("api.main:app", host="127.0.0.1", port=PORTA)
