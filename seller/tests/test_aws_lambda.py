"""O mesmo app rodando atrás do API Gateway (evento HTTP API v2 -> Mangum)."""

import base64
import json

from seller.aws_lambda import criar_handler
from seller.config import Config

from .conftest import PAY_TO, FacilitadorFalso


def evento(metodo: str, caminho: str, corpo: dict | None = None, query: str = "") -> dict:
    return {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": caminho,
        "rawQueryString": query,
        "headers": {
            "host": "abc.execute-api.us-east-1.amazonaws.com",
            "content-type": "application/json",
        },
        "requestContext": {
            "http": {
                "method": metodo,
                "path": caminho,
                "protocol": "HTTP/1.1",
                "sourceIp": "1.2.3.4",
            },
            "domainName": "abc.execute-api.us-east-1.amazonaws.com",
            "stage": "$default",
        },
        "body": json.dumps(corpo) if corpo else None,
        "isBase64Encoded": False,
    }


def handler():
    return criar_handler(Config(pay_to=PAY_TO), facilitador=FacilitadorFalso())


def test_ofertas_gratis_pelo_api_gateway():
    r = handler()(evento("GET", "/ofertas"), None)
    assert r["statusCode"] == 200
    assert json.loads(r["body"])["pagar_para"] == PAY_TO


def test_rota_paga_responde_402_com_boleto_pelo_api_gateway():
    corpo = {"origem": "Salvador", "peso_kg": 10, "volume_m3": 0.05, "data_coleta": "2026-12-14"}
    r = handler()(evento("POST", "/rede-expressa/cotacoes", corpo), None)
    assert r["statusCode"] == 402
    cabecalhos = {k.lower(): v for k, v in r["headers"].items()}
    boleto = json.loads(base64.b64decode(cabecalhos["payment-required"]))
    assert boleto["accepts"][0]["amount"] == "30000"
    assert boleto["resource"]["url"].startswith("https://abc.execute-api")
