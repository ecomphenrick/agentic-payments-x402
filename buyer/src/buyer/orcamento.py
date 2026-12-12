"""Orçamento por tarefa: o teto de gasto que o agente NÃO consegue mudar.

Regras (do enunciado do desafio):
- O teto vem só do backend (linha de comando, variável de ambiente ou, na AWS,
  a configuração da tarefa). Nunca do chat nem dos argumentos do modelo.
- Disponível = teto - gastos confirmados - reservas pendentes.
- Reservar ANTES de assinar; confirmar quando o recibo diz que deu certo;
  liberar se algo falhar (assim um pagamento que não aconteceu não "come" o teto).
- Teto ausente ou inválido -> falha fechada (nenhuma compra). Teto 0 -> compras desativadas.

Todos os valores são inteiros em "unidades" de USDC (6 casas decimais):
0,01 USDC = 10_000 unidades. Inteiro não tem erro de arredondamento; é o mesmo
formato que o x402 usa no campo `amount`.
"""

import threading
import uuid
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Protocol

CASAS_USDC = 6
UNIDADES_POR_USDC = 10**CASAS_USDC
TETO_MAXIMO_USDC = Decimal("1")  # trava extra: ninguém configura um teto absurdo por engano


class TetoInvalido(ValueError):
    """O teto não foi configurado ou não é um número válido: nenhuma compra."""


class CompraNegada(Exception):
    """A reserva foi recusada (compras desativadas ou saldo insuficiente)."""


def usdc_para_unidades(valor: str | Decimal) -> int:
    """Converte "0.05" em 50000. Recusa valores com mais de 6 casas."""
    try:
        d = Decimal(str(valor).strip())
    except InvalidOperation as erro:
        raise TetoInvalido(f"valor não numérico: {valor!r}") from erro
    if not d.is_finite():
        raise TetoInvalido(f"valor não finito: {valor!r}")
    unidades = d * UNIDADES_POR_USDC
    if unidades != unidades.to_integral_value():
        raise TetoInvalido(f"mais de {CASAS_USDC} casas decimais: {valor!r}")
    return int(unidades)


def unidades_para_usdc(unidades: int) -> str:
    """Converte 50000 em "0.05" (para mostrar ao usuário e nos logs)."""
    return format((Decimal(unidades) / UNIDADES_POR_USDC).normalize(), "f")


def ler_teto(valor: str | None) -> int:
    """Lê o teto configurado pelo backend. Qualquer dúvida -> TetoInvalido (falha fechada)."""
    if valor is None or str(valor).strip() == "":
        raise TetoInvalido("teto de gasto não configurado: nenhuma compra será feita")
    unidades = usdc_para_unidades(valor)
    if unidades < 0:
        raise TetoInvalido(f"teto negativo: {valor!r}")
    if unidades > usdc_para_unidades(TETO_MAXIMO_USDC):
        raise TetoInvalido(f"teto acima do máximo permitido ({TETO_MAXIMO_USDC} USDC): {valor!r}")
    return unidades


@dataclass(frozen=True)
class Reserva:
    id: str
    tarefa_id: str
    valor: int  # unidades de USDC


@dataclass(frozen=True)
class Situacao:
    teto: int
    gasto: int  # confirmado (recibo com sucesso)
    reservado: int  # assinado ou prestes a assinar, ainda sem recibo

    @property
    def disponivel(self) -> int:
        return self.teto - self.gasto - self.reservado


class ArmazenamentoOrcamento(Protocol):
    """Onde ficam gastos e reservas. Hoje em memória; no deploy, DynamoDB.

    `reservar` precisa ser atômica (checar e gravar de uma vez só): no DynamoDB
    isso vira uma escrita condicional, para duas compras simultâneas não
    passarem juntas do teto.
    """

    def reservar(self, tarefa_id: str, reserva_id: str, valor: int, teto: int) -> bool: ...
    def confirmar(self, tarefa_id: str, reserva_id: str) -> None: ...
    def liberar(self, tarefa_id: str, reserva_id: str) -> None: ...
    def totais(self, tarefa_id: str) -> tuple[int, int]: ...  # (gasto, reservado)


class OrcamentoEmMemoria:
    """Armazenamento simples para a CLI e os testes (some quando o processo termina)."""

    def __init__(self) -> None:
        self._trava = threading.Lock()
        self._gasto: dict[str, int] = {}
        self._reservas: dict[str, dict[str, int]] = {}

    def reservar(self, tarefa_id: str, reserva_id: str, valor: int, teto: int) -> bool:
        with self._trava:
            gasto = self._gasto.get(tarefa_id, 0)
            reservas = self._reservas.setdefault(tarefa_id, {})
            if gasto + sum(reservas.values()) + valor > teto:
                return False
            reservas[reserva_id] = valor
            return True

    def confirmar(self, tarefa_id: str, reserva_id: str) -> None:
        with self._trava:
            valor = self._reservas.get(tarefa_id, {}).pop(reserva_id)
            self._gasto[tarefa_id] = self._gasto.get(tarefa_id, 0) + valor

    def liberar(self, tarefa_id: str, reserva_id: str) -> None:
        with self._trava:
            self._reservas.get(tarefa_id, {}).pop(reserva_id, None)

    def totais(self, tarefa_id: str) -> tuple[int, int]:
        with self._trava:
            reservas = self._reservas.get(tarefa_id, {})
            return self._gasto.get(tarefa_id, 0), sum(reservas.values())


class Orcamento:
    """O orçamento de UMA tarefa. O teto é fixado na criação e não tem setter."""

    def __init__(self, teto: int, tarefa_id: str | None = None, armazenamento=None) -> None:
        if not isinstance(teto, int) or isinstance(teto, bool) or teto < 0:
            raise TetoInvalido(f"teto inválido: {teto!r}")
        self._teto = teto
        self.tarefa_id = tarefa_id or uuid.uuid4().hex
        self._armazenamento: ArmazenamentoOrcamento = armazenamento or OrcamentoEmMemoria()

    @property
    def teto(self) -> int:
        return self._teto

    @property
    def compras_ativas(self) -> bool:
        return self._teto > 0

    def situacao(self) -> Situacao:
        gasto, reservado = self._armazenamento.totais(self.tarefa_id)
        return Situacao(teto=self._teto, gasto=gasto, reservado=reservado)

    def reservar(self, valor: int) -> Reserva:
        """Separa o valor antes de assinar. Se não couber, levanta CompraNegada."""
        if not self.compras_ativas:
            raise CompraNegada("compras desativadas (teto 0)")
        if valor <= 0:
            raise CompraNegada(f"valor inválido: {valor}")
        reserva = Reserva(id=uuid.uuid4().hex, tarefa_id=self.tarefa_id, valor=valor)
        if not self._armazenamento.reservar(self.tarefa_id, reserva.id, valor, self._teto):
            s = self.situacao()
            raise CompraNegada(
                f"saldo insuficiente: pede {unidades_para_usdc(valor)} USDC, "
                f"disponível {unidades_para_usdc(s.disponivel)} USDC"
            )
        return reserva

    def confirmar(self, reserva: Reserva) -> None:
        """O recibo veio com sucesso: a reserva vira gasto."""
        self._armazenamento.confirmar(reserva.tarefa_id, reserva.id)

    def liberar(self, reserva: Reserva) -> None:
        """A compra falhou: devolve o valor reservado ao disponível."""
        self._armazenamento.liberar(reserva.tarefa_id, reserva.id)
