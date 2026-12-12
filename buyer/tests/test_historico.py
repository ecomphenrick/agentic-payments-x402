"""Histórico: registra cada etapa, sem segredos, pronto para virar JSON."""

import json

import pytest

from buyer.historico import Historico, HistoricoEmMemoria, Status


def test_registra_etapas_e_encerra():
    armazenamento = HistoricoEmMemoria()
    historico = Historico(armazenamento)
    registro = historico.nova("tarefa-1", "cotacao-expressa", "POST /rede-expressa/cotacoes")
    historico.anotar(registro, "402", valor_usdc="0.03")
    historico.encerrar(registro, Status.BLOQUEADA, "orçamento")

    salvo = armazenamento.da_tarefa("tarefa-1")[0].para_dict()
    assert salvo["status"] == "bloqueada"
    assert salvo["motivo"] == "orçamento"
    assert [e["nome"] for e in salvo["etapas"]] == ["402"]
    json.dumps(salvo)  # serializável (DynamoDB / frontend)


@pytest.mark.parametrize("campo", ["payment_signature", "private_key", "aws_secret", "token"])
def test_recusa_campos_com_segredo(campo):
    historico = Historico()
    registro = historico.nova("t", "p", "GET /x")
    with pytest.raises(ValueError, match="proibido"):
        historico.anotar(registro, "assinatura", **{campo: "x"})


def test_chama_o_observador_a_cada_etapa():
    vistas = []
    historico = Historico(ao_anotar=lambda r, e: vistas.append(e.nome))
    registro = historico.nova("t", "p", "GET /x")
    historico.anotar(registro, "pedido")
    historico.anotar(registro, "402")
    assert vistas == ["pedido", "402"]
