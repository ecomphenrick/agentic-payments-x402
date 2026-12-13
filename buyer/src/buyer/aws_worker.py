"""Worker do buyer na AWS: executa UMA tarefa (agente + Pagador + KMS + Bedrock).

Disparado pela API de forma assíncrona com {"tarefa_id": "..."}. Lê o pedido e
o teto da tarefa no DynamoDB (nunca do evento), roda o agente e grava o
resultado. Se a Lambda for reexecutada, `iniciar` impede rodar duas vezes.
"""

import asyncio
import json
import logging
import os

from .dynamo import HistoricoDynamo, OrcamentoDynamo, Tarefas
from .historico import Historico
from .orcamento import Orcamento

log = logging.getLogger("buyer.worker")
logging.getLogger().setLevel(logging.INFO)


async def executar(tarefa_id: str, tabela, http, assinador, bedrock, modelo_id: str) -> str:
    from .agente import Agente
    from .pagador import Pagador

    tarefas = Tarefas(tabela)
    meta = tarefas.meta(tarefa_id)
    if meta is None or not tarefas.iniciar(tarefa_id):
        log.info("tarefa ignorada id=%s (inexistente ou já iniciada)", tarefa_id)
        return "ignorada"
    try:
        orcamento = Orcamento(int(meta["teto"]), tarefa_id, OrcamentoDynamo(tabela))
        pagador = Pagador(http, assinador, orcamento, Historico(HistoricoDynamo(tabela)))
        r = await Agente(bedrock, modelo_id, pagador).executar(meta["pedido"])
    except Exception as erro:
        log.exception("tarefa falhou id=%s", tarefa_id)
        tarefas.concluir(tarefa_id, "erro", erro=type(erro).__name__)
        return "erro"
    tarefas.concluir(
        tarefa_id,
        "concluida",
        resposta=r.texto,
        gasto_usdc=r.gasto_usdc,
        decisao=json.dumps(r.decisao, ensure_ascii=False) if r.decisao else "",
    )
    log.info("tarefa concluida id=%s gasto=%s compras=%d", tarefa_id, r.gasto_usdc, len(r.compras))
    return "concluida"


def handler(evento, contexto):
    import boto3
    import httpx

    from .carteira_kms import CarteiraKms
    from .pagador import AssinadorX402

    tarefa_id = str(evento.get("tarefa_id", ""))
    tabela = boto3.resource("dynamodb").Table(os.environ["TABELA"])
    assinador = AssinadorX402(
        lambda: CarteiraKms(boto3.client("kms"), os.environ["BUYER_KMS_KEY_ID"])
    )

    async def rodar() -> str:
        async with httpx.AsyncClient(base_url=os.environ["SELLER_URL"], timeout=60) as http:
            return await executar(
                tarefa_id, tabela, http, assinador,
                boto3.client("bedrock-runtime"), os.environ["BEDROCK_MODEL_ID"],
            )  # fmt: skip

    return {"tarefa_id": tarefa_id, "resultado": asyncio.run(rodar())}
