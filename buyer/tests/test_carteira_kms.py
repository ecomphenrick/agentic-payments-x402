"""A carteira KMS, testada com um KMS falso (sem AWS, sem dinheiro).

O KMS falso usa uma chave local SÓ DE TESTE (gerada na hora, descartada no fim)
para imitar exatamente o que o KMS real devolve: chave pública e assinatura em DER.
"""

import pytest
from eth_account import Account
from eth_account.messages import encode_typed_data
from eth_keys import keys

from buyer.carteira_kms import _N, CarteiraKms, endereco_da_chave_publica

# Cabeçalho DER padrão de uma chave pública secp256k1 (SubjectPublicKeyInfo).
_SPKI = bytes.fromhex("3056301006072a8648ce3d020106052b8104000a034200")


def _der_int(n: int) -> bytes:
    b = n.to_bytes((n.bit_length() + 7) // 8 or 1, "big")
    if b[0] & 0x80:
        b = b"\x00" + b
    return b"\x02" + bytes([len(b)]) + b


class KmsFalso:
    def __init__(self, s_alto: bool = False) -> None:
        self._chave = keys.PrivateKey(Account.create().key)
        self.s_alto = s_alto  # força o "s alto" para testar a normalização
        self.pedidos: list[dict] = []

    @property
    def endereco(self) -> str:
        return self._chave.public_key.to_checksum_address()

    def get_public_key(self, KeyId):  # noqa: N803 (mesmo nome do boto3)
        return {"PublicKey": _SPKI + b"\x04" + self._chave.public_key.to_bytes()}

    def sign(self, KeyId, Message, MessageType, SigningAlgorithm):  # noqa: N803
        self.pedidos.append({"MessageType": MessageType, "SigningAlgorithm": SigningAlgorithm})
        assinatura = self._chave.sign_msg_hash(Message)
        r, s = assinatura.r, assinatura.s
        if self.s_alto:
            s = _N - s
        corpo = _der_int(r) + _der_int(s)
        return {"Signature": b"\x30" + bytes([len(corpo)]) + corpo}


DOMINIO = {
    "name": "USDC",
    "version": "2",
    "chainId": 84532,
    "verifyingContract": "0x036CbD53842c5426634e7929541eC2318f3dCF7e",
}
TIPOS = {"Teste": [{"name": "valor", "type": "uint256"}]}
MENSAGEM = {"valor": 30000}


def _recuperar(assinatura: bytes) -> str:
    msg = encode_typed_data(domain_data=DOMINIO, message_types=TIPOS, message_data=MENSAGEM)
    return Account.recover_message(msg, signature=assinatura)


def test_endereco_vem_da_chave_publica():
    kms = KmsFalso()
    assert CarteiraKms(kms, "alias/teste").address == kms.endereco


@pytest.mark.parametrize("s_alto", [False, True])
def test_assinatura_do_kms_vale_como_assinatura_ethereum(s_alto):
    kms = KmsFalso(s_alto=s_alto)
    carteira = CarteiraKms(kms, "alias/teste")

    assinatura = carteira.sign_typed_data(DOMINIO, TIPOS, "Teste", MENSAGEM)

    assert len(assinatura) == 65  # r (32) + s (32) + v (1)
    assert int.from_bytes(assinatura[32:64], "big") <= _N // 2  # sempre "s baixo"
    assert _recuperar(assinatura) == kms.endereco


def test_manda_so_o_resumo_para_o_kms():
    kms = KmsFalso()
    CarteiraKms(kms, "alias/teste").sign_typed_data(DOMINIO, TIPOS, "Teste", MENSAGEM)
    assert kms.pedidos == [{"MessageType": "DIGEST", "SigningAlgorithm": "ECDSA_SHA_256"}]


def test_recusa_chave_publica_estranha():
    with pytest.raises(ValueError):
        endereco_da_chave_publica(b"\x00" * 88)
