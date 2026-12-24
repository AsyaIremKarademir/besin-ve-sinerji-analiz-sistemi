from __future__ import annotations

import argparse
import os

import uvicorn

from besin_sinerji.api.access import load_access_key, network_address
from besin_sinerji.api.server import create_app
from besin_sinerji.config import load_settings

DEFAULT_PORT = 8000
MAX_CONNECTIONS = 40


def main() -> None:
    parser = argparse.ArgumentParser(description="Mobil uygulamanın bağlandığı API'yi başlatır.")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT") or DEFAULT_PORT))
    parser.add_argument("--local", action="store_true", help="Yalnızca bu bilgisayardan erişilsin")
    parser.add_argument("--public", action="store_true", help="İnternet sunucusu: her telefon kendi anahtarını alır")
    args = parser.parse_args()
    if args.public:
        host = "127.0.0.1" if args.local else "0.0.0.0"
        app = create_app(load_settings(), None, public=True)
        uvicorn.run(app, host=host, port=args.port, log_level="warning", limit_concurrency=MAX_CONNECTIONS)
        return
    host = "127.0.0.1" if args.local else "0.0.0.0"
    address = "127.0.0.1" if args.local else network_address()
    key = load_access_key()
    print(f"\nTelefona yazılacak adres : {address}:{args.port}")
    print(f"Bağlantı anahtarı        : {key}")
    print("Durdurmak için Ctrl+C\n", flush=True)
    uvicorn.run(create_app(load_settings(), key), host=host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
