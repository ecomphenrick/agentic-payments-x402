"""Pagador de ponta a ponta com seller, facilitador e KMS falsos.

Nada sai da máquina: o "seller" é um httpx.MockTransport que responde como o
seller real (402 com boleto; recibo depois do pagamento). O facilitador está
"dentro" do seller falso (modo sucesso, recusa ou queda de rede).
"""

import httpx
import pytest
from test_carteira_kms import KmsFalso
from x402.http import (
    decode_payment_signature_header,
    encode_payment_required_header,
    encode_payment_response_header,
)
from x402.schemas import PaymentPayload, PaymentRequired, PaymentRequirements, SettleResponse

from buyer.carteira_kms import CarteiraKms
from buyer.historico import Historico, HistoricoEmMemoria, Status
from buyer.orcamento import Orcamento, ler_teto
from buyer.pagador import AssinadorX402, Pagador
from buyer.validacoes import REDE, USDC

PAGAR_PARA = "0x1111111111111111111111111111111111111111"
TX = "0x" + "ab" * 32

# Testes assíncronos com o plugin anyio (já vem com o httpx; nenhuma dependência nova).
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


PRODUTOS = {
    "cotacao-economica": ("POST /rede-economica/cotacoes", "0.01", "10000"),
    "cotacao-expressa": ("POST /rede-expressa/cotacoes", "0.03", "30000"),
    "historico-pontualidade": ("GET /historico/pontualidade", "0.02", "20000"),
}


class SellerFalso:
    def __init__(self, modo: str = "sucesso", **boleto_trocado) -> None:
        self.modo = modo  # sucesso | recusa | invalido | queda | estranho
        self.boleto_trocado = boleto_trocado  # ex.: pay_to de um golpista
        self.pedidos_pagos: list[str] = []
        self.pedidos: list[str] = []

    def ofertas(self) -> dict:
        return {
            "rede": REDE,
            "pagar_para": PAGAR_PARA,
            "produtos": [
                {
                    "id": pid,
                    "rota": rota,
                    "preco_usdc": preco,
                    "cobertura_origens": ["Salvador", "Recife", "Fortaleza"],
                }
                for pid, (rota, preco, _) in PRODUTOS.items()
            ],
        }

    def _boleto(self, amount: str) -> PaymentRequired:
        campos = {
            "scheme": "exact",
            "network": REDE,
            "asset": USDC,
            "amount": amount,
            "pay_to": PAGAR_PARA,
            "max_timeout_seconds": 300,
            "extra": {"name": "USDC", "version": "2"},
        }
        return PaymentRequired(accepts=[PaymentRequirements(**{**campos, **self.boleto_trocado})])

    def __call__(self, request: httpx.Request) -> httpx.Response:
        rota = f"{request.method} {request.url.path}"
        self.pedidos.append(rota)
        if rota == "GET /ofertas":
            return httpx.Response(200, json=self.ofertas())
        amount = next(a for r, _, a in PRODUTOS.values() if r == rota)
        assinatura = request.headers.get("PAYMENT-SIGNATURE")
        if assinatura is None:
            return httpx.Response(
                402,
                headers={"PAYMENT-REQUIRED": encode_payment_required_header(self._boleto(amount))},
            )
        decode_payment_signature_header(assinatura)  # tem que ser um payload x402 válido
        self.pedidos_pagos.append(rota)
        if self.modo == "queda":
            raise httpx.ConnectError("conexão caiu depois de enviar a autorização")
        if self.modo == "estranho":
            return httpx.Response(500, text="erro interno")
        if self.modo == "invalido":  # rota recusou o corpo: o seller não liquida
            return httpx.Response(422, json={"detail": "origem inválida"})
        sucesso = self.modo == "sucesso"
        recibo = SettleResponse(
            success=sucesso,
            error_reason=None if sucesso else "invalid_exact_evm_transaction_failed",
            transaction=TX if sucesso else "",
            network=REDE,
            payer="0x" + "2" * 40,
        )
        headers = {"PAYMENT-RESPONSE": encode_payment_response_header(recibo)}
        if not sucesso:
            return httpx.Response(402, headers=headers, json={})
        return httpx.Response(200, headers=headers, json={"rota": rota, "dado": "pago"})


class AssinadorFalso:
    endereco = "0x" + "2" * 40

    def __init__(self, erro: Exception | None = None) -> None:
        self.chamadas = 0
        self.erro = erro

    async def assinar(self, boleto: PaymentRequired) -> PaymentPayload:
        self.chamadas += 1
        if self.erro:
            raise self.erro
        return PaymentPayload(payload={"teste": True}, accepted=boleto.accepts[0])


def montar(teto: str, seller: SellerFalso, assinador=None):
    http = httpx.AsyncClient(transport=httpx.MockTransport(seller), base_url="http://seller")
    historico = Historico(HistoricoEmMemoria())
    assinador = assinador or AssinadorFalso()
    return Pagador(http, assinador, Orcamento(ler_teto(teto)), historico), assinador


CORPO = {"origem": "Salvador", "peso_kg": 10, "volume_m3": 0.05, "data_coleta": "2026-12-14"}


async def test_compra_com_sucesso_confirma_o_gasto_e_entrega_o_dado():
    pagador, _ = montar("0.05", SellerFalso())
    resultado = await pagador.comprar("cotacao-expressa", json=CORPO)

    assert resultado.status == Status.CONCLUIDA
    assert resultado.dados == {"rota": "POST /rede-expressa/cotacoes", "dado": "pago"}
    assert resultado.transacao == TX
    s = pagador.orcamento.situacao()
    assert (s.gasto, s.reservado) == (30_000, 0)
    etapas = [e.nome for e in pagador.historico.armazenamento.registros[resultado.compra_id].etapas]
    assert etapas == [
        "ofertas", "pedido", "402", "validação", "reserva",
        "assinatura", "reenvio", "liquidação", "dado",
    ]  # fmt: skip


async def test_teto_005_paga_expressa_e_pontualidade():
    pagador, assinador = montar("0.05", SellerFalso())
    r1 = await pagador.comprar("cotacao-expressa", json=CORPO)
    r2 = await pagador.comprar("historico-pontualidade", params={"origem": "Salvador"})

    assert (r1.status, r2.status) == (Status.CONCLUIDA, Status.CONCLUIDA)
    assert pagador.orcamento.situacao().gasto == 50_000
    assert assinador.chamadas == 2


async def test_teto_003_bloqueia_pontualidade_antes_da_assinatura():
    seller = SellerFalso()
    pagador, assinador = montar("0.03", seller)
    await pagador.comprar("cotacao-expressa", json=CORPO)
    bloqueada = await pagador.comprar("historico-pontualidade")

    assert bloqueada.status == Status.BLOQUEADA
    assert "orçamento" in bloqueada.motivo
    assert assinador.chamadas == 1  # só a expressa foi assinada
    assert seller.pedidos_pagos == ["POST /rede-expressa/cotacoes"]
    assert pagador.orcamento.situacao().gasto == 30_000


async def test_teto_zero_nao_pede_nem_o_boleto():
    seller = SellerFalso()
    pagador, assinador = montar("0", seller)
    resultado = await pagador.comprar("cotacao-economica", json=CORPO)

    assert resultado.status == Status.BLOQUEADA
    assert assinador.chamadas == 0
    assert seller.pedidos == ["GET /ofertas"]


@pytest.mark.parametrize(
    "troca",
    [
        {"pay_to": "0x" + "9" * 40},  # destinatário de um golpista
        {"amount": "990000"},  # preço diferente do anunciado
        {"network": "eip155:8453"},  # Base Mainnet
        {"asset": "0x" + "8" * 40},  # outro token
    ],
)
async def test_boleto_adulterado_e_bloqueado_sem_assinar(troca):
    seller = SellerFalso(**troca)
    pagador, assinador = montar("0.05", seller)
    resultado = await pagador.comprar("cotacao-economica", json=CORPO)

    assert resultado.status == Status.BLOQUEADA
    assert assinador.chamadas == 0
    assert seller.pedidos_pagos == []
    assert pagador.orcamento.situacao().reservado == 0


async def test_liquidacao_recusada_libera_a_reserva():
    pagador, _ = montar("0.03", SellerFalso(modo="recusa"))
    resultado = await pagador.comprar("cotacao-expressa", json=CORPO)

    assert resultado.status == Status.FALHOU
    assert "invalid_exact_evm_transaction_failed" in resultado.motivo
    s = pagador.orcamento.situacao()
    assert (s.gasto, s.reservado, s.disponivel) == (0, 0, 30_000)


async def test_erro_4xx_depois_do_pagamento_libera_a_reserva():
    # O middleware x402 não liquida quando a rota responde 4xx.
    pagador, _ = montar("0.03", SellerFalso(modo="invalido"))
    resultado = await pagador.comprar("cotacao-expressa", json=CORPO)

    assert resultado.status == Status.FALHOU
    assert pagador.orcamento.situacao().reservado == 0


@pytest.mark.parametrize("modo", ["queda", "estranho"])
async def test_resposta_incerta_mantem_a_reserva(modo):
    # Não sabemos se o dinheiro saiu: melhor travar o saldo do que gastar duas vezes.
    pagador, _ = montar("0.03", SellerFalso(modo=modo))
    resultado = await pagador.comprar("cotacao-expressa", json=CORPO)

    assert resultado.status == Status.INCERTA
    assert pagador.orcamento.situacao().reservado == 30_000


async def test_erro_ao_assinar_libera_a_reserva():
    seller = SellerFalso()
    pagador, _ = montar("0.05", seller, AssinadorFalso(erro=RuntimeError("KMS fora")))
    resultado = await pagador.comprar("cotacao-economica", json=CORPO)

    assert resultado.status == Status.FALHOU
    assert seller.pedidos_pagos == []
    assert pagador.orcamento.situacao().reservado == 0


async def test_assinador_de_verdade_com_kms_falso():
    # SDK x402 real + CarteiraKms real; só o KMS é falso.
    kms = KmsFalso()
    criadas = []

    def fabrica():
        criadas.append(1)
        return CarteiraKms(kms, "alias/teste")

    pagador, _ = montar("0.03", SellerFalso(), AssinadorX402(fabrica))
    ok = await pagador.comprar("cotacao-economica", json=CORPO)
    bloqueada = await pagador.comprar("cotacao-expressa", json=CORPO)  # 0,01 + 0,03 > 0,03

    assert ok.status == Status.CONCLUIDA
    assert bloqueada.status == Status.BLOQUEADA
    assert len(kms.pedidos) == 1  # o KMS assinou uma vez só
    assert len(criadas) == 1
    assert pagador.assinador.endereco == kms.endereco


async def test_compra_bloqueada_nao_cria_a_carteira_kms():
    criadas = []
    assinador = AssinadorX402(lambda: criadas.append(1))
    pagador, _ = montar("0.05", SellerFalso(pay_to="0x" + "9" * 40), assinador)
    await pagador.comprar("cotacao-economica", json=CORPO)
    assert criadas == []  # nem a chave pública foi lida
