"""Entrada do seller na AWS Lambda (atrás do API Gateway HTTP API).

O Mangum traduz o evento do API Gateway para ASGI, então o mesmo FastAPI (com o
middleware x402) roda igual na máquina e na Lambda. O app é criado uma vez por
contêiner (fora do handler) para reaproveitar entre chamadas.
"""

import logging

from mangum import Mangum

from .app import criar_app
from .config import Config

logging.getLogger().setLevel(logging.INFO)


def _com_raw_path(app):
    """O Mangum deixa scope["raw_path"] vazio; o middleware x402 precisa dele."""

    async def asgi(scope, receive, send):
        if scope.get("type") == "http" and not scope.get("raw_path"):
            scope = {**scope, "raw_path": scope["path"].encode()}
        await app(scope, receive, send)

    return asgi


def criar_handler(config: Config | None = None, facilitador=None) -> Mangum:
    app = criar_app(config or Config.do_ambiente(), facilitador=facilitador)
    return Mangum(_com_raw_path(app), lifespan="auto")


_handler: Mangum | None = None


def handler(evento, contexto):
    global _handler
    if _handler is None:  # criado na primeira chamada (variáveis já disponíveis)
        _handler = criar_handler()
    return _handler(evento, contexto)
