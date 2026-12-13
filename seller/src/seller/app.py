"""API do seller: 1 rota grátis + 3 rotas pagas protegidas por x402."""

import logging
from datetime import date

from fastapi import FastAPI
from pydantic import BaseModel, Field
from x402 import x402ResourceServer
from x402.http import FacilitatorConfig, HTTPFacilitatorClient, PaymentOption, RouteConfig
from x402.http.facilitator_client_base import FacilitatorClient
from x402.http.middleware.fastapi import PaymentMiddlewareASGI
from x402.mechanisms.evm.exact import ExactEvmServerScheme

from . import dados
from .catalogo import PRODUTOS
from .config import Config

log = logging.getLogger("seller")


class PedidoCotacao(BaseModel):
    """Pedido de cotação: de qual cidade vem a carga (destino é sempre Feira de Santana)."""

    origem: dados.Cidade = Field(examples=["São Paulo"])
    peso_kg: float = Field(gt=0, le=1000, examples=[10])
    volume_m3: float = Field(gt=0, le=10, examples=[0.05])
    data_coleta: date = Field(examples=["2026-12-10"])


def _rotas_x402(config: Config) -> dict[str, RouteConfig]:
    """Monta, a partir do catálogo, a tabela de preços que o porteiro x402 usa."""
    return {
        p.rota: RouteConfig(
            accepts=PaymentOption(
                scheme="exact",  # paga exatamente o preço anunciado
                pay_to=config.pay_to,
                price=p.preco_x402,  # "$0.01" vira 10000 unidades de USDC (6 casas)
                network=config.rede,
            ),
            description=p.descricao,
            mime_type="application/json",
        )
        for p in PRODUTOS
    }


def registrar_liquidacao(contexto) -> None:
    """Gancho do SDK chamado DEPOIS da liquidação: só aqui a venda é real.

    A rota roda entre o verify e o settle; se o settle falhar, o cliente não
    recebe o dado. Por isso a rota registra "cotação gerada (liquidação
    pendente)" e a venda só é registrada aqui. Nunca registramos o payload.
    """
    resultado = contexto.result
    if resultado.success:
        log.info(
            "venda confirmada valor=%s para=%s tx=%s",
            contexto.requirements.amount,
            contexto.requirements.pay_to,
            resultado.transaction,
        )
    else:
        log.warning("liquidação recusada motivo=%s", resultado.error_reason)


def registrar_falha_liquidacao(contexto) -> None:
    """O facilitador falhou ao liquidar: o cliente não recebe o dado."""
    log.warning("liquidação falhou erro=%s", type(contexto.error).__name__)


def criar_app(config: Config, facilitador: FacilitatorClient | None = None) -> FastAPI:
    """Cria a API.

    O facilitador pode ser trocado por um falso nos testes, para que eles
    rodem sem internet e sem dinheiro (injeção de dependência).
    """
    facilitador = facilitador or HTTPFacilitatorClient(
        FacilitatorConfig(url=config.facilitador_url)
    )
    servidor = x402ResourceServer(facilitador)
    servidor.register(config.rede, ExactEvmServerScheme())
    servidor.on_after_settle(registrar_liquidacao)
    servidor.on_settle_failure(registrar_falha_liquidacao)

    app = FastAPI(title="Seller de dados de logística (x402)")
    app.add_middleware(PaymentMiddlewareASGI, routes=_rotas_x402(config), server=servidor)

    @app.get("/saude")
    def saude() -> dict:
        return {"status": "ok"}

    @app.get("/ofertas")
    def ofertas() -> dict:
        """Grátis: o catálogo com preços e um resumo sem números exatos."""
        return {
            "rede": config.rede,
            "moeda": "USDC",
            "pagar_para": config.pay_to,
            "destino": dados.DESTINO,
            "produtos": [
                {
                    "id": p.id,
                    "rota": p.rota,
                    "preco_usdc": p.preco_usdc,
                    "descricao": p.descricao,
                    "atualizacao": p.atualizacao,
                    "cobertura_origens": _cobertura(p.id),
                }
                for p in PRODUTOS
            ],
            "resumo_gratis": dados.RESUMO_GRATIS,
        }

    def _cobertura(produto_id: str) -> list[str]:
        if produto_id == "cotacao-economica":
            return dados.cobertura("economica")
        if produto_id == "cotacao-expressa":
            return dados.cobertura("expressa")
        return sorted(dados.DISTANCIA_KM)

    def _cotacao(rede: dados.Rede, pedido: PedidoCotacao) -> dict:
        resposta = dados.cotar(
            rede, pedido.origem, pedido.peso_kg, pedido.volume_m3, pedido.data_coleta
        )
        # A venda só é confirmada depois da liquidação (registrar_liquidacao).
        # Nunca registramos cabeçalhos de pagamento.
        log.info("cotação gerada rede=%s origem=%s (liquidação pendente)", rede, pedido.origem)
        return resposta

    @app.post("/rede-economica/cotacoes")
    def cotacao_economica(pedido: PedidoCotacao) -> dict:
        return _cotacao("economica", pedido)

    @app.post("/rede-expressa/cotacoes")
    def cotacao_expressa(pedido: PedidoCotacao) -> dict:
        return _cotacao("expressa", pedido)

    @app.get("/historico/pontualidade")
    def historico_pontualidade(origem: dados.Cidade | None = None) -> dict:
        log.info("pontualidade gerada origem=%s (liquidação pendente)", origem or "todas")
        return dados.pontualidade(origem)

    return app
