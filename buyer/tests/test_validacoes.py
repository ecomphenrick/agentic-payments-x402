"""Validações antes de assinar: cada uma, sozinha, bloqueia a compra."""

from dataclasses import replace
from types import SimpleNamespace

import pytest

from buyer.validacoes import REDE, USDC, Anuncio, aprovado, validar

PAGAR_PARA = "0x1111111111111111111111111111111111111111"
OFERTAS = {
    "pagar_para": PAGAR_PARA,
    "produtos": [
        {"id": "cotacao-expressa", "rota": "POST /rede-expressa/cotacoes", "preco_usdc": "0.03"}
    ],
}
ANUNCIO = Anuncio.de_ofertas(OFERTAS, "cotacao-expressa")


def boleto(**mudancas):
    base = {
        "scheme": "exact",
        "network": REDE,
        "asset": USDC,
        "pay_to": PAGAR_PARA,
        "amount": "30000",
    }
    return SimpleNamespace(**{**base, **mudancas})


def test_anuncio_vem_de_ofertas():
    assert ANUNCIO.preco == 30_000
    assert ANUNCIO.pagar_para == PAGAR_PARA


def test_anuncio_de_produto_inexistente_falha():
    with pytest.raises(KeyError):
        Anuncio.de_ofertas(OFERTAS, "nao-existe")


def test_boleto_correto_passa():
    checagens = validar(boleto(), ANUNCIO, disponivel=50_000)
    assert aprovado(checagens)


def test_endereco_em_minusculas_ainda_e_o_mesmo():
    assert aprovado(validar(boleto(asset=USDC.lower()), ANUNCIO, disponivel=50_000))


@pytest.mark.parametrize(
    ("mudanca", "checagem"),
    [
        ({"scheme": "upto"}, "esquema"),
        ({"network": "eip155:8453"}, "rede"),  # Base Mainnet: dinheiro de verdade
        ({"asset": "0x" + "2" * 40}, "ativo"),
        ({"pay_to": "0x" + "3" * 40}, "destinatário"),
        ({"amount": "30001"}, "valor"),
        ({"amount": "lixo"}, "valor"),
    ],
)
def test_cada_divergencia_bloqueia(mudanca, checagem):
    checagens = validar(boleto(**mudanca), ANUNCIO, disponivel=50_000)
    assert not aprovado(checagens)
    assert [c.nome for c in checagens if not c.ok][0] == checagem


def test_sem_saldo_no_orcamento_bloqueia():
    checagens = validar(boleto(), ANUNCIO, disponivel=20_000)
    assert [c.nome for c in checagens if not c.ok] == ["orçamento"]


def test_preco_mudou_depois_do_anuncio_bloqueia():
    anuncio_antigo = replace(ANUNCIO, preco=10_000)
    checagens = validar(boleto(), anuncio_antigo, disponivel=50_000)
    assert [c.nome for c in checagens if not c.ok] == ["valor"]
