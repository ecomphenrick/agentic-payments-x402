"""Validações feitas ANTES de assinar qualquer pagamento.

O 402 do seller é um "boleto" que chegou pela rede: pode ter sido trocado no
caminho ou o seller pode ter mudado o preço. Por isso comparamos o boleto com
o que conhecemos de antemão (rede e moeda fixas) e com o que o seller anunciou
de graça em /ofertas (destinatário e preço). Se algo não bater, nada é assinado:
o KMS nem é chamado.
"""

from dataclasses import dataclass

from .orcamento import unidades_para_usdc, usdc_para_unidades

REDE = "eip155:84532"  # Base Sepolia (testnet). Mainnet (eip155:8453) é recusada.
USDC = "0x036CbD53842c5426634e7929541eC2318f3dCF7e"  # USDC de teste na Base Sepolia
ESQUEMA = "exact"


@dataclass(frozen=True)
class Anuncio:
    """O que o seller anunciou de graça em /ofertas para um produto."""

    produto_id: str
    rota: str  # "MÉTODO /caminho"
    pagar_para: str
    preco: int  # unidades de USDC

    @classmethod
    def de_ofertas(cls, ofertas: dict, produto_id: str) -> "Anuncio":
        produto = next((p for p in ofertas["produtos"] if p["id"] == produto_id), None)
        if produto is None:
            raise KeyError(f"produto não anunciado em /ofertas: {produto_id}")
        return cls(
            produto_id=produto_id,
            rota=produto["rota"],
            pagar_para=ofertas["pagar_para"],
            preco=usdc_para_unidades(produto["preco_usdc"]),
        )


@dataclass(frozen=True)
class Checagem:
    nome: str
    ok: bool
    detalhe: str


def validar(oferta, anuncio: Anuncio, disponivel: int) -> list[Checagem]:
    """Confere o boleto (PaymentRequirements do 402) antes de assinar.

    `oferta` precisa ter scheme, network, asset, pay_to e amount (o objeto do SDK x402).
    `disponivel` é o saldo do orçamento (teto - gastos - reservas), em unidades.
    """
    try:
        valor = int(oferta.amount)
    except (TypeError, ValueError):
        valor = -1
    valor_txt = unidades_para_usdc(valor) if valor >= 0 else repr(oferta.amount)
    return [
        Checagem("esquema", oferta.scheme == ESQUEMA, f"{oferta.scheme} (esperado {ESQUEMA})"),
        Checagem("rede", oferta.network == REDE, f"{oferta.network} (esperado {REDE})"),
        Checagem(
            "ativo",
            oferta.asset.lower() == USDC.lower(),
            f"{oferta.asset} (esperado USDC de teste {USDC})",
        ),
        Checagem(
            "destinatário",
            oferta.pay_to.lower() == anuncio.pagar_para.lower(),
            f"{oferta.pay_to} (anunciado {anuncio.pagar_para})",
        ),
        Checagem(
            "valor",
            valor == anuncio.preco,
            f"{valor_txt} USDC (anunciado {unidades_para_usdc(anuncio.preco)})",
        ),
        Checagem(
            "orçamento",
            0 < valor <= disponivel,
            f"{valor_txt} USDC (disponível {unidades_para_usdc(max(disponivel, 0))})",
        ),
    ]


def aprovado(checagens: list[Checagem]) -> bool:
    return all(c.ok for c in checagens)
