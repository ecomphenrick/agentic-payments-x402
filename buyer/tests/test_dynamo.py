"""Orçamento e tarefas no DynamoDB (moto: nada sai da máquina)."""

import pytest
from aws_falsos import criar_tabela, mock_aws

from buyer.dynamo import OrcamentoDynamo, Tarefas
from buyer.orcamento import CompraNegada, Orcamento, ler_teto


@pytest.fixture
def tabela(monkeypatch):
    for k, v in {"AWS_ACCESS_KEY_ID": "teste", "AWS_SECRET_ACCESS_KEY": "teste",
                 "AWS_DEFAULT_REGION": "us-east-1"}.items():  # fmt: skip
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    with mock_aws():
        yield criar_tabela()


def orcamento(tabela, teto: str) -> Orcamento:
    tarefa_id = Tarefas(tabela).criar("usuario-1", "pedido", ler_teto(teto))
    return Orcamento(ler_teto(teto), tarefa_id, OrcamentoDynamo(tabela))


def test_teto_005_permite_expressa_mais_pontualidade(tabela):
    orc = orcamento(tabela, "0.05")
    orc.confirmar(orc.reservar(30_000))
    orc.confirmar(orc.reservar(20_000))
    s = orc.situacao()
    assert (s.gasto, s.reservado, s.disponivel) == (50_000, 0, 0)


def test_teto_003_bloqueia_a_segunda(tabela):
    orc = orcamento(tabela, "0.03")
    orc.confirmar(orc.reservar(30_000))
    with pytest.raises(CompraNegada):
        orc.reservar(20_000)
    assert orc.situacao().gasto == 30_000


def test_reserva_pendente_conta_e_liberar_devolve(tabela):
    orc = orcamento(tabela, "0.03")
    r = orc.reservar(20_000)
    with pytest.raises(CompraNegada):
        orc.reservar(20_000)  # a pendente já ocupa o saldo
    orc.liberar(r)
    orc.liberar(r)  # liberar de novo não faz nada
    s = orc.situacao()
    assert (s.gasto, s.reservado, s.disponivel) == (0, 0, 30_000)


def test_reservas_de_tarefas_diferentes_nao_se_misturam(tabela):
    a, b = orcamento(tabela, "0.03"), orcamento(tabela, "0.03")
    a.confirmar(a.reservar(30_000))
    b.reservar(30_000)  # o teto é por tarefa
    assert a.situacao().gasto == 30_000
    assert b.situacao().reservado == 30_000


def test_tarefa_so_inicia_uma_vez(tabela):
    tarefas = Tarefas(tabela)
    tid = tarefas.criar("usuario-1", "trazer 10 kg", 50_000)
    assert tarefas.meta(tid)["status"] == "pendente"
    assert tarefas.iniciar(tid) is True
    assert tarefas.iniciar(tid) is False  # retentativa da Lambda não roda de novo


def test_lista_so_as_tarefas_do_usuario(tabela):
    tarefas = Tarefas(tabela)
    tarefas.criar("usuario-1", "pedido A", 50_000)
    tarefas.criar("usuario-2", "pedido B", 50_000)
    lista = tarefas.do_usuario("usuario-1")
    assert [t["pedido"] for t in lista] == ["pedido A"]
