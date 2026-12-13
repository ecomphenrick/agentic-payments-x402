"""KPI da trilha Logística: custo médio do frete por envio que atende ao prazo.

    uv run python -m seller.kpi ../avaliacao/casos.json ~/evidencias/resultados-agente.json

Compara, nos MESMOS casos, três estratégias de escolha da transportadora:
- "sempre a mais barata" (TransSertão, econômica, sem olhar prazo);
- "sempre expressa" (a expressa mais barata, para não arriscar o prazo);
- o agente (a decisão que ele registrou; o arquivo vem de `buyer.avaliacao`).

O seller é quem conhece a "verdade" (preço e chegada de todas as opções), então
o cálculo mora aqui. Hipótese: na rede econômica a entrega acontece até as 18h
do dia previsto; na expressa vale a hora prevista.

KPI = gasto total com frete / número de envios que chegaram no prazo.
Um envio atrasado entra no gasto, mas não conta como entrega no prazo.
"""

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path

from .dados import cotar

FIM_DO_DIA = time(18)


@dataclass(frozen=True)
class Opcao:
    transportadora: str
    rede: str
    preco: Decimal
    chegada: datetime
    no_prazo: bool


def opcoes(caso: dict) -> list[Opcao]:
    coleta = date.fromisoformat(caso["coleta"])
    limite = datetime.fromisoformat(caso["limite"])
    resultado = []
    for rede in ("economica", "expressa"):
        for c in cotar(rede, caso["origem"], caso["peso_kg"], caso["volume_m3"], coleta)[
            "cotacoes"
        ]:
            if rede == "economica":
                chegada = datetime.combine(date.fromisoformat(c["entrega_prevista"]), FIM_DO_DIA)
            else:
                chegada = datetime.fromisoformat(c["entrega_prevista"])
            resultado.append(
                Opcao(
                    c["transportadora"], rede, Decimal(c["preco_frete_brl"]), chegada,
                    chegada <= limite,
                )
            )  # fmt: skip
    return resultado


def sempre_mais_barata(ops: list[Opcao]) -> Opcao | None:
    return next((o for o in ops if o.transportadora == "TransSertão"), None)


def sempre_expressa(ops: list[Opcao]) -> Opcao | None:
    expressas = [o for o in ops if o.rede == "expressa"]
    return min(expressas, key=lambda o: o.preco) if expressas else None


def escolha_do_agente(ops: list[Opcao], decisao: dict | None) -> Opcao | None:
    if not decisao:
        return None
    nome = decisao.get("transportadora", "").strip().lower()
    return next((o for o in ops if o.transportadora.lower() == nome), None)


@dataclass
class Placar:
    gasto: Decimal = Decimal(0)
    no_prazo: int = 0
    enviados: int = 0

    def somar(self, o: Opcao | None) -> None:
        if o is None:  # não enviou (ex.: agente disse que nada atende)
            return
        self.enviados += 1
        self.gasto += o.preco
        self.no_prazo += o.no_prazo

    @property
    def kpi(self) -> Decimal | None:
        if not self.no_prazo:
            return None
        return (self.gasto / self.no_prazo).quantize(Decimal("0.01"))


def _fmt(o: Opcao | None) -> str:
    if o is None:
        return "não enviou"
    marca = "no prazo" if o.no_prazo else "ATRASA"
    return f"{o.transportadora} ({o.rede}) R$ {o.preco} {marca}"


def calcular(casos: list[dict], resultados: list[dict]) -> str:
    por_id = {r["id"]: r for r in resultados}
    placares = {"Sempre a mais barata": Placar(), "Sempre expressa": Placar(), "Agente": Placar()}
    consultas = Decimal(0)
    linhas = [
        "| Caso | Origem | Sempre a mais barata | Sempre expressa | Agente | Consultas (USDC) |",
        "|---|---|---|---|---|---:|",
    ]
    for caso in casos:
        ops = opcoes(caso)
        r = por_id.get(caso["id"], {})
        escolhas = {
            "Sempre a mais barata": sempre_mais_barata(ops),
            "Sempre expressa": sempre_expressa(ops),
            "Agente": escolha_do_agente(ops, r.get("decisao")),
        }
        for nome, o in escolhas.items():
            placares[nome].somar(o)
        gasto = Decimal(r.get("gasto_usdc", "0"))
        consultas += gasto
        linhas.append(
            f"| {caso['id']} | {caso['origem']} | "
            + " | ".join(_fmt(o) for o in escolhas.values())
            + f" | {gasto} |"
        )
    n = len(casos)
    linhas += [
        "",
        f"Resumo ({n} casos):",
        "",
        "| Estratégia | Envios no prazo | Gasto com frete (R$) | KPI: R$ por envio no prazo |",
        "|---|---:|---:|---:|",
    ]
    for nome, p in placares.items():
        linhas.append(f"| {nome} | {p.no_prazo}/{n} | {p.gasto} | {p.kpi or '—'} |")
    linhas += [
        "",
        f"Gasto do agente com consultas x402: {consultas} USDC de teste "
        f"(média {(consultas / n).quantize(Decimal('0.0001'))} por caso).",
    ]
    return "\n".join(linhas)


def main(argv: list[str] | None = None) -> int:
    # No Windows, com `| tee`, a saída sairia em cp1252 e os acentos virariam "□".
    reconfigurar = getattr(sys.stdout, "reconfigure", None)
    if reconfigurar:
        reconfigurar(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(prog="seller.kpi")
    p.add_argument("casos", type=Path)
    p.add_argument("resultados", type=Path, nargs="?", help="saída de buyer.avaliacao")
    a = p.parse_args(argv)
    casos = json.loads(a.casos.read_text(encoding="utf-8"))["casos"]
    resultados = json.loads(a.resultados.read_text(encoding="utf-8")) if a.resultados else []
    print(calcular(casos, resultados))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
