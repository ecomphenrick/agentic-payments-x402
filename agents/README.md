# agents

Ainda vazio. Aqui vão entrar os agentes (Strands Agents + A2A no Bedrock AgentCore Runtime):
orquestrador e especialistas, cada um com seu agent card em `/.well-known/agent-card.json`.

Antes de criar o primeiro agente, os portões de qualidade já estão prontos (veja
[`docs/pipeline.md`](../docs/pipeline.md)). Quando o código chegar, cada agente ganha:

- lint, tipos e testes no job `quality`
- teste de contrato A2A (sobe o servidor na porta 9000 e valida o agent card)
- papel IAM próprio em `infra/`, com menor privilégio, vigiado por cdk-nag e Semgrep
