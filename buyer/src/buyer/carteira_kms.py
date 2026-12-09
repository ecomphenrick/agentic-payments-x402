"""Carteira do buyer com a chave privada DENTRO do AWS KMS.

A chave (curva secp256k1, a mesma do Ethereum/Base) é gerada pelo KMS e nunca
sai de lá. Este módulo só:
  1. pede ao KMS a chave PÚBLICA e calcula o endereço da carteira;
  2. pede ao KMS para ASSINAR o resumo (hash) de uma autorização de pagamento
     e converte a assinatura para o formato que a Ethereum espera.

Implementa o "ClientEvmSigner" do SDK x402 (propriedade `address` e método
`sign_typed_data`), então o SDK usa esta carteira como usaria uma chave local.
"""

from typing import Any

from eth_account.messages import encode_typed_data
from eth_keys import keys
from eth_utils import keccak, to_checksum_address

# Ordem da curva secp256k1 (constante pública da curva).
_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141


def endereco_da_chave_publica(der: bytes) -> str:
    """O KMS devolve a chave pública em DER; os 65 bytes finais são 04 || X || Y.

    Endereço Ethereum = últimos 20 bytes do keccak256(X || Y).
    """
    ponto = der[-65:]
    if ponto[0] != 0x04:
        raise ValueError("chave pública inesperada (esperava ponto não comprimido)")
    return to_checksum_address(keccak(ponto[1:])[-20:])


def _ler_der(assinatura: bytes) -> tuple[int, int]:
    """O KMS devolve a assinatura em DER: 30 len 02 len(r) r 02 len(s) s."""
    if assinatura[0] != 0x30 or assinatura[2] != 0x02:
        raise ValueError("assinatura DER inválida")
    tam_r = assinatura[3]
    r = int.from_bytes(assinatura[4 : 4 + tam_r], "big")
    pos = 4 + tam_r
    if assinatura[pos] != 0x02:
        raise ValueError("assinatura DER inválida")
    tam_s = assinatura[pos + 1]
    s = int.from_bytes(assinatura[pos + 2 : pos + 2 + tam_s], "big")
    return r, s


def _hash_typed_data(domain: Any, types: dict, message: dict) -> bytes:
    """O resumo (32 bytes) que é de fato assinado num pagamento x402 (EIP-712)."""
    dominio = domain
    if not isinstance(domain, dict):  # TypedDataDomain do SDK x402
        dominio = {
            "name": domain.name,
            "version": domain.version,
            "chainId": domain.chain_id,
            "verifyingContract": domain.verifying_contract,
        }
    tipos = {
        nome: [c if isinstance(c, dict) else {"name": c.name, "type": c.type} for c in campos]
        for nome, campos in types.items()
    }
    msg = encode_typed_data(domain_data=dominio, message_types=tipos, message_data=message)
    return keccak(b"\x19" + msg.version + msg.header + msg.body)


class CarteiraKms:
    """Assinador x402 que usa o KMS. Nenhuma chave privada passa por aqui."""

    def __init__(self, kms_client: Any, key_id: str) -> None:
        self._kms = kms_client
        self._key_id = key_id
        der = kms_client.get_public_key(KeyId=key_id)["PublicKey"]
        self._endereco = endereco_da_chave_publica(der)

    @property
    def address(self) -> str:
        return self._endereco

    def assinar_hash(self, resumo: bytes) -> bytes:
        """Pede ao KMS para assinar 32 bytes; devolve r || s || v (65 bytes)."""
        resposta = self._kms.sign(
            KeyId=self._key_id,
            Message=resumo,
            MessageType="DIGEST",  # já mandamos o hash pronto (keccak), não o texto
            SigningAlgorithm="ECDSA_SHA_256",
        )
        r, s = _ler_der(resposta["Signature"])
        # A Ethereum só aceita o "s baixo" (EIP-2); o KMS pode devolver qualquer um.
        if s > _N // 2:
            s = _N - s
        # O KMS não diz o "v" (recovery id): testamos 0 e 1 e vemos qual
        # recupera o nosso endereço.
        for v in (0, 1):
            pub = keys.Signature(vrs=(v, r, s)).recover_public_key_from_msg_hash(resumo)
            if pub.to_checksum_address() == self._endereco:
                return r.to_bytes(32, "big") + s.to_bytes(32, "big") + bytes([v + 27])
        raise RuntimeError("a assinatura do KMS não corresponde ao endereço da carteira")

    def sign_typed_data(
        self, domain: Any, types: dict, primary_type: str, message: dict[str, Any]
    ) -> bytes:
        return self.assinar_hash(_hash_typed_data(domain, types, message))


def main() -> None:
    """`uv run python -m buyer.carteira_kms`: mostra o endereço e faz um teste de assinatura.

    Por padrão usa a chave do buyer; para outra chave (ex.: a do seller):
    `KMS_KEY_ID=alias/agentic-payments-x402-seller uv run python -m buyer.carteira_kms`.

    O teste assina uma mensagem de exemplo (NÃO é pagamento, nada é enviado
    à blockchain) e confere que a assinatura recupera o mesmo endereço.
    """
    import os

    import boto3
    from eth_account import Account

    key_id = os.environ.get("KMS_KEY_ID", "alias/agentic-payments-x402-buyer")
    sessao = boto3.Session(
        profile_name=os.environ.get("AWS_PROFILE", "desafio-1"), region_name="us-east-1"
    )
    carteira = CarteiraKms(sessao.client("kms"), key_id)
    print(f"Endereço da carteira (público): {carteira.address}")

    dominio = {"name": "Teste", "version": "1", "chainId": 84532}
    tipos = {"Teste": [{"name": "texto", "type": "string"}]}
    mensagem = {"texto": "teste de assinatura do KMS (não é pagamento)"}
    assinatura = carteira.sign_typed_data(dominio, tipos, "Teste", mensagem)
    recuperado = Account.recover_message(
        encode_typed_data(domain_data=dominio, message_types=tipos, message_data=mensagem),
        signature=assinatura,
    )
    print(f"Assinatura de teste recupera: {recuperado}")
    print("OK: o KMS assinou como esta carteira." if recuperado == carteira.address else "ERRO")


if __name__ == "__main__":
    main()
