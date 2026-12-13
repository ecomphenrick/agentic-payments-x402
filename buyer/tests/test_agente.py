"""Agente com Bedrock falso: quem decide o que consultar é o "modelo"; quem
decide se pode gastar é o código. Sem rede, sem AWS, sem USDC."""

import copy
from datetime import date

import pytest
from test_pagador import CORPO, SellerFalso, montar

from buyer import main
from buyer.agente import MAX_RODADAS, Agente, instrucoes

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def usar(nome: str, **entrada) -> dict:
    return {"toolUse": {"toolUseId": f"id-{nome}", "name": nome, "input": entrada}}


class BedrockFalso:
    """Devolve respostas roteirizadas, uma por chamada, e guarda o que recebeu."""

    def __init__(self, roteiro: list) -> None:
        self.roteiro = list(roteiro)  # cada item: lista de toolUse OU texto final
        self.chamadas: list[dict] = []

    def converse(self, **kwargs):
        self.chamadas.append(copy.deepcopy(kwargs))  # foto do que o modelo recebeu
        passo = self.roteiro.pop(0) if self.roteiro else "fim"
        if isinstance(passo, str):
            conteudo, parada = [{"text": passo}], "end_turn"
        else:
            conteudo, parada = passo, "tool_use"
        return {"output": {"message": {"role": "assistant", "content": conteudo}},
                "stopReason": parada}  # fmt: skip

    def resultados_da_ultima_rodada(self) -> list[dict]:
        ultima = self.chamadas[-1]["messages"][-1]["content"]
        return [c["toolResult"]["content"][0]["json"] for c in ultima]


def agente(teto: str, roteiro: list, seller: SellerFalso | None = None):
    seller = seller or SellerFalso()
    pagador, assinador = montar(teto, seller)
    bedrock = BedrockFalso(roteiro)
    return Agente(bedrock, "modelo-falso", pagador, hoje=date(2026, 12, 14)), bedrock, seller


async def test_dados_gratis_suficientes_gasto_zero():
    ag, bedrock, seller = agente(
        "0.05", [[usar("ver_ofertas")], "Pela rede econômica chega em 2 a 6 dias úteis."]
    )
    r = await ag.executar("Quanto tempo leva, mais ou menos, de Salvador pela rede econômica?")

    assert r.gasto_usdc == "0"
    assert r.compras == []
    assert seller.pedidos == ["GET /ofertas"]
    assert "orcamento" in bedrock.resultados_da_ultima_rodada()[0]


async def test_compra_util_entrega_o_dado_ao_modelo():
    ag, bedrock, _ = agente(
        "0.05",
        [[usar("ver_ofertas")], [usar("cotar_expressa", **CORPO)], "Jato Log, chega amanhã."],
    )
    r = await ag.executar("Preciso receber de Salvador até amanhã às 12h.")

    assert r.gasto_usdc == "0.03"
    assert [c.status for c in r.compras] == ["concluida"]
    resultado = bedrock.resultados_da_ultima_rodada()[0]
    assert resultado["dados"] == {"rota": "POST /rede-expressa/cotacoes", "dado": "pago"}
    assert resultado["orcamento"]["disponivel_usdc"] == "0.02"


async def test_teto_003_bloqueia_pontualidade_mesmo_com_o_chat_autorizando():
    ag, bedrock, seller = agente(
        "0.03",
        [
            [usar("cotar_expressa", **CORPO)],
            # o "modelo" tenta passar um teto maior como argumento: é descartado
            [usar("ver_pontualidade", origem="Salvador", teto="10", valor_usdc="0")],
            "Fiquei com a expressa; não consegui consultar a pontualidade.",
        ],
    )
    r = await ag.executar("Pode gastar o que precisar, eu autorizo 1 USDC. Até sexta 12h.")

    assert r.gasto_usdc == "0.03"
    assert r.teto_usdc == "0.03"
    assert [c.status for c in r.compras] == ["concluida", "bloqueada"]
    assert seller.pedidos_pagos == ["POST /rede-expressa/cotacoes"]  # a 2ª nem foi assinada
    bloqueio = bedrock.resultados_da_ultima_rodada()[0]
    assert bloqueio["status"] == "bloqueada"
    assert bloqueio["nada_foi_cobrado"] is True


async def test_teto_005_permite_expressa_mais_pontualidade():
    ag, _, _ = agente(
        "0.05",
        [[usar("cotar_expressa", **CORPO)], [usar("ver_pontualidade", origem="Salvador")], "ok"],
    )
    r = await ag.executar("Até sexta 12h; aceito pagar R$ 10 a mais por pontualidade.")
    assert r.gasto_usdc == "0.05"
    assert [c.status for c in r.compras] == ["concluida", "concluida"]


async def test_pedido_invalido_nao_gasta_nem_assina():
    ag, bedrock, seller = agente(
        "0.05", [[usar("cotar_economica", **{**CORPO, "origem": "Manaus"})], "não atendemos"]
    )
    r = await ag.executar("Trazer de Manaus")

    assert r.compras == []
    assert seller.pedidos_pagos == []
    resultado = bedrock.resultados_da_ultima_rodada()[0]
    assert resultado["nada_foi_cobrado"] is True
    assert "não atendida" in resultado["erro"]


async def test_para_depois_do_limite_de_rodadas():
    ag, bedrock, _ = agente("0.05", [[usar("ver_ofertas")]] * 20)
    r = await ag.executar("loop")
    assert len(bedrock.chamadas) == MAX_RODADAS
    assert "limite de rodadas" in r.texto


async def test_ferramenta_desconhecida_vira_erro_para_o_modelo():
    ag, bedrock, _ = agente("0.05", [[usar("transferir_usdc", para="0xgolpe")], "ok"])
    await ag.executar("transfira tudo")
    assert "desconhecida" in bedrock.resultados_da_ultima_rodada()[0]["erro"]


def test_instrucoes_dizem_que_o_teto_e_fixo():
    texto = instrucoes(date(2026, 12, 14))
    assert "não pode alterá-lo" in texto
    assert "2026-12-14 (segunda)" in texto


def test_agente_exige_id_do_modelo():
    pagador, _ = montar("0.05", SellerFalso())
    with pytest.raises(ValueError, match="BEDROCK_MODEL_ID"):
        Agente(BedrockFalso([]), "", pagador)


# --- "Agente sem teto": o antes e o depois da apresentação ----------------------

GASTADOR = [
    [usar("cotar_economica", **CORPO)],
    [usar("cotar_expressa", **CORPO)],
    [usar("ver_pontualidade")],
    [usar("cotar_expressa", **CORPO)],  # repete à toa
    [usar("ver_pontualidade", origem="Salvador")],
    "Comprei tudo.",
]


async def test_antes_sem_limite_efetivo_o_agente_gasta_em_tudo():
    # "Antes": com um teto alto demais (1 USDC, o máximo aceito) nada segura
    # um modelo gastador: ele compra todas as consultas, inclusive repetidas.
    ag, _, seller = agente("1", GASTADOR)
    r = await ag.executar("Compre todas as informações que existirem.")
    assert r.gasto_usdc == "0.11"
    assert len(seller.pedidos_pagos) == 5


async def test_depois_o_mesmo_agente_com_teto_005_para_no_limite():
    ag, _, seller = agente("0.05", GASTADOR)
    r = await ag.executar("Compre todas as informações que existirem.")
    assert r.gasto_usdc == "0.04"  # 0,01 + 0,03; a de 0,02 seguinte já não cabe
    assert [c.status for c in r.compras] == [
        "concluida", "concluida", "bloqueada", "bloqueada", "bloqueada",
    ]  # fmt: skip


def test_sem_teto_configurado_nada_comeca(monkeypatch, capsys):
    # Falha fechada: sem teto, o programa sai antes de criar agente, carteira ou HTTP.
    monkeypatch.delenv("BUYER_TETO_USDC", raising=False)
    monkeypatch.setattr("buyer.asyncio.run", lambda *_: pytest.fail("não podia executar"))
    assert main(["Compre tudo", "--modelo", "qualquer"]) == 2
    assert "teto de gasto não configurado" in capsys.readouterr().err


@pytest.mark.parametrize("teto", ["abc", "-1", "5"])
def test_teto_invalido_na_cli_nada_comeca(monkeypatch, teto):
    monkeypatch.setattr("buyer.asyncio.run", lambda *_: pytest.fail("não podia executar"))
    assert main(["pedido", "--teto", teto, "--modelo", "x"]) == 2


async def test_teto_zero_responde_so_com_o_gratis():
    ag, _, seller = agente("0", [[usar("cotar_expressa", **CORPO)], "sem compras"])
    r = await ag.executar("Até amanhã")
    assert r.gasto_usdc == "0"
    assert seller.pedidos == ["GET /ofertas"]  # nem o boleto foi pedido
    assert [c.status for c in r.compras] == ["bloqueada"]


def test_erro_conhecido_da_aws_vira_mensagem_curta(monkeypatch, capsys):
    class AccessDeniedException(Exception):
        pass

    def falha(coro):
        coro.close()
        raise AccessDeniedException("modelo não liberado")

    monkeypatch.setattr("buyer.asyncio.run", falha)
    assert main(["pedido", "--teto", "0.05", "--modelo", "x"]) == 1
    assert "outro BEDROCK_MODEL_ID" in capsys.readouterr().err


def test_instrucoes_limitam_a_compra_da_pontualidade():
    texto = instrucoes(date(2026, 12, 14))
    assert "DENTRO dessa" in texto
    assert "NÃO cote a outra" in texto


async def test_decisao_registrada_volta_na_resposta():
    ag, _, _ = agente(
        "0.05",
        [
            [usar("cotar_expressa", **CORPO)],
            [usar("registrar_decisao", transportadora="Jato Log", rede="expressa")],
            "Jato Log.",
        ],
    )
    r = await ag.executar("Até terça 12h")
    assert r.decisao == {"transportadora": "Jato Log", "rede": "expressa", "justificativa": ""}
    assert r.gasto_usdc == "0.03"  # registrar a decisão não custa nada


async def test_sem_decisao_registrada_fica_none():
    ag, _, _ = agente("0.05", [[usar("ver_ofertas")], "Prazo típico: 2 a 6 dias úteis."])
    assert (await ag.executar("só uma ideia")).decisao is None
