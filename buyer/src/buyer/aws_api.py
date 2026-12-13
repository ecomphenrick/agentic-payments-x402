"""API do buyer na AWS (Lambda atrás do API Gateway HTTP API com autorizador Cognito).

Rotas (todas exigem token de acesso do Cognito; sem token o API Gateway já
responde 401 antes desta função rodar; checamos de novo aqui, por garantia):

    POST /tarefas        {"pedido": "...", "teto_usdc": "0.05"}  -> 202 {"tarefa_id"}
    GET  /tarefas        -> últimas tarefas do usuário
    GET  /tarefas/{id}   -> status, resposta, orçamento e histórico das compras

O teto vem das "Opções avançadas" do frontend num CAMPO separado do texto do
pedido e é validado aqui (backend). O texto do pedido nunca é lido como teto.
"""

import json
import os

from .orcamento import TetoInvalido, ler_teto, unidades_para_usdc

MAX_PEDIDO = 1000


def _resposta(status: int, corpo: dict | list) -> dict:
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(corpo, ensure_ascii=False),
    }


def _usuario(evento: dict) -> str | None:
    claims = evento.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})
    return claims.get("sub")


class Api:
    def __init__(self, tarefas, disparar_worker, teto_padrao: str) -> None:
        self.tarefas = tarefas  # dynamo.Tarefas
        self.disparar_worker = disparar_worker  # função(tarefa_id) -> None
        self.teto_padrao = teto_padrao

    def __call__(self, evento: dict) -> dict:
        usuario = _usuario(evento)
        if not usuario:
            return _resposta(401, {"erro": "não autenticado"})
        metodo = evento.get("requestContext", {}).get("http", {}).get("method")
        rota = evento.get("routeKey", "")
        if rota == "POST /tarefas":
            return self._criar(usuario, evento)
        if rota == "GET /tarefas":
            return _resposta(200, self.tarefas.do_usuario(usuario))
        if rota == "GET /tarefas/{id}" and metodo == "GET":
            return self._obter(usuario, evento.get("pathParameters", {}).get("id", ""))
        return _resposta(404, {"erro": "rota não encontrada"})

    def _criar(self, usuario: str, evento: dict) -> dict:
        try:
            corpo = json.loads(evento.get("body") or "{}")
        except json.JSONDecodeError:
            return _resposta(400, {"erro": "corpo não é JSON"})
        pedido = str(corpo.get("pedido", "")).strip()
        if not 0 < len(pedido) <= MAX_PEDIDO:
            return _resposta(400, {"erro": f"pedido deve ter de 1 a {MAX_PEDIDO} caracteres"})
        try:
            teto = ler_teto(corpo.get("teto_usdc") or self.teto_padrao)
        except TetoInvalido as erro:
            return _resposta(400, {"erro": str(erro)})  # nenhuma tarefa criada
        tarefa_id = self.tarefas.criar(usuario, pedido, teto)
        self.disparar_worker(tarefa_id)
        return _resposta(
            202,
            {"tarefa_id": tarefa_id, "status": "pendente", "teto_usdc": unidades_para_usdc(teto)},
        )

    def _obter(self, usuario: str, tarefa_id: str) -> dict:
        detalhes = self.tarefas.detalhes(tarefa_id) if tarefa_id.isalnum() else None
        if not detalhes or detalhes.get("usuario") != usuario:
            return _resposta(404, {"erro": "tarefa não encontrada"})  # não revela de quem é
        return _resposta(200, detalhes)


_api: Api | None = None


def handler(evento, contexto):
    global _api
    if _api is None:
        import boto3

        from .dynamo import Tarefas

        tabela = boto3.resource("dynamodb").Table(os.environ["TABELA"])
        cliente_lambda = boto3.client("lambda")
        worker = os.environ["WORKER_FUNCAO"]

        def disparar(tarefa_id: str) -> None:
            cliente_lambda.invoke(
                FunctionName=worker,
                InvocationType="Event",  # assíncrono: a API responde na hora
                Payload=json.dumps({"tarefa_id": tarefa_id}).encode(),
            )

        _api = Api(Tarefas(tabela), disparar, os.environ.get("TETO_PADRAO_USDC", "0.05"))
    return _api(evento)
