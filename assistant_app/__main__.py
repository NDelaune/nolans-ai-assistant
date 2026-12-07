import os
import socket
import threading
import webbrowser

import uvicorn


class LocalServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        if self.started and os.getenv("NOLAN_NO_BROWSER") != "1":
            threading.Thread(target=webbrowser.open, args=(self.url,), daemon=True).start()


def main():
    port = int(os.getenv("NOLAN_PORT", "8765"))
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind(("127.0.0.1", port))
        except OSError as exc:
            raise SystemExit(f"Local port {port} is busy. Close the other instance or set NOLAN_PORT.") from exc
        server = LocalServer(uvicorn.Config("assistant_app.server:app", host="127.0.0.1", port=port,
                                          access_log=False, timeout_graceful_shutdown=4))
        server.url = f"http://127.0.0.1:{port}/"
        print("Nolan's AI Assistant: " + server.url, flush=True)
        server.run(sockets=[listener])


if __name__ == "__main__":
    main()
