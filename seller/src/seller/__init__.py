"""Seller x402: dados de logística vendidos por consulta."""

import logging


def main() -> None:
    """Roda o seller na sua máquina: `uv run seller` (precisa de SELLER_PAY_TO)."""
    import uvicorn

    from .app import criar_app
    from .config import Config

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    # 127.0.0.1: só a sua máquina acessa (nada exposto na rede local).
    uvicorn.run(criar_app(Config.do_ambiente()), host="127.0.0.1", port=4021)
