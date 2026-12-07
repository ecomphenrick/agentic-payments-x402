"""Cria a carteira de TESTE do buyer direto no AWS Secrets Manager.

A chave privada é gerada na memória e enviada direto ao Secrets Manager: ela nunca é
impressa, gravada em arquivo, colocada em variável de ambiente nem commitada.
Só o endereço (que é público) aparece na tela.

Se o segredo já existir, o Secrets Manager recusa e nada é sobrescrito.

Uso (depois de `aws sso login --profile desafio-1`):
    uv run --no-project --with eth-account --with boto3 python scripts/criar_carteira.py
"""

import argparse

import boto3
from eth_account import Account


def main() -> None:
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--nome", default="agentic-payments-x402/buyer-wallet")
    args.add_argument("--perfil", default="desafio-1")
    args.add_argument("--regiao", default="us-east-1")
    a = args.parse_args()

    secrets = boto3.Session(profile_name=a.perfil, region_name=a.regiao).client("secretsmanager")
    conta = Account.create()
    secrets.create_secret(
        Name=a.nome,
        Description="Chave privada da carteira de TESTE do buyer (Base Sepolia). Sem valor real.",
        SecretString="0x" + bytes(conta.key).hex(),
        Tags=[
            {"Key": "projeto", "Value": "agentic-payments-x402"},
            {"Key": "rede", "Value": "base-sepolia"},
        ],
    )
    print(f"Carteira criada no segredo '{a.nome}'.")
    print(f"Endereço (público): {conta.address}")


if __name__ == "__main__":
    main()
