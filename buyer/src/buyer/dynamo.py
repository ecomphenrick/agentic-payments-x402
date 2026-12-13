"""Armazenamento no DynamoDB (usado na AWS): tarefas, orçamento e histórico.

Uma tabela só (chaves `pk` e `sk`), uma "pasta" por tarefa:

    pk = TAREFA#<id>   sk = META         pedido, teto, status, resposta...
    pk = TAREFA#<id>   sk = ORCAMENTO    gasto, comprometido, reservas
    pk = TAREFA#<id>   sk = COMPRA#<id>  registro do histórico de cada compra

Índice `por_usuario` (usuario, criada_em) para listar as tarefas de alguém.

A reserva é ATÔMICA: uma única escrita condicional "só reserve se
comprometido <= teto - valor". O DynamoDB não faz conta dentro da condição,
por isso guardamos `comprometido` (= gasto + reservado) já somado.
"""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from botocore.exceptions import ClientError

from .historico import Registro

ZERO = Decimal(0)


def _pk(tarefa_id: str) -> str:
    return f"TAREFA#{tarefa_id}"


def _int(valor) -> int:
    return int(valor or 0)


def _condicao_falhou(erro: ClientError) -> bool:
    return erro.response["Error"]["Code"] == "ConditionalCheckFailedException"


class OrcamentoDynamo:
    """Implementa ArmazenamentoOrcamento (veja orcamento.py) no DynamoDB."""

    def __init__(self, tabela) -> None:
        self.tabela = tabela  # boto3.resource("dynamodb").Table(...)

    def criar(self, tarefa_id: str) -> None:
        self.tabela.put_item(
            Item={"pk": _pk(tarefa_id), "sk": "ORCAMENTO", "gasto": ZERO,
                  "comprometido": ZERO, "reservas": {}},
            ConditionExpression="attribute_not_exists(pk)",
        )  # fmt: skip

    def reservar(self, tarefa_id: str, reserva_id: str, valor: int, teto: int) -> bool:
        maximo = teto - valor
        if maximo < 0:
            return False
        try:
            self.tabela.update_item(
                Key={"pk": _pk(tarefa_id), "sk": "ORCAMENTO"},
                UpdateExpression="SET comprometido = comprometido + :v, reservas.#r = :v",
                ConditionExpression="comprometido <= :max",
                ExpressionAttributeNames={"#r": reserva_id},
                ExpressionAttributeValues={":v": valor, ":max": maximo},
            )
        except ClientError as erro:
            if _condicao_falhou(erro):
                return False
            raise
        return True

    def _valor_reservado(self, tarefa_id: str, reserva_id: str) -> int | None:
        item = self.tabela.get_item(
            Key={"pk": _pk(tarefa_id), "sk": "ORCAMENTO"}, ConsistentRead=True
        ).get("Item", {})
        valor = item.get("reservas", {}).get(reserva_id)
        return None if valor is None else int(valor)

    def confirmar(self, tarefa_id: str, reserva_id: str) -> None:
        valor = self._valor_reservado(tarefa_id, reserva_id)
        if valor is None:
            raise KeyError(f"reserva inexistente: {reserva_id}")
        self.tabela.update_item(
            Key={"pk": _pk(tarefa_id), "sk": "ORCAMENTO"},
            UpdateExpression="SET gasto = gasto + :v REMOVE reservas.#r",
            ConditionExpression="reservas.#r = :v",
            ExpressionAttributeNames={"#r": reserva_id},
            ExpressionAttributeValues={":v": valor},
        )

    def liberar(self, tarefa_id: str, reserva_id: str) -> None:
        valor = self._valor_reservado(tarefa_id, reserva_id)
        if valor is None:  # já liberada ou confirmada: nada a fazer
            return
        try:
            self.tabela.update_item(
                Key={"pk": _pk(tarefa_id), "sk": "ORCAMENTO"},
                UpdateExpression="SET comprometido = comprometido - :v REMOVE reservas.#r",
                ConditionExpression="reservas.#r = :v",
                ExpressionAttributeNames={"#r": reserva_id},
                ExpressionAttributeValues={":v": valor},
            )
        except ClientError as erro:
            if not _condicao_falhou(erro):
                raise

    def totais(self, tarefa_id: str) -> tuple[int, int]:
        item = self.tabela.get_item(
            Key={"pk": _pk(tarefa_id), "sk": "ORCAMENTO"}, ConsistentRead=True
        ).get("Item", {})
        gasto = _int(item.get("gasto"))
        return gasto, _int(item.get("comprometido")) - gasto


class HistoricoDynamo:
    """Implementa ArmazenamentoHistorico: um item por compra."""

    def __init__(self, tabela) -> None:
        self.tabela = tabela

    def salvar(self, registro: Registro) -> None:
        self.tabela.put_item(
            Item={"pk": _pk(registro.tarefa_id), "sk": f"COMPRA#{registro.compra_id}",
                  **registro.para_dict()}
        )  # fmt: skip


def _agora() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _simples(valor):
    """Decimal do DynamoDB -> int/str, para devolver JSON."""
    if isinstance(valor, Decimal):
        return int(valor) if valor == valor.to_integral_value() else str(valor)
    if isinstance(valor, dict):
        return {k: _simples(v) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_simples(v) for v in valor]
    return valor


class Tarefas:
    def __init__(self, tabela) -> None:
        self.tabela = tabela

    def criar(self, usuario: str, pedido: str, teto: int) -> str:
        tarefa_id = uuid.uuid4().hex
        self.tabela.put_item(
            Item={"pk": _pk(tarefa_id), "sk": "META", "tarefa_id": tarefa_id,
                  "usuario": usuario, "pedido": pedido, "teto": teto,
                  "status": "pendente", "criada_em": _agora()},
            ConditionExpression="attribute_not_exists(pk)",
        )  # fmt: skip
        OrcamentoDynamo(self.tabela).criar(tarefa_id)
        return tarefa_id

    def meta(self, tarefa_id: str) -> dict | None:
        item = self.tabela.get_item(
            Key={"pk": _pk(tarefa_id), "sk": "META"}, ConsistentRead=True
        ).get("Item")
        return _simples(item) if item else None

    def iniciar(self, tarefa_id: str) -> bool:
        """pendente -> executando. False se outra execução já pegou (retentativa)."""
        try:
            self.tabela.update_item(
                Key={"pk": _pk(tarefa_id), "sk": "META"},
                UpdateExpression="SET #s = :exec, iniciada_em = :t",
                ConditionExpression="#s = :pend",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":exec": "executando", ":pend": "pendente",
                                           ":t": _agora()},
            )  # fmt: skip
        except ClientError as erro:
            if _condicao_falhou(erro):
                return False
            raise
        return True

    def concluir(self, tarefa_id: str, status: str, **campos) -> None:
        nomes = {"#s": "status"}
        valores = {":s": status, ":t": _agora()}
        partes = ["#s = :s", "concluida_em = :t"]
        for i, (chave, valor) in enumerate(campos.items()):
            nomes[f"#c{i}"] = chave
            valores[f":c{i}"] = valor
            partes.append(f"#c{i} = :c{i}")
        self.tabela.update_item(
            Key={"pk": _pk(tarefa_id), "sk": "META"},
            UpdateExpression="SET " + ", ".join(partes),
            ExpressionAttributeNames=nomes,
            ExpressionAttributeValues=valores,
        )

    def detalhes(self, tarefa_id: str) -> dict | None:
        """META + orçamento + compras (para a tela "detalhes da compra")."""
        itens = self.tabela.query(
            KeyConditionExpression="pk = :pk",
            ExpressionAttributeValues={":pk": _pk(tarefa_id)},
            ConsistentRead=True,
        )["Items"]
        meta = next((i for i in itens if i["sk"] == "META"), None)
        if meta is None:
            return None
        orc = next((i for i in itens if i["sk"] == "ORCAMENTO"), {})
        compras = sorted(
            (i for i in itens if i["sk"].startswith("COMPRA#")), key=lambda i: i["inicio"]
        )
        limpar = ("pk", "sk")
        return _simples(
            {
                **{k: v for k, v in meta.items() if k not in limpar},
                "orcamento": {"gasto": orc.get("gasto", ZERO),
                              "comprometido": orc.get("comprometido", ZERO)},
                "compras": [{k: v for k, v in c.items() if k not in limpar} for c in compras],
            }
        )  # fmt: skip

    def do_usuario(self, usuario: str, limite: int = 20) -> list[dict]:
        itens = self.tabela.query(
            IndexName="por_usuario",
            KeyConditionExpression="usuario = :u",
            ExpressionAttributeValues={":u": usuario},
            ScanIndexForward=False,
            Limit=limite,
        )["Items"]
        campos = ("tarefa_id", "pedido", "status", "criada_em", "gasto_usdc", "teto")
        return [_simples({k: i[k] for k in campos if k in i}) for i in itens]
