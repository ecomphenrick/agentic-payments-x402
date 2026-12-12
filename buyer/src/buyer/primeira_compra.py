"""Primeira compra x402, etapa por etapa (o "por debaixo dos panos").

Uso (com o seller rodando em outro terminal):
    uv run python -m buyer.primeira_compra
"""

import argparse
import asyncio
import inspect
import os
from datetime import datetime
from decimal import Decimal

import boto3
import httpx
from x402 import x402Client
from x402.http import (
    decode_payment_required_header,
    decode_payment_response_header,
    encode_payment_signature_header,
)
from x402.mechanisms.evm.exact import register_exact_evm_client

from .carteira_kms import CarteiraKms

REDE = "eip155:84532"  # Base Sepolia
USDC = "0x036CbD53842c5426634e7929541eC2318f3dCF7e"  # USDC de teste na Base Sepolia
ROTAS = {
    "economica": ("POST", "/rede-economica/cotacoes", "cotacao-economica"),
    "expressa": ("POST", "/rede-expressa/cotacoes", "cotacao-expressa"),
    "pontualidade": ("GET", "/historico/pontualidade", "historico-pontualidade"),
}


def passo(etapa: str, texto: str) -> None:
    hora = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    print(f"{hora}  {etapa:<11} {texto}")


async def comprar(seller: str, rota: str, teto: Decimal) -> None:
    metodo, caminho, produto_id = ROTAS[rota]
    corpo = {"origem": "Salvador", "peso_kg": 10, "volume_m3": 0.05, "data_coleta": "2026-12-14"}
    json = corpo if metodo == "POST" else None

    async with httpx.AsyncClient(base_url=seller, timeout=60) as http:
        # 1. Ofertas grátis: o que o seller ANUNCIA (vamos comparar com o 402).
        ofertas = (await http.get("/ofertas")).json()
        anunciado = next(p for p in ofertas["produtos"] if p["id"] == produto_id)
        passo(
            "ofertas",
            f"{produto_id} anunciado a {anunciado['preco_usdc']} USDC, "
            f"pagar para {ofertas['pagar_para']}",
        )

        # 2. Pedido sem pagamento -> 402 com o "boleto".
        passo("pedido", f"{metodo} {caminho}")
        r = await http.request(metodo, caminho, json=json)
        if r.status_code != 402:
            raise SystemExit(f"esperava 402, veio {r.status_code}: {r.text}")
        boleto = decode_payment_required_header(r.headers["PAYMENT-REQUIRED"])
        oferta = boleto.accepts[0]
        valor = Decimal(oferta.amount) / 10**6
        passo("402", f"seller pediu {valor} USDC · rede {oferta.network} · para {oferta.pay_to}")

        # 3. Validações ANTES de assinar (amanhã vira o orçamento completo).
        checagens = {
            "rede": oferta.network == REDE,
            "ativo": oferta.asset.lower() == USDC.lower(),
            "destinatário": oferta.pay_to.lower() == ofertas["pagar_para"].lower(),
            "valor": valor == Decimal(anunciado["preco_usdc"]),
            "teto": valor <= teto,
        }
        passo("validação", "  ".join(f"{k} {'✔' if ok else '✘'}" for k, ok in checagens.items()))
        if not all(checagens.values()):
            passo("BLOQUEADO", "alguma validação falhou: nada foi assinado")
            return

        # 4. Assinatura no KMS (a chave nunca sai de lá).
        kms = boto3.Session(
            profile_name=os.environ.get("AWS_PROFILE", "desafio-1"), region_name="us-east-1"
        ).client("kms")
        carteira = CarteiraKms(
            kms, os.environ.get("KMS_KEY_ID", "alias/agentic-payments-x402-buyer")
        )
        cliente = register_exact_evm_client(x402Client(), carteira)
        autorizacao = cliente.create_payment_payload(boleto)
        if inspect.isawaitable(autorizacao):
            autorizacao = await autorizacao
        passo("assinatura", f"KMS assinou pela carteira {carteira.address}")

        # 5. Reenvio com a autorização -> o seller verifica e liquida pelo facilitador.
        passo("reenvio", "mesmo pedido + cabeçalho PAYMENT-SIGNATURE")
        r = await http.request(
            metodo,
            caminho,
            json=json,
            headers={"PAYMENT-SIGNATURE": encode_payment_signature_header(autorizacao)},
        )

        # 6. Recibo (PAYMENT-RESPONSE) e dado entregue.
        recibo_bruto = r.headers.get("PAYMENT-RESPONSE")
        recibo = decode_payment_response_header(recibo_bruto) if recibo_bruto else None
        if r.status_code != 200 or recibo is None or not recibo.success:
            razao = getattr(recibo, "error_reason", None)
            mensagem = getattr(recibo, "error_message", None)
            motivo = f"{razao} · {mensagem}"
            passo("FALHOU", f"status {r.status_code} · motivo {motivo} · corpo {r.text[:300]}")
            return
        passo("liquidação", f"tx {recibo.transaction}")
        passo("basescan", f"https://sepolia.basescan.org/tx/{recibo.transaction}")
        passo("dado", str(r.json()))


def main() -> None:
    args = argparse.ArgumentParser()
    args.add_argument("--seller", default="http://127.0.0.1:4021")
    args.add_argument("--rota", choices=ROTAS, default="economica")
    args.add_argument("--teto", default="0.05")
    a = args.parse_args()
    asyncio.run(comprar(a.seller, a.rota, Decimal(a.teto)))


if __name__ == "__main__":
    main()
