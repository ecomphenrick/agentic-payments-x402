# A pipeline é a arquitetura: onde cada camada vive neste repositório

Mapa entre a apresentação *"Boas práticas de desenvolvimento em 2026: a pipeline é a arquitetura"*
e os arquivos deste repositório.

| Camada (slide)               | O que garante                                         | Onde está                                                                                 |
| ---------------------------- | ----------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| 1 · Local                    | formatação, lint, tipos, segredos antes do push        | [`.pre-commit-config.yaml`](../.pre-commit-config.yaml)                                   |
| 2 · Portão do PR             | lint, tipos, testes + cobertura, synth                 | [`pr.yml`](../.github/workflows/pr.yml) jobs `quality` e `infra`                          |
| 2 · Título do PR             | Conventional Commits                                   | [`pr-hygiene.yml`](../.github/workflows/pr-hygiene.yml) job `pr-title`                    |
| 2 · Tamanho do PR            | label `size/*`, só aviso                               | [`pr-hygiene.yml`](../.github/workflows/pr-hygiene.yml) job `pr-size`                     |
| 2 · Regras de merge          | checks obrigatórios, 1 aprovação, CODEOWNERS           | [`rulesets/main.json`](../.github/rulesets/main.json), [`CODEOWNERS`](../.github/CODEOWNERS) |
| 3A · Dependências            | PRs agrupados, cooldown, security imediato             | [`dependabot.yml`](../.github/dependabot.yml), [`infra/.npmrc`](../infra/.npmrc), job `dependency-review` |
| 3B · cdk-nag                 | segurança da infra no synth                            | [`infra/bin/app.ts`](../infra/bin/app.ts), [`infra/test/nag.test.ts`](../infra/test/nag.test.ts) |
| 3C · SAST                    | Semgrep em todo PR, CodeQL                             | job `semgrep`, [`.semgrep/`](../.semgrep/), [`codeql.yml`](../.github/workflows/codeql.yml) |
| 3C · Segredos                | gitleaks local e na CI                                 | pre-commit `gitleaks`, job `secrets`                                                      |
| CI como superfície de ataque | actions por SHA, permissões mínimas, sem injeção       | job `workflows` (zizmor), `permissions:` em cada workflow                                 |
| 4 · Review                   | humano hoje; agente depois                             | [`pull_request_template.md`](../.github/pull_request_template.md) · *próximo passo*       |
| 5 · Deploy                   | synth → staging → produção, só da main                 | *próximo passo*                                                                           |

## Checks obrigatórios

Os nomes abaixo são os `context` exigidos pelo ruleset. Renomear um job quebra o merge: mude os dois juntos.

| Check               | Ferramenta                                               | Bloqueia?                    |
| ------------------- | -------------------------------------------------------- | ---------------------------- |
| `quality`           | Prettier · ESLint (`strictTypeChecked`) · `tsc --noEmit` · Vitest com cobertura ≥ 80% | Sim |
| `infra`             | `cdk synth` com cdk-nag `AwsSolutionsChecks`             | Sim                          |
| `semgrep`           | `p/default` + regras de `.semgrep/`                      | Só severidade `ERROR`        |
| `secrets`           | gitleaks no histórico                                    | Sim                          |
| `workflows`         | zizmor                                                   | Sim                          |
| `dependency-review` | dependência nova com vulnerabilidade                     | Só `high` ou acima           |
| `pr-title`          | Conventional Commits                                     | Sim                          |
| `pr-size`           | label de tamanho                                         | Não, só aviso                |
| `codeql (...)`      | CodeQL `security-extended`                               | Ainda não (semana 4)         |

## Exceções: sempre no código, sempre com motivo

- **cdk-nag** (v3): `Validations.of(construct).acknowledge({ id: 'AwsSolutions-IAM5[Resource::...]', reason })`.
  Prefira o ID granular (`RuleId[FindingId]`): o ID base suprime todos os achados da regra no construct.
  Exemplo real em [`a2a-agents-stack.ts`](../infra/lib/a2a-agents-stack.ts).
  > A apresentação mostra a API v2 (`NagSuppressions.add_resource_suppressions`). Na v3 ela foi removida
  > em favor do mecanismo nativo do CDK; a ideia é a mesma.
- **Semgrep**: `// nosemgrep: <rule-id>` na linha, com um comentário explicando o porquê.
- **zizmor**: `# zizmor: ignore[<audit>]` com justificativa, como em `pr-hygiene.yml`.

Toda exceção passa por review; `CODEOWNERS` exige dono para `.github/`, `.semgrep/` e `infra/`.

## Supply chain

- Lockfile commitado, `npm ci --ignore-scripts` na CI.
- [`infra/.npmrc`](../infra/.npmrc): versões exatas, sem scripts de instalação (vetor do worm Shai-Hulud),
  e `min-release-age=3` para não resolver versões publicadas há menos de 3 dias.
- Dependabot: CDK + cdk-nag num grupo só (mudam juntos), minor/patch agrupados por semana,
  cooldown de 7 dias (14 para major). Security updates não esperam.
- Actions fixadas por SHA (com a tag em comentário, que o Dependabot atualiza), imagem do Semgrep fixada por digest.

## Ativando no GitHub (uma vez)

1. Aplicar o ruleset: `./scripts/apply-ruleset.sh` (precisa de admin; depois de o primeiro PR rodar os checks).
2. Settings → Code security: ligar **Dependabot alerts/security updates**, **Secret scanning** e **Push protection**.
3. Settings → General → Pull Requests: permitir só *squash merge* (o título do PR vira a mensagem do commit).

O ruleset dá bypass a admins só via PR (`bypass_mode: pull_request`), para um mantenedor sozinho conseguir
fazer merge. Com mais pessoas no time, remova o bypass.

## Plano de adoção (slide 13)

- [x] Semana 1 · Portão do PR: ruleset, CODEOWNERS, lint, tipos e testes obrigatórios
- [x] Semana 2 · Dependências: Dependabot com agrupamento e cooldown; actions por SHA
- [x] Semana 3 · Infra e SAST: cdk-nag no synth; Semgrep; push protection *(ligar nas Settings)*
- [ ] Semana 4 · Endurecer: CodeQL obrigatório; teste de contrato A2A *(quando houver agentes)*
- [ ] Depois: review por agente, fase 1 (só comenta)
