"""Peças compartilhadas pelos testes."""

import pytest
from fastapi.testclient import TestClient
from x402.schemas import SupportedKind, SupportedResponse

from seller.app import criar_app
from seller.config import Config

# Endereço fictício: nos testes nenhum dinheiro se move.
PAY_TO = "0x1111111111111111111111111111111111111111"


class FacilitadorFalso:
    """Faz o papel do facilitador x402 sem internet.

    Diz que suporta 'exact' na Base Sepolia e anota se alguém tentou
    verificar ou liquidar um pagamento (nos testes de hoje, ninguém deveria).
    """

    def __init__(self) -> None:
        self.chamadas: list[str] = []

    def get_supported(self) -> SupportedResponse:
        return SupportedResponse(
            kinds=[SupportedKind(x402_version=2, scheme="exact", network="eip155:84532")]
        )

    async def verify(self, payload, requirements):
        self.chamadas.append("verify")
        raise AssertionError("o teste não deveria chegar a verificar um pagamento")

    async def settle(self, payload, requirements):
        self.chamadas.append("settle")
        raise AssertionError("o teste não deveria chegar a liquidar um pagamento")


@pytest.fixture
def facilitador() -> FacilitadorFalso:
    return FacilitadorFalso()


@pytest.fixture
def cliente(facilitador: FacilitadorFalso) -> TestClient:
    return TestClient(criar_app(Config(pay_to=PAY_TO), facilitador=facilitador))
