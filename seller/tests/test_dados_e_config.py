"""Regras de negócio (dados fictícios) e validação da configuração."""

from datetime import date

import pytest

from seller.config import Config, ConfigInvalidaError
from seller.dados import cotar, peso_taxavel, pontualidade

QUINTA = date(2026, 12, 10)


def test_peso_taxavel_usa_o_maior_entre_real_e_cubado():
    assert peso_taxavel(10, 0.05) == 15  # 0,05 m³ x 300 = 15 kg > 10 kg reais
    assert peso_taxavel(20, 0.05) == 20  # aqui o peso real é maior


def test_cotacao_economica_de_sao_paulo():
    r = cotar("economica", "São Paulo", 10, 0.05, QUINTA)

    assert r["destino"] == "Feira de Santana"
    assert len(r["cotacoes"]) == 1  # a Rodo Recôncavo não atende São Paulo
    c = r["cotacoes"][0]
    assert c["transportadora"] == "TransSertão"
    assert c["preco_frete_brl"] == "78.45"  # 15 + 15 kg x 0,90 x (1 + 1850/500)
    assert c["prazo_dias_uteis"] == 6  # 1850/450 = 4,1 -> 5 dias + 1
    assert c["entrega_prevista"] == "2026-12-18"  # 6 dias úteis depois de quinta


def test_cotacao_expressa_traz_janela_e_hora():
    c = cotar("expressa", "São Paulo", 10, 0.05, QUINTA)["cotacoes"][0]

    assert c["transportadora"] == "Jato Log"
    assert c["preco_frete_brl"] == "216.25"  # 40 + 15 x 2,50 x 4,7
    assert c["janela_coleta"] == "2026-12-10 14:00-17:00"
    # Sai às 17h de quinta + 33 h = sábado 2h; fora do horário, entrega às 10h.
    assert c["entrega_prevista"] == "2026-12-12T10:00"


def test_cada_rede_so_cota_onde_atende():
    r = cotar("expressa", "Fortaleza", 5, 0.01, QUINTA)
    nomes = [c["transportadora"] for c in r["cotacoes"]]
    assert nomes == ["Expresso Princesa"]


def test_pontualidade_por_rota_com_amostra():
    r = pontualidade("Salvador")
    assert r["periodo"]
    assert {linha["rota"] for linha in r["pontualidade"]} == {"Salvador -> Feira de Santana"}
    assert all(linha["amostra_entregas"] > 0 for linha in r["pontualidade"])


@pytest.mark.parametrize("endereco", ["", "0x123", "1111111111111111111111111111111111111111"])
def test_config_recusa_endereco_invalido(endereco):
    with pytest.raises(ConfigInvalidaError):
        Config(pay_to=endereco)


def test_config_recusa_facilitador_sem_https():
    with pytest.raises(ConfigInvalidaError):
        Config(pay_to="0x" + "1" * 40, facilitador_url="http://x402.org/facilitator")


def test_config_le_do_ambiente(monkeypatch):
    monkeypatch.setenv("SELLER_PAY_TO", "0x" + "2" * 40)
    assert Config.do_ambiente().pay_to == "0x" + "2" * 40


def test_endereco_zero_e_recusado():
    import pytest

    from seller.config import Config, ConfigInvalidaError

    with pytest.raises(ConfigInvalidaError, match="endereço zero"):
        Config(pay_to="0x" + "0" * 40)
