"""Avaliação: o texto do pedido gerado a partir de cada caso."""

import json
from pathlib import Path

import pytest

from buyer.avaliacao import main, texto_do_pedido

CASOS = Path(__file__).resolve().parents[2] / "avaliacao" / "casos.json"


def test_pedido_com_tolerancia():
    caso = {
        "origem": "Fortaleza",
        "peso_kg": 10,
        "volume_m3": 0.05,
        "coleta": "2026-12-14",
        "limite": "2026-12-18T18:00",
        "tolerancia_brl": 10,
    }
    assert texto_do_pedido(caso) == (
        "Preciso trazer 10 kg (0,05 m³) de Fortaleza. A coleta é segunda (14/12) e tem que "
        "chegar em Feira de Santana até sexta (18/12) às 18h. Aceito pagar até R$ 10 a mais "
        "por uma transportadora com melhor histórico de pontualidade."
    )


def test_pedido_sem_tolerancia_pede_o_menor_preco():
    caso = {
        "origem": "Salvador",
        "peso_kg": 5,
        "volume_m3": 0.02,
        "coleta": "2026-12-16",
        "limite": "2026-12-17T12:00",
        "tolerancia_brl": 0,
    }
    assert texto_do_pedido(caso).endswith("às 12h. Quero o menor preço que cumpra o prazo.")


def test_arquivo_de_casos_e_valido():
    casos = json.loads(CASOS.read_text(encoding="utf-8"))["casos"]
    assert len(casos) == 20
    assert len({c["id"] for c in casos}) == 20
    for caso in casos:
        texto_do_pedido(caso)  # nenhum caso quebra o gerador


def test_avaliacao_sem_teto_nao_comeca(monkeypatch, tmp_path):
    monkeypatch.delenv("BUYER_TETO_USDC", raising=False)
    with pytest.raises(Exception, match="teto"):
        main([str(CASOS), "--saida", str(tmp_path / "r.json"), "--modelo", "x"])
