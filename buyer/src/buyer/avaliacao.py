"""Roda o agente de verdade em vários envios simulados e salva as decisões.

    uv run python -m buyer.avaliacao ../avaliacao/casos.json --teto 0.05 \\
        --saida ~/evidencias/resultados-agente.json

Cada caso é uma tarefa nova, com orçamento próprio (teto por tarefa). Quem
calcula o KPI é o seller (`uv run python -m seller.kpi`), porque é ele quem
conhece o preço e o prazo "verdadeiros" de todas as transportadoras.

Custo: cada caso pode gastar até o teto em USDC de teste, mais centavos de
Bedrock e KMS na conta AWS.
"""

import argparse
import asyncio
import json
import os
from datetime import date, datetime
from pathlib import Path

from .historico import Historico
from .orcamento import Orcamento, ler_teto

_DIAS = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")


def _dia(d: date) -> str:
    return f"{_DIAS[d.weekday()]} ({d.strftime('%d/%m')})"


def texto_do_pedido(caso: dict) -> str:
    """Transforma um caso do JSON no pedido em português que vai para o agente."""
    coleta = date.fromisoformat(caso["coleta"])
    limite = datetime.fromisoformat(caso["limite"])
    volume = str(caso["volume_m3"]).replace(".", ",")
    texto = (
        f"Preciso trazer {caso['peso_kg']} kg ({volume} m³) de {caso['origem']}. "
        f"A coleta é {_dia(coleta)} e tem que chegar em Feira de Santana até "
        f"{_dia(limite.date())} às {limite.hour}h."
    )
    if caso.get("tolerancia_brl"):
        texto += (
            f" Aceito pagar até R$ {caso['tolerancia_brl']} a mais por uma transportadora"
            " com melhor histórico de pontualidade."
        )
    else:
        texto += " Quero o menor preço que cumpra o prazo."
    return texto


async def avaliar(casos: list[dict], teto: int, a: argparse.Namespace) -> list[dict]:
    import boto3
    import httpx

    from .agente import Agente
    from .carteira_kms import CarteiraKms
    from .pagador import AssinadorX402, Pagador

    sessao = boto3.Session(region_name=a.regiao)
    assinador = AssinadorX402(lambda: CarteiraKms(sessao.client("kms"), a.chave_kms))
    bedrock = sessao.client("bedrock-runtime")
    resultados = []
    async with httpx.AsyncClient(base_url=a.seller, timeout=60) as http:
        for caso in casos:
            pedido = texto_do_pedido(caso)
            pagador = Pagador(http, assinador, Orcamento(teto), Historico())
            r = await Agente(bedrock, a.modelo, pagador).executar(pedido)
            resultados.append(
                {
                    "id": caso["id"],
                    "pedido": pedido,
                    "decisao": r.decisao,
                    "gasto_usdc": r.gasto_usdc,
                    "teto_usdc": r.teto_usdc,
                    "compras": [
                        {
                            "produto": c.produto_id,
                            "status": c.status,
                            "valor_usdc": c.valor_usdc,
                            "transacao": c.transacao,
                        }
                        for c in r.compras
                    ],
                    "resposta": r.texto,
                }
            )
            escolha = r.decisao or {}
            print(
                f"{caso['id']}  {escolha.get('transportadora', '?'):<18} "
                f"{escolha.get('rede', '?'):<10} gasto {r.gasto_usdc} USDC"
            )
    return resultados


def main(argv: list[str] | None = None) -> int:
    from . import _saida_utf8

    _saida_utf8()
    p = argparse.ArgumentParser(prog="buyer.avaliacao")
    p.add_argument("casos", type=Path)
    p.add_argument("--teto", default=os.environ.get("BUYER_TETO_USDC"))
    p.add_argument("--saida", type=Path, required=True)
    p.add_argument("--apenas", help="ids separados por vírgula (ex.: c01,c05)")
    p.add_argument("--seller", default=os.environ.get("SELLER_URL", "http://127.0.0.1:4021"))
    p.add_argument("--modelo", default=os.environ.get("BEDROCK_MODEL_ID"))
    p.add_argument(
        "--chave-kms",
        default=os.environ.get("BUYER_KMS_KEY_ID", "alias/agentic-payments-x402-buyer"),
    )
    p.add_argument("--regiao", default=os.environ.get("AWS_REGION", "us-east-1"))
    a = p.parse_args(argv)

    teto = ler_teto(a.teto)  # sem teto válido: erro, nenhuma compra
    if not a.modelo:
        raise SystemExit("defina o modelo com --modelo ou BEDROCK_MODEL_ID")
    casos = json.loads(a.casos.read_text(encoding="utf-8"))["casos"]
    if a.apenas:
        ids = set(a.apenas.split(","))
        casos = [c for c in casos if c["id"] in ids]
    resultados = asyncio.run(avaliar(casos, teto, a))
    a.saida.parent.mkdir(parents=True, exist_ok=True)
    a.saida.write_text(json.dumps(resultados, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nsalvo em {a.saida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
