"""
Punto de entrada principal para Evo AI Desktop Assistant.
Inicia por defecto la aplicación Web Local (configuración centralizada en `config.json`).
"""

import argparse
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from evo import config


def main():
    parser = argparse.ArgumentParser(description=config.APP_TITLE)
    parser.add_argument(
        "--desktop",
        action="store_true",
        help="Iniciar en modo ventana CustomTkinter en lugar de la interfaz Web local",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=config.SERVER_PORT,
        help=f"Puerto para el servidor Web local (default {config.SERVER_PORT})",
    )
    parser.add_argument(
        "--host",
        type=str,
        default=config.SERVER_HOST,
        help=f"Host para el servidor Web (default {config.SERVER_HOST})",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="No abrir automáticamente el navegador",
    )
    parser.add_argument(
        "--tray",
        action="store_true",
        help="Añadir icono persistente de Evo en la bandeja del sistema de Windows (System Tray)",
    )
    args = parser.parse_args()

    if args.desktop:
        from evo.gui import run_gui
        run_gui()
    else:
        if args.tray:
            try:
                import os
                from evo.tray import start_windows_tray
                tray_url = f"http://127.0.0.1:{args.port}"
                start_windows_tray(url=tray_url, on_exit=lambda: os._exit(0))
            except Exception as e:
                print(f"[Tray] Aviso iniciando bandeja de Windows: {e}")
        from web.server import launch_web_server
        auto_open = False if args.no_browser else config.AUTO_OPEN_BROWSER
        launch_web_server(host=args.host, port=args.port, auto_open=auto_open)


if __name__ == "__main__":
    main()
