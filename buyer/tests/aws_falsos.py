"""Tabela DynamoDB de mentira (moto), igual à criada pelo CDK."""

import boto3
from moto import mock_aws


def criar_tabela():
    dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
    return dynamodb.create_table(
        TableName="tarefas",
        KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"},
                   {"AttributeName": "sk", "KeyType": "RANGE"}],
        AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"}
                              for n in ("pk", "sk", "usuario", "criada_em")],
        GlobalSecondaryIndexes=[{
            "IndexName": "por_usuario",
            "KeySchema": [{"AttributeName": "usuario", "KeyType": "HASH"},
                          {"AttributeName": "criada_em", "KeyType": "RANGE"}],
            "Projection": {"ProjectionType": "ALL"},
        }],
        BillingMode="PAY_PER_REQUEST",
    )  # fmt: skip


__all__ = ["criar_tabela", "mock_aws"]
