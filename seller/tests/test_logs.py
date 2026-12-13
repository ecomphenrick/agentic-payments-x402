"""Logs do seller: a venda só é registrada depois da liquidação."""

import logging
from types import SimpleNamespace

from seller.app import registrar_falha_liquidacao, registrar_liquidacao

REQUISITOS = SimpleNamespace(amount="30000", pay_to="0x" + "1" * 40)


def test_venda_so_e_confirmada_com_liquidacao_bem_sucedida(caplog):
    caplog.set_level(logging.INFO, logger="seller")
    resultado = SimpleNamespace(success=True, transaction="0xabc", error_reason=None)
    registrar_liquidacao(SimpleNamespace(result=resultado, requirements=REQUISITOS))
    assert "venda confirmada valor=30000" in caplog.text
    assert "tx=0xabc" in caplog.text


def test_liquidacao_recusada_nao_vira_venda(caplog):
    caplog.set_level(logging.INFO, logger="seller")
    resultado = SimpleNamespace(success=False, transaction="", error_reason="motivo_x")
    registrar_liquidacao(SimpleNamespace(result=resultado, requirements=REQUISITOS))
    assert "venda confirmada" not in caplog.text
    assert "motivo_x" in caplog.text


def test_falha_do_facilitador_e_registrada_sem_detalhes_sensiveis(caplog):
    caplog.set_level(logging.INFO, logger="seller")
    registrar_falha_liquidacao(SimpleNamespace(error=RuntimeError("payload secreto")))
    assert "liquidação falhou erro=RuntimeError" in caplog.text
    assert "payload secreto" not in caplog.text


def test_rota_paga_nao_registra_venda_antes_da_liquidacao(cliente, caplog):
    caplog.set_level(logging.INFO, logger="seller")
    corpo = {"origem": "Salvador", "peso_kg": 10, "volume_m3": 0.05, "data_coleta": "2026-12-14"}
    cliente.post("/rede-economica/cotacoes", json=corpo)  # sem pagamento: 402
    assert "venda" not in caplog.text
