# Instruções para agentes de código (Claude Code e similares)

Este repositório é **público**. Responda e escreva comentários, logs, mensagens e
documentação em **português do Brasil**.

## O que é o projeto

Desafio "Agentic Payments com x402", trilha **Logística**: uma loja de Feira de
Santana (BA) escolhe a transportadora para trazer mercadorias de outras cidades.

- `seller/`: API FastAPI que vende dados fictícios de frete. `GET /ofertas` é
  grátis; `POST /rede-economica/cotacoes` (0,01 USDC), `POST /rede-expressa/cotacoes`
  (0,03) e `GET /historico/pontualidade` (0,02) são protegidas por **x402 v2** na
  **Base Sepolia** (`eip155:84532`, USDC de teste).
- `buyer/`: agente (Amazon Bedrock, Converse API com ferramentas) que decide se
  compra dados, com **teto de gasto por tarefa** e carteira com chave no **AWS KMS**.
- `infra/`: CDK em TypeScript (deploy é sempre manual).

Fluxo de uma compra no buyer: `agente.py` → `pagador.py` (ofertas → 402 →
`validacoes.py` → reserva em `orcamento.py` → assinatura em `carteira_kms.py` →
reenvio com `PAYMENT-SIGNATURE` → recibo `PAYMENT-RESPONSE` → confirma ou libera)
→ cada etapa em `historico.py`.

## Regras que não podem ser quebradas

1. **Nunca** coloque segredo no repositório, em prompts, em logs ou em
   mensagens de commit: chave privada, credencial AWS, chave de API (ex.: CDP),
   token, cabeçalho `PAYMENT-SIGNATURE`. Use valores fictícios em exemplos.
2. A chave privada do buyer **existe só no AWS KMS**. Não crie carteira local,
   não exporte chave, não leia chave de variável de ambiente ou arquivo.
3. Só **Base Sepolia** e **USDC de teste**. Não adicione Base Mainnet nem torne a
   rede configurável.
4. **O teto de gasto só vem do backend** (`--teto`/`BUYER_TETO_USDC`, na AWS a
   configuração da tarefa). Nenhuma ferramenta do agente, mensagem do chat ou
   argumento do modelo pode alterá-lo. Teto ausente ou inválido = nenhuma compra
   (falha fechada). Teto 0 desativa compras.
5. Toda validação (rede, ativo, destinatário, valor, saldo) acontece **antes** de
   assinar. Não adicione caminho que assine sem passar pelo `Pagador`.
6. **Deploy só manual** (`cdk deploy` no terminal). Proibido deploy por CI/CD,
   inclusive por botão ou aprovação manual. Não apague a stack `CDKToolkit`.
7. Não rode comandos que gastem dinheiro ou toquem na AWS sem o humano pedir.

## Como trabalhar

- Python 3.13 com `uv`. Em `seller/` ou `buyer/`:
  ```bash
  uv sync
  uv run ruff format
  uv run ruff check
  uv run pytest -v
  ```
- Testes **não** usam rede, AWS nem dinheiro: seller/facilitador/KMS/Bedrock são
  falsos (`httpx.MockTransport`, `KmsFalso`, `BedrockFalso`). Mantenha assim.
  Todo comportamento de dinheiro (teto, reserva, bloqueio) precisa de teste.
- Valores de USDC são **inteiros em unidades** (6 casas: 0,01 = 10000). Não use
  `float` para dinheiro.
- Antes de usar uma API do SDK x402, leia o código instalado em `.venv` (o SDK
  muda rápido; não confie em tutorial).
- Git: branch → commits em Conventional Commits → PR → todos os checks verdes →
  squash merge. O pre-commit roda gitleaks, detect-private-key, ruff, zizmor etc.

## Rodar localmente

Veja `.env.example` (só valores fictícios). As variáveis são lidas do ambiente;
para carregar um `.env` local (ignorado pelo Git) no Git Bash:
`set -a; source .env; set +a`.

```bash
# terminal 1
cd seller && uv run seller
# terminal 2 (precisa de login: aws sso login --profile SEU-PERFIL)
cd buyer && uv run buyer "Preciso trazer 10 kg de Salvador até terça 12h" --teto 0.05
```
