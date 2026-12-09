"""O porteiro x402: sem pagamento, nada de dado pago."""

import pytest
from x402.http import decode_payment_required_header

from seller.catalogo import PRODUTOS

from .conftest import PAY_TO

USDC_BASE_SEPOLIA = "0x036CbD53842c5426634e7929541eC2318f3dCF7e"
CORPO = {"origem": "São Paulo", "peso_kg": 10, "volume_m3": 0.05, "data_coleta": "2026-12-10"}

# (método, caminho, valor esperado em unidades de USDC: 6 casas, então 0,01 = 10000)
ROTAS_PAGAS = [
    ("POST", "/rede-economica/cotacoes", "10000"),
    ("POST", "/rede-expressa/cotacoes", "30000"),
    ("GET", "/historico/pontualidade", "20000"),
]


def _chamar(cliente, metodo, caminho, **kwargs):
    return cliente.request(metodo, caminho, json=CORPO if metodo == "POST" else None, **kwargs)


@pytest.mark.parametrize(("metodo", "caminho", "valor"), ROTAS_PAGAS)
def test_rota_paga_sem_pagamento_responde_402(cliente, metodo, caminho, valor):
    resposta = _chamar(cliente, metodo, caminho)

    assert resposta.status_code == 402
    # O dado pago NÃO pode vazar no corpo do 402.
    assert "preco_frete_brl" not in resposta.text
    assert "no_prazo_pct" not in resposta.text


@pytest.mark.parametrize(("metodo", "caminho", "valor"), ROTAS_PAGAS)
def test_402_traz_as_instrucoes_de_pagamento_certas(cliente, metodo, caminho, valor):
    resposta = _chamar(cliente, metodo, caminho)

    # As instruções vêm no cabeçalho PAYMENT-REQUIRED (base64 de um JSON).
    instrucoes = decode_payment_required_header(resposta.headers["PAYMENT-REQUIRED"])
    oferta = instrucoes.accepts[0]

    assert oferta.scheme == "exact"
    assert oferta.network == "eip155:84532"  # Base Sepolia, nunca a Mainnet
    assert oferta.asset.lower() == USDC_BASE_SEPOLIA.lower()  # USDC de teste
    assert oferta.pay_to.lower() == PAY_TO.lower()  # o destinatário configurado
    assert oferta.amount == valor  # o preço exato da rota


def test_pagamento_falso_nao_libera_o_dado(cliente, facilitador):
    resposta = _chamar(
        cliente,
        "POST",
        "/rede-expressa/cotacoes",
        headers={"PAYMENT-SIGNATURE": "isso-nao-e-um-pagamento"},
    )

    assert resposta.status_code == 402
    assert "preco_frete_brl" not in resposta.text
    assert "settle" not in facilitador.chamadas  # nada foi liquidado


def test_todas_as_rotas_do_catalogo_estao_protegidas():
    # Se alguém adicionar um produto no catálogo e esquecer o teste, este falha.
    assert {p.rota for p in PRODUTOS} == {f"{m} {c}" for m, c, _ in ROTAS_PAGAS}
