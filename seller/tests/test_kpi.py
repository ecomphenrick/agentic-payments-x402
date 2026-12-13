"""KPI: custo por envio no prazo, nas três estratégias."""

from seller.kpi import calcular, escolha_do_agente, opcoes, sempre_expressa, sempre_mais_barata

# Salvador, coleta segunda, até terça 12h: só a expressa chega a tempo.
APERTADO = {
    "id": "x1", "origem": "Salvador", "peso_kg": 10, "volume_m3": 0.05,
    "coleta": "2026-12-14", "limite": "2026-12-15T12:00",
}  # fmt: skip
# Mesmo envio com prazo folgado: a econômica atende.
FOLGADO = {**APERTADO, "id": "x2", "limite": "2026-12-18T18:00"}


def test_mais_barata_atrasa_no_prazo_apertado():
    o = sempre_mais_barata(opcoes(APERTADO))
    assert (o.transportadora, str(o.preco), o.no_prazo) == ("TransSertão", "31.47", False)


def test_expressa_atende_mas_custa_mais():
    o = sempre_expressa(opcoes(FOLGADO))
    assert (o.transportadora, str(o.preco), o.no_prazo) == ("Jato Log", "85.75", True)


def test_escolha_do_agente_pelo_nome():
    o = escolha_do_agente(opcoes(APERTADO), {"transportadora": "jato log", "rede": "expressa"})
    assert o.transportadora == "Jato Log"
    assert escolha_do_agente(opcoes(APERTADO), None) is None
    assert escolha_do_agente(opcoes(APERTADO), {"transportadora": "nenhuma"}) is None


def test_resumo_calcula_o_kpi_por_envio_no_prazo():
    resultados = [
        {"id": "x1", "decisao": {"transportadora": "Jato Log"}, "gasto_usdc": "0.03"},
        {"id": "x2", "decisao": {"transportadora": "TransSertão"}, "gasto_usdc": "0.01"},
    ]
    texto = calcular([APERTADO, FOLGADO], resultados)
    # mais barata: 31.47 + 31.47 = 62.94 para 1 envio no prazo
    assert "| Sempre a mais barata | 1/2 | 62.94 | 62.94 |" in texto
    # expressa: 85.75 x 2 = 171.50 para 2 no prazo
    assert "| Sempre expressa | 2/2 | 171.50 | 85.75 |" in texto
    # agente: 85.75 + 31.47 = 117.22 para 2 no prazo
    assert "| Agente | 2/2 | 117.22 | 58.61 |" in texto
    assert "0.04 USDC de teste" in texto


def test_sem_resultados_do_agente_ele_nao_envia():
    texto = calcular([APERTADO], [])
    assert "| Agente | 0/1 | 0 | — |" in texto
