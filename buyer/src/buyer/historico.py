"""Histórico "por debaixo dos panos" de cada compra (autorizada, bloqueada ou falha).

Cada tentativa de compra vira um Registro com a lista de etapas pelas quais
passou. Ele é pensado para virar um item no DynamoDB e a tela "detalhes da
compra" no frontend, por isso `para_dict()` devolve só tipos simples (JSON).

Nunca entra no histórico: assinatura, cabeçalho PAYMENT-SIGNATURE, chave
privada ou credencial. Há uma trava que recusa campos com esses nomes.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

# Nomes de campo proibidos (comparação em minúsculas, por trecho).
_PROIBIDOS = ("signature", "assinatura_bruta", "private", "secret", "token", "credential")


class Status:
    EM_ANDAMENTO = "em_andamento"
    BLOQUEADA = "bloqueada"  # parou antes de assinar (validação ou orçamento)
    FALHOU = "falhou"  # assinou, mas a liquidação falhou (reserva liberada)
    CONCLUIDA = "concluida"  # recibo com sucesso (gasto confirmado)
    INCERTA = "incerta"  # autorização enviada, sem resposta clara: reserva mantida


def _agora() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


@dataclass
class Etapa:
    nome: str
    hora: str
    dados: dict


@dataclass
class Registro:
    tarefa_id: str
    produto_id: str
    rota: str
    compra_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    inicio: str = field(default_factory=_agora)
    status: str = Status.EM_ANDAMENTO
    valor_usdc: str | None = None
    transacao: str | None = None
    motivo: str | None = None
    etapas: list[Etapa] = field(default_factory=list)

    def para_dict(self) -> dict:
        return {
            "compra_id": self.compra_id,
            "tarefa_id": self.tarefa_id,
            "produto_id": self.produto_id,
            "rota": self.rota,
            "inicio": self.inicio,
            "status": self.status,
            "valor_usdc": self.valor_usdc,
            "transacao": self.transacao,
            "motivo": self.motivo,
            "etapas": [{"nome": e.nome, "hora": e.hora, **e.dados} for e in self.etapas],
        }


class ArmazenamentoHistorico(Protocol):
    def salvar(self, registro: Registro) -> None: ...


class HistoricoEmMemoria:
    def __init__(self) -> None:
        self.registros: dict[str, Registro] = {}

    def salvar(self, registro: Registro) -> None:
        self.registros[registro.compra_id] = registro

    def da_tarefa(self, tarefa_id: str) -> list[Registro]:
        return [r for r in self.registros.values() if r.tarefa_id == tarefa_id]


class Historico:
    """Anota etapas e salva o registro a cada mudança (se o processo cair, fica o rastro)."""

    def __init__(
        self,
        armazenamento: ArmazenamentoHistorico | None = None,
        ao_anotar: Callable[[Registro, Etapa], None] | None = None,
    ) -> None:
        self.armazenamento = armazenamento or HistoricoEmMemoria()
        self._ao_anotar = ao_anotar  # ex.: imprimir no terminal em tempo real

    def nova(self, tarefa_id: str, produto_id: str, rota: str) -> Registro:
        registro = Registro(tarefa_id=tarefa_id, produto_id=produto_id, rota=rota)
        self.armazenamento.salvar(registro)
        return registro

    def anotar(self, registro: Registro, etapa: str, **dados) -> None:
        for chave in dados:
            if any(p in chave.lower() for p in _PROIBIDOS):
                raise ValueError(f"campo proibido no histórico: {chave}")
        nova = Etapa(nome=etapa, hora=_agora(), dados=dados)
        registro.etapas.append(nova)
        self.armazenamento.salvar(registro)
        if self._ao_anotar:
            self._ao_anotar(registro, nova)

    def encerrar(self, registro: Registro, status: str, motivo: str | None = None) -> None:
        registro.status = status
        registro.motivo = motivo
        self.armazenamento.salvar(registro)


def imprimir_etapa(registro: Registro, etapa: Etapa) -> None:
    """Saída para o terminal (CLI)."""
    hora = etapa.hora[11:23]
    texto = " · ".join(f"{k} {v}" for k, v in etapa.dados.items())
    print(f"{hora}  {registro.produto_id:<22} {etapa.nome:<11} {texto}")
