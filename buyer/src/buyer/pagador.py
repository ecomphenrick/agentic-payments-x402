"""Pagador: o único caminho do buyer para gastar USDC.

Fluxo de uma compra (cada etapa vai para o histórico):

    ofertas (grátis) -> pedido sem pagamento -> 402 com o "boleto"
    -> validações (rede, ativo, destinatário, valor, orçamento)
    -> reserva no orçamento
    -> assinatura (KMS)  -> reenvio com PAYMENT-SIGNATURE
    -> recibo PAYMENT-RESPONSE -> confirma a reserva (ou libera) -> dado

Peças injetáveis (para testar sem rede e trocar sem mexer no resto):
- `http`: um httpx.AsyncClient (nos testes, com um seller falso);
- `assinador`: quem transforma o boleto em autorização assinada (nos testes,
  falso; de verdade, o SDK x402 com a carteira KMS);
- `orcamento` e `historico`.
O facilitador não aparece aqui: quem fala com ele é o seller. Trocar de
facilitador (x402.org, CDP, liquidação própria) não muda este arquivo.
"""

import inspect
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from x402 import x402Client
from x402.http import (
    decode_payment_required_header,
    decode_payment_response_header,
    encode_payment_signature_header,
)
from x402.mechanisms.evm.exact import register_exact_evm_client
from x402.schemas import PaymentPayload, PaymentRequired, PaymentRequirements

from .historico import Historico, Status
from .orcamento import CompraNegada, Orcamento, unidades_para_usdc
from .validacoes import ESQUEMA, REDE, Anuncio, aprovado, validar

CABECALHO_BOLETO = "PAYMENT-REQUIRED"
CABECALHO_ASSINATURA = "PAYMENT-SIGNATURE"
CABECALHO_RECIBO = "PAYMENT-RESPONSE"
BASESCAN = "https://sepolia.basescan.org/tx/"


class Assinador(Protocol):
    @property
    def endereco(self) -> str | None: ...

    async def assinar(self, boleto: PaymentRequired) -> PaymentPayload: ...


class AssinadorX402:
    """Assinador de verdade: SDK x402 + carteira (CarteiraKms).

    A carteira é criada só na primeira assinatura (`fabrica_carteira`), então
    uma compra bloqueada não toca no KMS nem para ler a chave pública.
    """

    def __init__(self, fabrica_carteira: Callable[[], Any]) -> None:
        self._fabrica = fabrica_carteira
        self._carteira: Any = None
        self._cliente: x402Client | None = None

    @property
    def endereco(self) -> str | None:
        return self._carteira.address if self._carteira else None

    async def assinar(self, boleto: PaymentRequired) -> PaymentPayload:
        if self._cliente is None:
            self._carteira = self._fabrica()
            # Registra o esquema só para a Base Sepolia: outra rede nem tem como ser assinada.
            self._cliente = register_exact_evm_client(x402Client(), self._carteira, networks=REDE)
        autorizacao = self._cliente.create_payment_payload(boleto)
        if inspect.isawaitable(autorizacao):
            autorizacao = await autorizacao
        return autorizacao


@dataclass
class ResultadoCompra:
    status: str  # Status.CONCLUIDA | BLOQUEADA | FALHOU | INCERTA
    produto_id: str
    compra_id: str
    valor_usdc: str | None = None
    dados: Any = None  # o que o seller vendeu (só quando concluída)
    transacao: str | None = None
    motivo: str | None = None

    @property
    def ok(self) -> bool:
        return self.status == Status.CONCLUIDA


def _escolher_oferta(boleto: PaymentRequired) -> PaymentRequirements | None:
    """Pega a opção exact/Base Sepolia; se não houver, a primeira (que vai reprovar)."""
    if not boleto.accepts:
        return None
    for oferta in boleto.accepts:
        if oferta.scheme == ESQUEMA and oferta.network == REDE:
            return oferta
    return boleto.accepts[0]


class Pagador:
    def __init__(
        self,
        http: httpx.AsyncClient,
        assinador: Assinador,
        orcamento: Orcamento,
        historico: Historico | None = None,
    ) -> None:
        self.http = http
        self.assinador = assinador
        self.orcamento = orcamento
        self.historico = historico or Historico()
        self._ofertas: dict | None = None

    async def ofertas(self) -> dict:
        """Catálogo grátis do seller (guardado depois da primeira leitura)."""
        if self._ofertas is None:
            r = await self.http.get("/ofertas")
            r.raise_for_status()
            self._ofertas = r.json()
        return self._ofertas

    async def comprar(
        self, produto_id: str, *, json: dict | None = None, params: dict | None = None
    ) -> ResultadoCompra:
        anuncio = Anuncio.de_ofertas(await self.ofertas(), produto_id)
        metodo, caminho = anuncio.rota.split(" ", 1)
        reg = self.historico.nova(self.orcamento.tarefa_id, produto_id, anuncio.rota)

        def fim(status: str, motivo: str | None = None, **extra) -> ResultadoCompra:
            self.historico.encerrar(reg, status, motivo)
            return ResultadoCompra(
                status=status,
                produto_id=produto_id,
                compra_id=reg.compra_id,
                valor_usdc=reg.valor_usdc,
                transacao=reg.transacao,
                motivo=motivo,
                **extra,
            )

        anotar = self.historico.anotar
        anotar(
            reg,
            "ofertas",
            preco_anunciado_usdc=unidades_para_usdc(anuncio.preco),
            pagar_para=anuncio.pagar_para,
        )

        # Teto 0: nem pede o boleto.
        if not self.orcamento.compras_ativas:
            anotar(reg, "orçamento", teto_usdc="0", resultado="compras desativadas")
            return fim(Status.BLOQUEADA, "compras desativadas (teto 0)")

        # 1. Pedido sem pagamento -> 402.
        anotar(reg, "pedido", metodo=metodo, caminho=caminho)
        r = await self.http.request(metodo, caminho, json=json, params=params)
        if r.status_code != 402 or CABECALHO_BOLETO not in r.headers:
            anotar(reg, "resposta", status_http=r.status_code)
            return fim(Status.FALHOU, f"esperava 402, veio {r.status_code}")
        boleto = decode_payment_required_header(r.headers[CABECALHO_BOLETO])
        oferta = _escolher_oferta(boleto)
        if oferta is None:
            return fim(Status.BLOQUEADA, "402 sem opções de pagamento")
        reg.valor_usdc = unidades_para_usdc(int(oferta.amount)) if oferta.amount.isdigit() else None
        anotar(
            reg,
            "402",
            valor_usdc=reg.valor_usdc or oferta.amount,
            rede=oferta.network,
            ativo=oferta.asset,
            destinatario=oferta.pay_to,
        )

        # 2. Validações ANTES de assinar.
        situacao = self.orcamento.situacao()
        checagens = validar(oferta, anuncio, situacao.disponivel)
        anotar(
            reg,
            "validação",
            teto_usdc=unidades_para_usdc(situacao.teto),
            gasto_usdc=unidades_para_usdc(situacao.gasto),
            reservado_usdc=unidades_para_usdc(situacao.reservado),
            disponivel_usdc=unidades_para_usdc(situacao.disponivel),
            checagens={c.nome: c.ok for c in checagens},
        )
        if not aprovado(checagens):
            falhas = ", ".join(f"{c.nome}: {c.detalhe}" for c in checagens if not c.ok)
            return fim(Status.BLOQUEADA, f"validação reprovada antes de assinar ({falhas})")

        # 3. Reserva (atômica): se outra compra levou o saldo no meio do caminho, bloqueia.
        try:
            reserva = self.orcamento.reservar(int(oferta.amount))
        except CompraNegada as erro:
            anotar(reg, "reserva", resultado="negada")
            return fim(Status.BLOQUEADA, str(erro))
        anotar(reg, "reserva", valor_usdc=reg.valor_usdc, reserva_id=reserva.id)

        # 4. Assinatura: só da opção validada, nada mais.
        try:
            somente_validada = boleto.model_copy(update={"accepts": [oferta]})
            autorizacao = await self.assinador.assinar(somente_validada)
            if autorizacao.accepted != oferta:
                raise ValueError("autorização assinada não corresponde à oferta validada")
        except Exception as erro:
            self.orcamento.liberar(reserva)
            anotar(reg, "assinatura", resultado="falhou", erro=type(erro).__name__)
            return fim(Status.FALHOU, f"falha ao assinar: {type(erro).__name__}")
        anotar(reg, "assinatura", carteira=self.assinador.endereco, resultado="ok")

        # 5. Reenvio com a autorização. Se a rede cair AQUI, não sabemos se o
        # seller liquidou: a reserva fica presa (falha fechada) e a compra
        # é marcada como incerta para conferência manual no Basescan.
        anotar(reg, "reenvio", cabecalho=CABECALHO_ASSINATURA)
        try:
            r = await self.http.request(
                metodo,
                caminho,
                json=json,
                params=params,
                headers={CABECALHO_ASSINATURA: encode_payment_signature_header(autorizacao)},
            )
        except httpx.HTTPError as erro:
            anotar(reg, "reenvio", resultado="sem resposta", erro=type(erro).__name__)
            return fim(Status.INCERTA, "sem resposta após enviar a autorização; reserva mantida")

        # 6. Recibo. O middleware x402 do seller NÃO liquida quando a rota responde
        # erro 4xx (402, 422...): nesse caso o dinheiro não saiu e a reserva é
        # liberada. 5xx ou outra resposta estranha -> incerta, reserva mantida.
        try:
            bruto = r.headers.get(CABECALHO_RECIBO)
            recibo = decode_payment_response_header(bruto) if bruto else None
        except Exception:
            recibo = None
        if r.status_code == 200 and recibo is not None and recibo.success:
            self.orcamento.confirmar(reserva)
            reg.transacao = recibo.transaction
            anotar(
                reg,
                "liquidação",
                transacao=recibo.transaction,
                basescan=BASESCAN + recibo.transaction,
                pagador=recibo.payer,
            )
            dados = r.json()
            anotar(reg, "dado", recebido=True)
            return fim(Status.CONCLUIDA, dados=dados)

        razao = getattr(recibo, "error_reason", None)
        anotar(reg, "liquidação", resultado="falhou", status_http=r.status_code, motivo=razao)
        if not 400 <= r.status_code < 500:
            return fim(Status.INCERTA, f"resposta inesperada {r.status_code}; reserva mantida")
        self.orcamento.liberar(reserva)
        mensagem = getattr(recibo, "error_message", None)
        motivo = f"não liquidado ({r.status_code}) · {razao} · {mensagem}"
        return fim(Status.FALHOU, motivo)
