# Workshops · Agentic Payments · 2026-02

Repositório de exemplo da apresentação **"Boas práticas de desenvolvimento em 2026: a pipeline é a arquitetura"**.

> Se não está na pipeline, não é boa prática: é intenção.

O caso de exemplo é um sistema agente-para-agente (A2A) com Strands Agents no Amazon Bedrock AgentCore
Runtime. Antes dos agentes, este repositório monta os **portões de qualidade**: o que todo PR, escrito
por pessoas ou por agentes, precisa passar.

Veja [`docs/pipeline.md`](docs/pipeline.md) para o mapa slide → arquivo.

## Estrutura

```
.github/
  workflows/pr.yml          portão do PR: quality, infra (cdk-nag), semgrep, secrets, workflows, dependency-review
  workflows/pr-hygiene.yml  título do PR (Conventional Commits) e label de tamanho
  workflows/codeql.yml      CodeQL (TypeScript e Actions)
  dependabot.yml            npm + GitHub Actions, agrupado e com cooldown
  rulesets/main.json        regras da main como código (aplicar com scripts/apply-ruleset.sh)
  CODEOWNERS
.semgrep/                   regras Semgrep do projeto (+ fixture de teste)
.pre-commit-config.yaml     camada local
infra/                      CDK em TypeScript (+ cdk-nag)
agents/                     agentes Strands / A2A (próximo passo)
docs/pipeline.md
```

## Começando

Requisitos: Node 24 (`.nvmrc`), [uv](https://docs.astral.sh/uv/) para o pre-commit.

```bash
cd infra && npm ci && cd ..
uvx pre-commit install            # hooks de pre-commit e commit-msg

cd infra
npm run check                     # o mesmo que a CI roda: format, lint, tipos, testes, synth + cdk-nag
```

Rodar Semgrep localmente:

```bash
uvx semgrep scan --metrics=off --config p/default --config .semgrep/
uvx semgrep --test .semgrep/      # testa as regras customizadas
```
