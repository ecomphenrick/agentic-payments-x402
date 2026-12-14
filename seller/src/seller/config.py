"""Configuração do seller.

Nada aqui é segredo: o seller só precisa do ENDEREÇO que recebe os pagamentos
(público, como um número de conta). Ele nunca toca em chave privada.
"""

import os
import re
from dataclasses import dataclass

# Decisão: a rede é fixa em Base Sepolia (testnet). Não é configurável para que
# um erro de configuração nunca leve o seller a cobrar na rede de verdade.
REDE_BASE_SEPOLIA = "eip155:84532"
FACILITADOR_TESTNET = "https://x402.org/facilitator"

_ENDERECO_EVM = re.compile(r"0x[0-9a-fA-F]{40}")


class ConfigInvalidaError(ValueError):
    """A configuração do seller está faltando ou errada."""


@dataclass(frozen=True)
class Config:
    pay_to: str
    facilitador_url: str = FACILITADOR_TESTNET
    rede: str = REDE_BASE_SEPOLIA

    def __post_init__(self) -> None:
        # Falhar na partida é melhor que descobrir o erro no primeiro pagamento.
        if not _ENDERECO_EVM.fullmatch(self.pay_to):
            raise ConfigInvalidaError(
                "SELLER_PAY_TO precisa ser um endereço EVM (0x + 40 caracteres hexadecimais)."
            )
        if int(self.pay_to, 16) == 0:
            # 0x000...0 é o valor fictício do .env.example e do synth da CI: pagar
            # para ele queimaria o dinheiro. Recusar na partida.
            raise ConfigInvalidaError(
                "SELLER_PAY_TO não pode ser o endereço zero (valor fictício)."
            )
        if not self.facilitador_url.startswith("https://"):
            raise ConfigInvalidaError("X402_FACILITATOR_URL precisa usar https://.")

    @classmethod
    def do_ambiente(cls) -> "Config":
        return cls(
            pay_to=os.environ.get("SELLER_PAY_TO", "").strip(),
            facilitador_url=os.environ.get("X402_FACILITATOR_URL", FACILITADOR_TESTNET).strip(),
        )
