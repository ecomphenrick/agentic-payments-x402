"""Worker: roda o agente de uma tarefa e grava resultado, orçamento e histórico."""

import json

import httpx
import pytest
from aws_falsos import criar_tabela, mock_aws
from test_agente import BedrockFalso, usar
from test_pagador import CORPO, AssinadorFalso, SellerFalso

from buyer.aws_worker import executar
from buyer.dynamo import Tarefas
from buyer.orcamento import ler_teto

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def tabela(monkeypatch):
    for k, v in {"AWS_ACCESS_KEY_ID": "teste", "AWS_SECRET_ACCESS_KEY": "teste",
                 "AWS_DEFAULT_REGION": "us-east-1"}.items():  # fmt: skip
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    with mock_aws():
        yield criar_tabela()


ROTEIRO = [
    [usar("cotar_expressa", **CORPO)],
    [usar("ver_pontualidade", origem="Salvador")],
    [usar("registrar_decisao", transportadora="Jato Log", rede="expressa")],
    "Jato Log.",
]


async def rodar(tabela, teto: str, roteiro: list, seller=None):
    tarefas = Tarefas(tabela)
    tid = tarefas.criar("usuario-1", "Salvador até terça 12h", ler_teto(teto))
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(seller or SellerFalso()), base_url="http://seller"
    )
    resultado = await executar(tid, tabela, http, AssinadorFalso(), BedrockFalso(roteiro), "m")
    return tid, resultado, tarefas.detalhes(tid)


async def test_tarefa_concluida_grava_resposta_gasto_e_compras(tabela):
    tid, resultado, d = await rodar(tabela, "0.05", ROTEIRO)
    assert resultado == "concluida"
    assert d["status"] == "concluida"
    assert d["gasto_usdc"] == "0.05"
    assert d["orcamento"] == {"gasto": 50_000, "comprometido": 50_000}
    assert json.loads(d["decisao"])["transportadora"] == "Jato Log"
    assert [c["status"] for c in d["compras"]] == ["concluida", "concluida"]
    assert d["compras"][0]["transacao"].startswith("0x")


async def test_teto_003_compra_bloqueada_fica_no_historico(tabela):
    _, _, d = await rodar(tabela, "0.03", ROTEIRO)
    assert d["gasto_usdc"] == "0.03"
    assert [c["status"] for c in d["compras"]] == ["concluida", "bloqueada"]
    bloqueada = d["compras"][1]
    assert "orçamento" in bloqueada["motivo"]
    assert "assinatura" not in [e["nome"] for e in bloqueada["etapas"]]


async def test_retentativa_nao_executa_de_novo(tabela):
    tid, _, _ = await rodar(tabela, "0.05", ROTEIRO)
    http = httpx.AsyncClient(transport=httpx.MockTransport(SellerFalso()), base_url="http://s")
    bedrock = BedrockFalso(ROTEIRO)
    assert await executar(tid, tabela, http, AssinadorFalso(), bedrock, "m") == "ignorada"
    assert bedrock.chamadas == []


async def test_erro_no_agente_marca_a_tarefa_como_erro(tabela):
    class BedrockQuebrado:
        def converse(self, **_):
            raise RuntimeError("Bedrock fora")

    tarefas = Tarefas(tabela)
    tid = tarefas.criar("usuario-1", "pedido", ler_teto("0.05"))
    http = httpx.AsyncClient(transport=httpx.MockTransport(SellerFalso()), base_url="http://s")
    assert await executar(tid, tabela, http, AssinadorFalso(), BedrockQuebrado(), "m") == "erro"
    assert tarefas.meta(tid)["erro"] == "RuntimeError"
