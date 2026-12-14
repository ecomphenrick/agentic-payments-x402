# Viabilidade econômica

Simulação de **um endpoint na Base Mainnet**: `POST /rede-expressa/cotacoes` a **0,03 USDC por consulta**, em dois volumes mensais (1.000 e 100.000 consultas). As compras da demo acontecem na Base Sepolia (USDC de teste); aqui os valores são de produção. Região AWS: **us-east-1**. Preços consultados em 13–14/12/2026.

## Resultado

| | 1.000 consultas/mês | 100.000 consultas/mês |
| --- | ---: | ---: |
| Receita (0,03 USDC ≈ US$ 0,03) | US$ 30,00 | US$ 3.000,00 |
| Liquidação (facilitador CDP) | US$ 0,00 | US$ 99,00 |
| AWS (API Gateway, Lambda, logs) | US$ 0,02 | US$ 1,63 |
| Dados (licença, fixo) | US$ 20,00 | US$ 20,00 |
| **Custo total do seller** | **US$ 20,02** | **US$ 120,63** |
| **Resultado do seller** | **+US$ 9,98** | **+US$ 2.879,37** |
| **Preço de equilíbrio por consulta** | **US$ 0,0200** | **US$ 0,0012** |

Leitura: com 1.000 consultas o endpoint quase só paga a licença de dados (o preço de 0,03 fica 50% acima do equilíbrio de 0,02). Com 100.000, o custo por consulta cai para cerca de US$ 0,0012 e a margem passa de 95%. O que pesa é o custo fixo dos dados; a liquidação só aparece acima da franquia do CDP, e a AWS fica em centavos.

## Custos do seller (por venda)

| Item | Cálculo | Por venda |
| --- | --- | ---: |
| Liquidação (CDP) | 1.000 grátis/mês; depois US$ 0,001 por transação onchain (o gás da Base está incluso, quem envia é o facilitador) | US$ 0 ou 0,001 |
| API Gateway HTTP | 2 requisições (402 + pedido pago) × US$ 1,00/milhão | US$ 0,000002 |
| Lambda (x86, 512 MB) | 2 invocações × US$ 0,20/milhão + 0,775 GB-s × US$ 0,0000166667 (o pedido pago espera ~1,5 s pelo verify/settle) | US$ 0,000013 |
| Logs (CloudWatch) | ~2 KB × US$ 0,50/GB | US$ 0,000001 |
| Dados | fixo, US$ 20/mês (hipótese) | — |

## Custos do buyer (por tarefa do agente)

| Item | Cálculo | Por tarefa |
| --- | --- | ---: |
| Consultas x402 | média medida na avaliação dos 20 casos (0,49 USDC ÷ 20) | US$ 0,0245 |
| Inferência (Bedrock, Claude Haiku 4.5) | ~10.000 tokens de entrada × US$ 1/milhão + ~1.000 de saída × US$ 5/milhão (hipótese: 3 a 5 rodadas com ferramentas) | US$ 0,0150 |
| Custódia (KMS) | ~1,5 assinatura × US$ 0,15/10.000 (assimétrica, fora da franquia) + chave a US$ 1/mês | US$ 0,00002 + US$ 1/mês |
| AWS (API, worker, DynamoDB) | worker 512 MB × ~15 s; ~33 chamadas à API (criar + acompanhar); ~20 escritas e ~40 leituras no DynamoDB | US$ 0,0002 |
| **Total** | | **≈ US$ 0,040** |

| | 1.000 tarefas/mês | 100.000 tarefas/mês |
| --- | ---: | ---: |
| Custo do buyer | US$ 40,70 | US$ 3.970,82 |

O custo do agente por envio (cerca de US$ 0,04) é pequeno perto do que ele economiza: nos 20 casos da avaliação, o custo do frete por envio no prazo caiu de R$ 179,08 (sempre expressa) para R$ 103,26 com o agente, cerca de R$ 75,82 por envio.

## Hipóteses

- 1 USDC = US$ 1.
- Licença de dados de frete e pontualidade: US$ 20/mês (fictícia; na demo os dados são simulados).
- Uma consulta paga = uma liquidação onchain (esquema `exact`). Com `batch-settlement` do CDP, várias consultas dividiriam uma transação, reduzindo o custo de liquidação.
- Sem franquias gratuitas da AWS (contas novas têm, mas não duram para sempre); com elas, o custo AWS nos dois volumes seria praticamente zero.
- Liquidação própria (sem facilitador): o seller pagaria o gás de cada `transferWithAuthorization` na Base, tipicamente cerca de US$ 0,01 (taxa de execução na L2 + publicação na L1), ou seja, 10 vezes a tarifa do CDP acima da franquia, além de manter ETH e infraestrutura de envio.
- Tokens por tarefa estimados pelo tamanho das instruções, das ferramentas e de 3 a 5 rodadas; não foram medidos por tarefa.

## Fontes

- [CDP x402 Facilitator: preços](https://docs.cdp.coinbase.com/x402/seller/facilitator) (1.000 transações grátis/mês; US$ 0,001 depois; gás incluso) e [FAQ](https://docs.cdp.coinbase.com/x402/support/faq)
- [Base: taxas de rede](https://docs.base.org/chain/fees) (taxa de execução L2 + taxa de segurança L1) e [comparativo de taxas de transferência de USDC](https://eco.com/support/en/articles/15247704) (Base ≈ US$ 0,01)
- [AWS KMS: preços](https://aws.amazon.com/kms/pricing/) (US$ 1/chave/mês; US$ 0,15 por 10.000 assinaturas ECC)
- [AWS Lambda: preços](https://aws.amazon.com/lambda/pricing/) (US$ 0,20/milhão de requisições; US$ 0,0000166667 por GB-s, x86, us-east-1)
- [Amazon API Gateway: preços](https://aws.amazon.com/api-gateway/pricing/) (HTTP API: US$ 1,00/milhão até 300 milhões)
- [Amazon DynamoDB sob demanda](https://builder.aws.com/content/3KlSd7COLOAukLb2mPBFp3zN2dI/design-dynamodb-to-stay-in-the-always-free-tier) (US$ 0,625/milhão de escritas, US$ 0,125/milhão de leituras, us-east-1)
- [Claude Haiku 4.5 no Bedrock](https://custom.typingmind.com/tools/estimate-llm-usage-costs/amazon-bedrock/anthropic-claude-haiku-4-5-20251001-v1-0) (US$ 1/milhão de tokens de entrada, US$ 5/milhão de saída)
