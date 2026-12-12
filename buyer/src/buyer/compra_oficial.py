"""Compra pelo cliente automático do SDK x402 (sem o nosso fluxo manual)."""

import asyncio
import inspect
import os

import boto3
from x402 import x402Client
from x402.http import decode_payment_response_header
from x402.http.clients import httpx as x402_httpx
from x402.mechanisms.evm.exact import register_exact_evm_client

from .carteira_kms import CarteiraKms

CORPO = {"origem": "Salvador", "peso_kg": 10, "volume_m3": 0.05, "data_coleta": "2026-12-14"}


async def main() -> None:
    print("x402HttpxClient", inspect.signature(x402_httpx.x402HttpxClient))
    kms = boto3.Session(
        profile_name=os.environ.get("AWS_PROFILE", "desafio-1"), region_name="us-east-1"
    ).client("kms")
    carteira = CarteiraKms(kms, "alias/agentic-payments-x402-buyer")
    cliente = register_exact_evm_client(x402Client(), carteira)

    async with x402_httpx.x402HttpxClient(cliente, timeout=60) as http:
        r = await http.post("http://127.0.0.1:4021/rede-economica/cotacoes", json=CORPO)
        print("status:", r.status_code)
        recibo = r.headers.get("PAYMENT-RESPONSE")
        if recibo:
            print("recibo:", decode_payment_response_header(recibo))
        print("corpo:", r.text[:500])


asyncio.run(main())
