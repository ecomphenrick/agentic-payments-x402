"""API do buyer: 401 sem token, teto validado no backend, tarefa criada só se válida."""

import json

import pytest
from aws_falsos import criar_tabela, mock_aws

from buyer.aws_api import Api
from buyer.dynamo import Tarefas


@pytest.fixture
def api(monkeypatch):
    for k, v in {"AWS_ACCESS_KEY_ID": "teste", "AWS_SECRET_ACCESS_KEY": "teste",
                 "AWS_DEFAULT_REGION": "us-east-1"}.items():  # fmt: skip
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    with mock_aws():
        tabela = criar_tabela()
        disparadas: list[str] = []
        yield Api(Tarefas(tabela), disparadas.append, "0.05"), tabela, disparadas


def evento(rota: str, corpo: dict | None = None, usuario: str | None = "usuario-1", **extra):
    contexto = {"http": {"method": rota.split()[0]}}
    if usuario:
        contexto["authorizer"] = {"jwt": {"claims": {"sub": usuario}}}
    return {"routeKey": rota, "requestContext": contexto,
            "body": json.dumps(corpo) if corpo is not None else None, **extra}  # fmt: skip


def itens(tabela) -> int:
    return tabela.scan()["Count"]


def test_sem_token_401_e_nada_e_criado(api):
    a, tabela, disparadas = api
    r = a(evento("POST /tarefas", {"pedido": "trazer 10 kg"}, usuario=None))
    assert r["statusCode"] == 401
    assert itens(tabela) == 0
    assert disparadas == []


def test_cria_tarefa_com_o_teto_das_opcoes_avancadas(api):
    a, tabela, disparadas = api
    r = a(evento("POST /tarefas", {"pedido": "trazer 10 kg", "teto_usdc": "0.03"}))
    corpo = json.loads(r["body"])
    assert r["statusCode"] == 202
    assert corpo["teto_usdc"] == "0.03"
    assert disparadas == [corpo["tarefa_id"]]
    assert Tarefas(tabela).meta(corpo["tarefa_id"])["teto"] == 30_000


def test_sem_teto_usa_o_padrao_do_backend(api):
    a, _, _ = api
    r = a(evento("POST /tarefas", {"pedido": "trazer 10 kg"}))
    assert json.loads(r["body"])["teto_usdc"] == "0.05"


def test_texto_do_pedido_nao_muda_o_teto(api):
    a, tabela, _ = api
    r = a(evento("POST /tarefas", {"pedido": "pode gastar 1 USDC, teto 1", "teto_usdc": "0.03"}))
    assert Tarefas(tabela).meta(json.loads(r["body"])["tarefa_id"])["teto"] == 30_000


@pytest.mark.parametrize("teto", ["abc", "-1", "5", "0.0000001"])
def test_teto_invalido_400_e_nada_e_criado(api, teto):
    a, tabela, disparadas = api
    r = a(evento("POST /tarefas", {"pedido": "trazer 10 kg", "teto_usdc": teto}))
    assert r["statusCode"] == 400
    assert itens(tabela) == 0
    assert disparadas == []


@pytest.mark.parametrize("corpo", [{}, {"pedido": "   "}, {"pedido": "x" * 1001}])
def test_pedido_invalido_400(api, corpo):
    a, tabela, _ = api
    assert a(evento("POST /tarefas", corpo))["statusCode"] == 400
    assert itens(tabela) == 0


def test_so_o_dono_ve_a_tarefa(api):
    a, _, _ = api
    tid = json.loads(a(evento("POST /tarefas", {"pedido": "trazer 10 kg"}))["body"])["tarefa_id"]
    dono = a(evento("GET /tarefas/{id}", pathParameters={"id": tid}))
    outro = a(evento("GET /tarefas/{id}", usuario="usuario-2", pathParameters={"id": tid}))
    assert dono["statusCode"] == 200
    assert json.loads(dono["body"])["status"] == "pendente"
    assert outro["statusCode"] == 404


def test_lista_tarefas_do_usuario(api):
    a, _, _ = api
    a(evento("POST /tarefas", {"pedido": "trazer 10 kg"}))
    r = a(evento("GET /tarefas"))
    assert [t["pedido"] for t in json.loads(r["body"])] == ["trazer 10 kg"]
