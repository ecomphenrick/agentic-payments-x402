"""Catálogo: o que o seller vende, por quanto e com que frequência é atualizado.

Fonte única dos preços: a mesma tabela alimenta o porteiro x402 (o que é
cobrado) e a rota grátis /ofertas (o que é anunciado). Assim os dois nunca
divergem.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Produto:
    id: str
    rota: str  # "MÉTODO /caminho", o formato que o x402 usa para casar a rota
    preco_usdc: str  # string para não ter erro de arredondamento de float
    descricao: str
    atualizacao: str

    @property
    def preco_x402(self) -> str:
        return f"${self.preco_usdc}"


PRODUTOS: tuple[Produto, ...] = (
    Produto(
        id="cotacao-economica",
        rota="POST /rede-economica/cotacoes",
        preco_usdc="0.01",
        descricao="Cotações da rede econômica por rota, peso e volume: preço e prazo em dias.",
        atualizacao="tabela de preços atualizada diariamente às 06h",
    ),
    Produto(
        id="cotacao-expressa",
        rota="POST /rede-expressa/cotacoes",
        preco_usdc="0.03",
        descricao="Cotações da rede expressa: janela de coleta e hora prevista de entrega.",
        atualizacao="calculada no momento da consulta",
    ),
    Produto(
        id="historico-pontualidade",
        rota="GET /historico/pontualidade",
        preco_usdc="0.02",
        descricao="% de entregas no prazo por transportadora e rota, com período e amostra.",
        atualizacao="atualizado semanalmente (segundas), janela dos últimos 3 meses",
    ),
)
