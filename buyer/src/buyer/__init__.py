"""CLI do buyer: uv run buyer "pedido" --teto 0.05

O teto vem da linha de comando (ou da variável BUYER_TETO_USDC), nunca do chat.
Sem teto válido o programa nem começa: falha fechada.
"""

import argparse
import asyncio
import os
import sys

from .historico import Historico, imprimir_etapa
from .orcamento import Orcamento, TetoInvalido, ler_teto

# Erros comuns -> dica do que fazer (nome da classe, para não importar boto3 cedo).
_ERROS_CONHECIDOS = {
    "AccessDeniedException": "Dica: modelo não liberado na conta; teste outro BEDROCK_MODEL_ID.",
    "ValidationException": "Dica: confira o id do modelo (BEDROCK_MODEL_ID) e a região.",
    "UnauthorizedSSOTokenError": "Dica: rode aws sso login --profile desafio-1.",
    "TokenRetrievalError": "Dica: rode aws sso login --profile desafio-1.",
    "NoCredentialsError": "Dica: defina AWS_PROFILE=desafio-1 e faça o login SSO.",
    "ConnectError": "Dica: o seller está rodando? Confira --seller ou SELLER_URL.",
}


def _argumentos(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="buyer", description="Agente de frete com teto de gasto.")
    p.add_argument("pedido", help='ex.: "Preciso trazer 10 kg de Salvador até sexta"')
    p.add_argument(
        "--teto",
        default=os.environ.get("BUYER_TETO_USDC"),
        help="teto de gasto da tarefa em USDC de teste (ex.: 0.05; 0 desativa compras)",
    )
    p.add_argument("--seller", default=os.environ.get("SELLER_URL", "http://127.0.0.1:4021"))
    p.add_argument("--modelo", default=os.environ.get("BEDROCK_MODEL_ID"))
    p.add_argument(
        "--chave-kms",
        default=os.environ.get("BUYER_KMS_KEY_ID", "alias/agentic-payments-x402-buyer"),
    )
    p.add_argument("--regiao", default=os.environ.get("AWS_REGION", "us-east-1"))
    p.add_argument("--silencioso", action="store_true", help="não mostra as etapas das compras")
    return p.parse_args(argv)


async def _rodar(a: argparse.Namespace, teto: int) -> int:
    # Imports pesados só aqui: --help e erros de configuração respondem na hora.
    import boto3
    import httpx

    from .agente import Agente
    from .carteira_kms import CarteiraKms
    from .pagador import AssinadorX402, Pagador

    sessao = boto3.Session(region_name=a.regiao)  # perfil vem de AWS_PROFILE
    assinador = AssinadorX402(lambda: CarteiraKms(sessao.client("kms"), a.chave_kms))
    historico = Historico(ao_anotar=None if a.silencioso else imprimir_etapa)
    async with httpx.AsyncClient(base_url=a.seller, timeout=60) as http:
        pagador = Pagador(http, assinador, Orcamento(teto), historico)
        agente = Agente(sessao.client("bedrock-runtime"), a.modelo, pagador)
        resposta = await agente.executar(a.pedido)

    print("\n" + resposta.texto)
    print(
        f"\nTotal gasto: {resposta.gasto_usdc} USDC de teste (teto {resposta.teto_usdc}, "
        "definido fora do chat)"
    )
    for c in resposta.compras:
        extra = f" · tx {c.transacao}" if c.transacao else f" · {c.motivo}" if c.motivo else ""
        print(f"  - {c.produto_id}: {c.status} ({c.valor_usdc or '?'} USDC){extra}")
    return 0


def _saida_utf8() -> None:
    """No Windows, com `| tee`, o Python escreve em cp1252 e quebra em "→" ou "✓"."""
    for fluxo in (sys.stdout, sys.stderr):
        reconfigurar = getattr(fluxo, "reconfigure", None)
        if reconfigurar:
            reconfigurar(encoding="utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    _saida_utf8()
    a = _argumentos(argv)
    try:
        teto = ler_teto(a.teto)
    except TetoInvalido as erro:
        print(f"erro: {erro}. Use --teto 0.05 (ou BUYER_TETO_USDC).", file=sys.stderr)
        return 2
    if not a.modelo:
        print("erro: defina o modelo com --modelo ou BEDROCK_MODEL_ID.", file=sys.stderr)
        return 2
    try:
        return asyncio.run(_rodar(a, teto))
    except Exception as erro:  # erro de AWS/rede: mensagem curta, sem traceback
        nome = type(erro).__name__
        if nome not in _ERROS_CONHECIDOS:
            raise
        print(f"erro ({nome}): {erro}\n{_ERROS_CONHECIDOS[nome]}", file=sys.stderr)
        return 1
