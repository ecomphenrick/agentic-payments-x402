"""Dados FICTÍCIOS de logística (o desafio pede dados fictícios).

Contexto: uma loja de Feira de Santana (BA) compra mercadorias de fornecedores
em outras cidades e precisa escolher como trazê-las. Toda cotação é
"cidade do fornecedor -> Feira de Santana".

Tudo é determinístico: a mesma pergunta sempre dá a mesma resposta,
o que deixa os testes e a demonstração reproduzíveis.
"""

import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

DESTINO = "Feira de Santana"

Cidade = Literal["Salvador", "Recife", "Fortaleza", "Belo Horizonte", "São Paulo"]
Rede = Literal["economica", "expressa"]

# Distância rodoviária aproximada até Feira de Santana (fictícia, mas realista).
DISTANCIA_KM: dict[str, int] = {
    "Salvador": 110,
    "Recife": 730,
    "Fortaleza": 1050,
    "Belo Horizonte": 1300,
    "São Paulo": 1850,
}

# Cubagem: caixa grande e leve paga pelo espaço que ocupa no caminhão.
# Padrão rodoviário: 1 m³ equivale a 300 kg.
KG_POR_M3 = 300


@dataclass(frozen=True)
class Transportadora:
    nome: str
    rede: Rede
    taxa_fixa: Decimal  # R$
    tarifa_kg: Decimal  # R$ por kg taxável, antes do fator de distância
    cobertura: tuple[str, ...]  # cidades de onde ela traz carga
    km_por_dia: int = 0  # econômica: quanto anda por dia útil
    horas_base: int = 0  # expressa: tempo fixo de manuseio
    km_por_hora: int = 0  # expressa: velocidade média


TRANSPORTADORAS: tuple[Transportadora, ...] = (
    Transportadora(
        "TransSertão",
        "economica",
        Decimal("15.00"),
        Decimal("0.90"),
        ("Salvador", "Recife", "Fortaleza", "Belo Horizonte", "São Paulo"),
        km_por_dia=450,
    ),
    Transportadora(
        "Rodo Recôncavo",
        "economica",
        Decimal("12.00"),
        Decimal("1.10"),
        ("Salvador", "Recife", "Fortaleza"),
        km_por_dia=350,
    ),
    Transportadora(
        "Jato Log",
        "expressa",
        Decimal("40.00"),
        Decimal("2.50"),
        ("Salvador", "Recife", "Belo Horizonte", "São Paulo"),
        horas_base=6,
        km_por_hora=70,
    ),
    Transportadora(
        "Expresso Princesa",
        "expressa",
        Decimal("30.00"),
        Decimal("3.20"),
        ("Salvador", "Recife", "Fortaleza"),
        horas_base=10,
        km_por_hora=60,
    ),
)


def peso_taxavel(peso_kg: float, volume_m3: float) -> Decimal:
    """O maior entre o peso real e o peso cubado."""
    return max(Decimal(str(peso_kg)), Decimal(str(volume_m3)) * KG_POR_M3)


def _preco(t: Transportadora, origem: str, kg: Decimal) -> str:
    fator_distancia = 1 + Decimal(DISTANCIA_KM[origem]) / 500
    preco = t.taxa_fixa + kg * t.tarifa_kg * fator_distancia
    return str(preco.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _somar_dias_uteis(dia: date, dias: int) -> date:
    while dias > 0:
        dia += timedelta(days=1)
        if dia.weekday() < 5:  # 0 = segunda ... 4 = sexta
            dias -= 1
    return dia


def _entrega_expressa(t: Transportadora, origem: str, coleta: date) -> datetime:
    """Sai no fim da janela de coleta (17h); entregas só entre 8h e 18h."""
    horas = t.horas_base + math.ceil(DISTANCIA_KM[origem] / t.km_por_hora)
    chegada = datetime.combine(coleta, time(17)) + timedelta(hours=horas)
    if chegada.hour < 8:
        return chegada.replace(hour=10, minute=0)
    if chegada.hour >= 18:
        return (chegada + timedelta(days=1)).replace(hour=10, minute=0)
    return chegada


def cotar(rede: Rede, origem: str, peso_kg: float, volume_m3: float, coleta: date) -> dict:
    kg = peso_taxavel(peso_kg, volume_m3)
    cotacoes = []
    for t in TRANSPORTADORAS:
        if t.rede != rede or origem not in t.cobertura:
            continue
        cotacao = {"transportadora": t.nome, "preco_frete_brl": _preco(t, origem, kg)}
        if rede == "economica":
            prazo = math.ceil(DISTANCIA_KM[origem] / t.km_por_dia) + 1
            cotacao["prazo_dias_uteis"] = prazo
            cotacao["entrega_prevista"] = _somar_dias_uteis(coleta, prazo).isoformat()
        else:
            cotacao["janela_coleta"] = f"{coleta.isoformat()} 14:00-17:00"
            cotacao["entrega_prevista"] = _entrega_expressa(t, origem, coleta).isoformat(
                timespec="minutes"
            )
        cotacoes.append(cotacao)
    return {
        "origem": origem,
        "destino": DESTINO,
        "peso_taxavel_kg": str(kg),
        "cotacoes": cotacoes,
    }


def cobertura(rede: Rede) -> list[str]:
    cidades = {c for t in TRANSPORTADORAS if t.rede == rede for c in t.cobertura}
    return sorted(cidades)


# (transportadora, origem) -> (% de entregas no prazo, tamanho da amostra)
_PONTUALIDADE: dict[tuple[str, str], tuple[float, int]] = {
    ("TransSertão", "Salvador"): (91.0, 320),
    ("TransSertão", "Recife"): (84.0, 140),
    ("TransSertão", "Fortaleza"): (80.0, 95),
    ("TransSertão", "Belo Horizonte"): (78.0, 110),
    ("TransSertão", "São Paulo"): (74.0, 260),
    ("Rodo Recôncavo", "Salvador"): (95.0, 410),
    ("Rodo Recôncavo", "Recife"): (88.0, 120),
    ("Rodo Recôncavo", "Fortaleza"): (86.0, 70),
    ("Jato Log", "Salvador"): (98.0, 150),
    ("Jato Log", "Recife"): (96.0, 90),
    ("Jato Log", "Belo Horizonte"): (94.0, 80),
    ("Jato Log", "São Paulo"): (93.0, 210),
    ("Expresso Princesa", "Salvador"): (97.0, 180),
    ("Expresso Princesa", "Recife"): (89.0, 60),
    ("Expresso Princesa", "Fortaleza"): (85.0, 40),
}
PERIODO_PONTUALIDADE = "2026-09-01 a 2026-11-30"


def pontualidade(origem: str | None = None) -> dict:
    linhas = [
        {
            "transportadora": nome,
            "rota": f"{cidade} -> {DESTINO}",
            "no_prazo_pct": pct,
            "amostra_entregas": amostra,
        }
        for (nome, cidade), (pct, amostra) in _PONTUALIDADE.items()
        if origem is None or cidade == origem
    ]
    return {"periodo": PERIODO_PONTUALIDADE, "pontualidade": linhas}


# O que é dado de graça em /ofertas: faixas, sem preço nem prazo exatos.
# É o suficiente para perguntas simples (cenário 3: gasto zero).
RESUMO_GRATIS = {
    "economica": {"prazo_tipico_dias_uteis": "2 a 6", "frete_a_partir_de_brl": "12.00"},
    "expressa": {"prazo_tipico_horas": "24 a 48", "frete_a_partir_de_brl": "30.00"},
}
