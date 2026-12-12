"""Orçamento: teto, reserva, confirmação, liberação e falha fechada."""

import pytest

from buyer.orcamento import (
    CompraNegada,
    Orcamento,
    TetoInvalido,
    ler_teto,
    unidades_para_usdc,
    usdc_para_unidades,
)

ECONOMICA, PONTUALIDADE, EXPRESSA = 10_000, 20_000, 30_000  # 0,01 / 0,02 / 0,03 USDC


def test_converte_usdc_em_unidades_e_volta():
    assert usdc_para_unidades("0.05") == 50_000
    assert unidades_para_usdc(50_000) == "0.05"
    assert unidades_para_usdc(0) == "0"


@pytest.mark.parametrize("valor", [None, "", "   ", "abc", "-0.01", "0.0000001", "NaN", "5"])
def test_teto_ausente_ou_invalido_falha_fechado(valor):
    with pytest.raises(TetoInvalido):
        ler_teto(valor)


def test_teto_valido():
    assert ler_teto("0.05") == 50_000
    assert ler_teto("0") == 0


def test_teto_005_permite_expressa_mais_pontualidade():
    orc = Orcamento(ler_teto("0.05"))
    r1 = orc.reservar(EXPRESSA)
    orc.confirmar(r1)
    r2 = orc.reservar(PONTUALIDADE)
    orc.confirmar(r2)

    s = orc.situacao()
    assert (s.gasto, s.reservado, s.disponivel) == (50_000, 0, 0)


def test_teto_003_bloqueia_a_pontualidade_depois_da_expressa():
    orc = Orcamento(ler_teto("0.03"))
    orc.confirmar(orc.reservar(EXPRESSA))

    with pytest.raises(CompraNegada, match="saldo insuficiente"):
        orc.reservar(PONTUALIDADE)
    assert orc.situacao().gasto == EXPRESSA  # nada a mais foi gasto


def test_reserva_pendente_conta_contra_o_teto():
    # Duas compras "ao mesmo tempo": a segunda não pode usar o valor já reservado.
    orc = Orcamento(ler_teto("0.03"))
    orc.reservar(PONTUALIDADE)  # ainda sem recibo
    with pytest.raises(CompraNegada):
        orc.reservar(PONTUALIDADE)
    assert orc.situacao().reservado == PONTUALIDADE


def test_liberar_devolve_o_valor_ao_disponivel():
    orc = Orcamento(ler_teto("0.03"))
    reserva = orc.reservar(EXPRESSA)
    orc.liberar(reserva)  # a liquidação falhou

    s = orc.situacao()
    assert (s.gasto, s.reservado, s.disponivel) == (0, 0, 30_000)


def test_teto_zero_desativa_compras():
    orc = Orcamento(ler_teto("0"))
    assert not orc.compras_ativas
    with pytest.raises(CompraNegada, match="desativadas"):
        orc.reservar(ECONOMICA)


@pytest.mark.parametrize("teto", [None, -1, 0.05, "50000", True])
def test_orcamento_recusa_teto_que_nao_e_inteiro_valido(teto):
    with pytest.raises(TetoInvalido):
        Orcamento(teto)


def test_teto_nao_pode_ser_alterado_depois_de_criado():
    orc = Orcamento(ler_teto("0.03"))
    with pytest.raises(AttributeError):
        orc.teto = 1_000_000
