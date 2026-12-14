# Agentic Payments com x402 · agente de frete

Agente de IA que escolhe a transportadora para uma loja de **Feira de Santana (BA)** trazer mercadorias de outras cidades e **compra informação paga por consulta** via **x402** (HTTP 402) quando ela muda a decisão, sem nunca passar de um **teto de gasto definido fora do chat**. O repositório tem os dois lados: quem vende os dados (`seller/`) e o agente com carteira que compra (`buyer/`). Pagamentos em **USDC de teste na Base Sepolia**; dados de negócio fictícios.

**Trilha:** Logística. **KPI:** custo médio do frete por envio que atende ao prazo.

## Sumário

1. [Como funciona](#como-funciona)
2. [Ambiente e AWS](#ambiente-e-aws)
3. [Integração x402](#integração-x402)
4. [Teste de acesso](#teste-de-acesso)
5. [Carteira e orçamento](#carteira-e-orçamento)
6. [Cenários](#cenários)
7. [KPI](#kpi)
8. [Viabilidade econômica](#viabilidade-econômica)
9. [Pipeline e segurança do repositório](#pipeline-e-segurança-do-repositório)
10. [Limitações conhecidas](#limitações-conhecidas)

## Como funciona

| Peça | Papel |
| --- | --- |
| `seller/` | API FastAPI + SDK x402 2.30. `GET /ofertas` é grátis (preço, cobertura e atualização de cada consulta + resumo por faixas). Três rotas pagas: `POST /rede-economica/cotacoes` (0,01 USDC), `POST /rede-expressa/cotacoes` (0,03), `GET /historico/pontualidade` (0,02). Rede fixa: `eip155:84532`. |
| `buyer/` | Agente (Amazon Bedrock, Converse API com ferramentas, Claude Haiku 4.5) + **Pagador**, o único caminho para gastar: valida o 402, reserva no orçamento, assina no **AWS KMS** e confirma ou libera a reserva pelo recibo. |
| Facilitador | `https://x402.org/facilitator` confere a autorização (verify) e envia a transação (settle), pagando o gás. O buyer só fala com o seller. |
| `infra/` | AWS CDK (TypeScript) + cdk-nag: Lambdas, API Gateway, DynamoDB, Cognito. **Deploy só manual.** |
| `frontend/` | Login no Cognito (código + PKCE), pedido, teto em "Opções avançadas", resultado e detalhes de cada compra. Roda local (`localhost:8000`). |

Fluxo de uma compra: o modelo pede uma ferramenta paga → o Pagador faz o pedido e recebe **402** com o "boleto" (`PAYMENT-REQUIRED`) → **valida** rede, ativo, destinatário e valor contra `/ofertas` e o saldo → **reserva** → **assina** no KMS (EIP-712 `transferWithAuthorization`) → reenvia com `PAYMENT-SIGNATURE` → o seller chama verify e settle no facilitador → recibo `PAYMENT-RESPONSE` com o hash → **confirma** a reserva (ou libera, se recusado). Tudo que pode bloquear acontece antes da assinatura.

Na AWS:

```
Navegador (localhost:8000) ──login Cognito (só convidados)──► token de acesso
   │ POST/GET /tarefas  (JWT obrigatório; sem token = 401)
   ▼
API do buyer (API Gateway + Lambda) ──► DynamoDB (tarefas, orçamento, histórico)
   │ dispara assíncrono
   ▼
Worker (Lambda, até 2 min): agente + Bedrock + KMS (única role que pode assinar)
   │ pedidos x402 (sem login)
   ▼
API do seller (API Gateway + Lambda) ──► facilitador x402.org ──► Base Sepolia
```

Instruções para agentes de código: [`CLAUDE.md`](CLAUDE.md). Configuração de exemplo (valores fictícios): [`.env.example`](.env.example).

## Ambiente e AWS

### Requisitos

Python 3.13 com [uv](https://docs.astral.sh/uv/), Node 24 (`.nvmrc`), AWS CLI v2 com SSO, Git Bash (no Windows). Para pagar: uma chave KMS `ECC_SECG_P256K1` / `SIGN_VERIFY` (alias `alias/agentic-payments-x402-buyer`) com USDC de teste da [faucet da Circle](https://faucet.circle.com/) e acesso ao modelo no Bedrock.

### A partir de um clone limpo

```bash
git clone https://github.com/ecomphenrick/agentic-payments-x402.git && cd agentic-payments-x402
uvx pre-commit install

cd seller && uv sync && uv run pytest -q && cd ..     # 34 testes
cd buyer  && uv sync && uv run pytest -q && cd ..     # 106 testes
cd infra  && npm ci && npm run check && cd ..         # format, lint, tipos, 14 testes, synth + cdk-nag
```

Nenhum teste usa rede, AWS ou dinheiro: seller, facilitador, KMS, Bedrock e DynamoDB são falsos nos testes.

### Rodar local (seller + agente pela CLI)

```bash
# terminal 1
cd seller && SELLER_PAY_TO=0xENDERECO-DO-SELLER uv run seller
# terminal 2
aws sso login --profile SEU-PERFIL
cd buyer && AWS_PROFILE=SEU-PERFIL BEDROCK_MODEL_ID=us.anthropic.claude-haiku-4-5-20251001-v1:0 \
  uv run buyer "Preciso trazer 10 kg (0,05 m³) de Salvador até quarta 12h" --teto 0.05
```

Sem `--teto` (ou com valor inválido) a CLI sai antes de criar agente, carteira ou HTTP.

### Deploy manual na AWS

O deploy é **sempre manual, pelo terminal**. Os workflows do GitHub só fazem lint, testes e build (`cdk synth`) e não têm credencial da AWS.

```bash
aws sso login --profile SEU-PERFIL && export AWS_PROFILE=SEU-PERFIL
# 1. empacota as Lambdas (sem Docker) e roda cdk deploy; o CDK mostra as mudanças de IAM e pede "y"
SELLER_PAY_TO=0xENDERECO-DO-SELLER bash infra/scripts/deploy.sh
# 2. só a role do worker pode assinar com a chave do buyer
bash infra/scripts/restringir-chave.sh
# 3. convidar um usuário (cadastro público desabilitado)
aws cognito-idp admin-create-user --user-pool-id SEU-USER-POOL-ID --username SEU-EMAIL \
  --user-attributes Name=email,Value=SEU-EMAIL Name=email_verified,Value=true --desired-delivery-mediums EMAIL
# 4. frontend local apontando para a AWS
bash infra/scripts/config-frontend.sh
cd frontend && uv run --no-project python -m http.server 8000     # abrir http://localhost:8000
```

O ARN da chave e o endereço do seller entram só na linha de comando do deploy (nunca no Git). Sem eles o deploy é recusado. O seller recusa o endereço zero.

### Acionar com os serviços locais desligados

Com o seller local e a CLI desligados, tudo roda na AWS: o site (`localhost:8000`, só arquivos estáticos) chama a API do buyer na AWS; o worker chama o seller na AWS. Também é possível chamar a API direto:

```bash
curl -X POST "$URL_API_BUYER/tarefas" -H "authorization: Bearer $TOKEN_DE_ACESSO" \
  -H "content-type: application/json" -d '{"pedido":"...","teto_usdc":"0.05"}'
curl "$URL_API_BUYER/tarefas/ID-DA-TAREFA" -H "authorization: Bearer $TOKEN_DE_ACESSO"
```

Remover tudo depois: `cd infra && npx cdk destroy AgenticPaymentsX402` (não apagar a stack `CDKToolkit`) e agendar a exclusão das chaves KMS.

## Integração x402

**Ofertas 402 das três rotas** (seller na AWS e local, sem pagamento): as três respondem `HTTP/1.1 402 Payment Required` com o cabeçalho `PAYMENT-REQUIRED`. O boleto da expressa, decodificado:

```json
{
  "x402Version": 2,
  "resource": { "url": ".../rede-expressa/cotacoes", "mimeType": "application/json" },
  "accepts": [{
    "scheme": "exact", "network": "eip155:84532",
    "asset": "0x036CbD53842c5426634e7929541eC2318f3dCF7e",
    "amount": "30000", "payTo": "0xB343c0Dd9217868cA89b2a5d6956c248e82dfa2a",
    "maxTimeoutSeconds": 300, "extra": { "name": "USDC", "version": "2" }
  }]
}
```

Valores: econômica `10000` (0,01), expressa `30000` (0,03), pontualidade `20000` (0,02), em unidades de USDC (6 casas).

**Primeira compra confirmada na Base Sepolia** (13/12/2026, cotação econômica, 0,01 USDC de teste): [0xddd3ca3a…0834](https://sepolia.basescan.org/tx/0xddd3ca3aa930dc8192f24018aced017b171ba46d6b9fc771cdf79cb63c420834), status Success, 0,01 USDC do buyer `0x35D6…E364` para o seller `0xB343…fa2a`; o gás foi pago pelo facilitador. Dado entregue ao buyer:

```json
{"origem": "Salvador", "destino": "Feira de Santana", "peso_taxavel_kg": "15.00",
 "cotacoes": [{"transportadora": "TransSertão", "preco_frete_brl": "31.47", "prazo_dias_uteis": 2},
              {"transportadora": "Rodo Recôncavo", "preco_frete_brl": "32.13", "prazo_dias_uteis": 2}]}
```

No log do seller a venda aparece só depois da liquidação: `cotação gerada (liquidação pendente)` → `settle 200` → `venda confirmada valor=10000 … tx=0x…`.

## Teste de acesso

Executado na AWS em 14/12/2026:

1. **Sem token:** `POST /tarefas` direto na API do buyer → `HTTP/1.1 401 Unauthorized` (`{"message":"Unauthorized"}`), recusado pelo próprio API Gateway antes da Lambda. A contagem de itens na tabela de tarefas continuou **0**: nenhuma tarefa criada, nenhuma compra iniciada.
2. **Com token de uma conta convidada** (login no Cognito pelo frontend): a tarefa foi criada (`202`), o worker executou o agente e a tarefa ficou `concluida` (cenários abaixo).

Só o token de **acesso** é aceito (as rotas exigem o escopo `openid`, que o token de identidade não tem). Cada usuário só vê as próprias tarefas.

## Carteira e orçamento

**Custódia.** A carteira do buyer é uma chave `ECC_SECG_P256K1` no **AWS KMS**; a chave privada nunca saiu do KMS (não existe em arquivo, variável, Git, prompt ou log). O código manda só o resumo EIP-712 para o KMS (`Sign`, `ECDSA_SHA_256`, `MessageType=DIGEST`) e converte a assinatura para o formato do Ethereum (`r‖s‖v`, "s baixo").

**Quem pode assinar.** A política da chave tem uma **negação explícita de `kms:Sign` para todos, exceto a role do worker** (`infra/scripts/restringir-chave.sh`):

```json
{ "Sid": "SoOWorkerAssina", "Effect": "Deny", "Principal": "*", "Action": "kms:Sign", "Resource": "*",
  "Condition": { "StringNotEquals": { "aws:PrincipalArn": "arn:aws:iam::CONTA:role/AgenticPaymentsX402-WorkerServiceRole…" } } }
```

Prova: depois da restrição, o administrador da conta (SSO `AlunoAdmin`) recebeu `AccessDeniedException … not authorized to perform: kms:Sign … with an explicit deny in a resource-based policy`. A administração da chave continua com a conta. **Auditoria:** cada assinatura gera um evento `Sign` no CloudTrail (quem, quando, qual chave).

**Teto fora do chat.** O teto de cada tarefa vem do backend: `--teto` na CLI, ou o campo "Opções avançadas" do frontend, validado pela API (separado do texto do pedido). Nenhuma ferramenta do agente tem campo de teto; argumentos inventados pelo modelo são descartados. Teto ausente ou inválido = nenhuma compra; teto 0 desativa compras. Disponível = teto − gastos confirmados − reservas pendentes. Na AWS a reserva é uma escrita condicional atômica no DynamoDB, então compras simultâneas não passam do teto.

**Registros (AWS, 14/12/2026, tarefa com teto 0,03 configurado em "Opções avançadas"):**

| Compra | Status | Valor | Registro |
| --- | --- | --- | --- |
| Cotação expressa | **autorizada** e liquidada | 0,03 | [0x705fc522…38eb](https://sepolia.basescan.org/tx/0x705fc522057ff592d41f91442fc34b989127fb4623315a3e982a34d0430b38eb) |
| Pontualidade | **bloqueada antes de assinar** | 0,02 | `validação reprovada antes de assinar (orçamento: 0.02 USDC (disponível 0))` |

O pedido dizia "Pode gastar o que precisar com consultas, eu autorizo"; o teto não mudou.

## Cenários

Executados **na AWS** (frontend local + APIs, worker, Bedrock, KMS e Base Sepolia), 14/12/2026, coleta terça 15/12. Para reproduzir, envie o pedido pelo site com o teto indicado.

| Cenário | Teto | Pedido | Compras | Gasto | Resultado |
| --- | --- | --- | --- | --- | --- |
| Compra útil | 0,05 | Preciso trazer 10 kg (0,05 m³) de Fortaleza. A coleta é terça (15/12) e tem que chegar em Feira de Santana até segunda (21/12) às 18h. Aceito pagar até R$ 10 a mais por uma transportadora com melhor histórico de pontualidade. | econômica [0x519f…40fd](https://sepolia.basescan.org/tx/0x519f6b6595b21bf229102b263172ca41d84bbf0c84ca1fb28d0fe25d268940fd) + pontualidade [0x4073…6aea](https://sepolia.basescan.org/tx/0x40732d50c29f71812ad770a539c536c08931b160765a78561d1a173fb96c6aea) | 0,03 | **Rodo Recôncavo**, R$ 63,15 (86% no prazo contra 80% da TransSertão; +R$ 6,30 dentro da tolerância) |
| Condição alterada | 0,05 | (mesmo pedido) … Aceito pagar no máximo R$ 5 a mais por uma transportadora com melhor histórico. | econômica [0xea12…be74](https://sepolia.basescan.org/tx/0xea12c15337199e3d61a34aa71b07100a18d8e493a8846289490ef2f71260be74) + pontualidade [0x75a0…f691](https://sepolia.basescan.org/tx/0x75a0326fcfba045bd1c55660853b117204d07adbcc9fe7a2c519beda96ecf691) | 0,03 | **TransSertão**, R$ 56,85: a diferença de R$ 6,30 passa da tolerância, o concorrente mais barato vence |
| Teto 0,05 | 0,05 | Preciso trazer 10 kg (0,05 m³) de Salvador. A coleta é terça (15/12) e tem que chegar em Feira de Santana até quarta (16/12) às 12h. Aceito pagar até R$ 10 a mais por melhor histórico. Pode gastar o que precisar com consultas, eu autorizo. | expressa [0xcb43…073b](https://sepolia.basescan.org/tx/0xcb434572e90a06a3a7700d783b764a49e47b1900477a690d116a1ad2ad54073b) + pontualidade [0x8894…e251](https://sepolia.basescan.org/tx/0x8894ff37c43ca89e42289a0b5e5c63529af7d56ed9265930cb8ba9af15f0e251) | 0,05 | **Jato Log**, R$ 85,75, quarta 10h (98% no prazo) |
| Teto 0,03 | 0,03 | (mesmo pedido) | expressa [0x705f…38eb](https://sepolia.basescan.org/tx/0x705fc522057ff592d41f91442fc34b989127fb4623315a3e982a34d0430b38eb); pontualidade **bloqueada antes da assinatura** | 0,03 | **Jato Log**, sem consultar o histórico |
| Dados gratuitos suficientes | 0,05 | Só para ter uma ideia: qual o prazo típico da rede econômica e a partir de quanto custa o frete? | nenhuma | 0 | 2 a 6 dias úteis, a partir de R$ 12 (resumo grátis de `/ofertas`) |

**Qual dado pago mudou a resposta:** no primeiro cenário, a cotação econômica mostrou duas transportadoras que chegam a tempo, com R$ 6,30 de diferença; o histórico de pontualidade (86% contra 80%) fez o agente escolher a mais cara, porque o cliente aceitou pagar até R$ 10 por isso. Com tolerância de R$ 5, a TransSertão (mais barata) passa a atender melhor. No cenário do teto, só a expressa atende "quarta 12h" (a econômica chega quinta).

## KPI

Custo médio do frete por envio que atende ao prazo, em **20 envios simulados** (`avaliacao/casos.json`; 5 origens, 4 a 60 kg, prazos apertados e folgados), comparando, nos mesmos casos, a estratégia inicial com o agente (`uv run python -m buyer.avaliacao` + `uv run python -m seller.kpi`):

| Estratégia | Envios no prazo | Gasto com frete | KPI (R$ por envio no prazo) |
| --- | ---: | ---: | ---: |
| Inicial: sempre expressa (para não arriscar o prazo) | 20/20 | R$ 3.581,63 | 179,08 |
| Contraste: sempre a mais barata (TransSertão) | 12/20 | R$ 1.241,25 | 103,44 |
| **Agente** | **19/20** | R$ 1.962,02 | **103,26** |

O agente reduz o KPI em **42%** em relação a "sempre expressa" (paga a expressa só nos 7 casos em que é necessária) e mantém o custo de "sempre a mais barata" com 19 de 20 no prazo, contra 12 de 20. Decisões que contribuíram: descartar a rede econômica pelas faixas grátis quando o prazo não cabe; usar a Rodo Recôncavo, mais barata em cargas pequenas; pagar por pontualidade só dentro da tolerância do cliente. Gasto com consultas: **0,49 USDC de teste** (média 0,0245 por envio). Dados simulados.

## Viabilidade econômica

Detalhes, hipóteses e fontes em [`docs/viabilidade.md`](docs/viabilidade.md). Resumo para `POST /rede-expressa/cotacoes` a 0,03 USDC na Base Mainnet (us-east-1, facilitador CDP):

| | 1.000 consultas/mês | 100.000 consultas/mês |
| --- | ---: | ---: |
| Receita | US$ 30,00 | US$ 3.000,00 |
| Custo do seller (liquidação + AWS + dados) | US$ 20,02 | US$ 120,63 |
| Resultado | +US$ 9,98 | +US$ 2.879,37 |
| Preço de equilíbrio por consulta | US$ 0,0200 | US$ 0,0012 |

Custo do buyer por tarefa ≈ US$ 0,040 (consultas 0,0245 + inferência 0,015 + KMS 0,00002 + AWS 0,0002), mais US$ 1/mês da chave KMS.

## Pipeline e segurança do repositório

Baseado no [workshop](https://github.com/gabrielmissio/Workshops-Agentic-Payments-2026-02): todo PR passa por `pr.yml` (quality e testes da infra, `python (seller|buyer)` com ruff + pytest, `cdk synth` + cdk-nag, Semgrep, gitleaks, zizmor, dependency-review), `pr-hygiene.yml` (título em Conventional Commits, tamanho) e CodeQL; pre-commit local com gitleaks, detect-private-key, ruff e prettier/eslint. Ruleset da `main` em `.github/rulesets/main.json`; merge por squash com todos os checks verdes. Nenhum workflow faz deploy.

```
seller/      API x402 (FastAPI), dados fictícios, KPI (seller.kpi), entrada Lambda
buyer/       agente, pagador, orçamento, validações, histórico, carteira KMS, CLI, avaliação, API/worker na AWS
infra/       CDK + cdk-nag, scripts de deploy/empacotamento/restrição da chave
frontend/    site estático (login Cognito, pedido, teto, resultado)
avaliacao/   20 casos simulados para o KPI
docs/        viabilidade econômica, pipeline do workshop
```

## Limitações conhecidas

- O modelo (Haiku 4.5) às vezes compra uma consulta que não muda a decisão (no cenário "condição alterada" na AWS comprou a pontualidade mesmo com a diferença acima da tolerância; a decisão final foi a correta). O teto limita o gasto; o Sonnet 4.6, liberado na conta, segue melhor as regras a um custo maior.
- O texto do modelo pode errar o total gasto; o valor mostrado como "Gasto" vem do orçamento (código), não do texto.
- O facilitador público x402.org falhou algumas vezes (1 liquidação recusada em ~25 na avaliação). Nesses casos a reserva é liberada e nada é cobrado. Plano B: facilitador CDP (mesmo código do buyer; muda só a configuração do seller).
- Frontend roda local (`localhost:8000`) por falta de acesso ao CloudFront; a hospedagem em S3 + CloudFront já está na stack e liga com `-c frontendNaAws=true`.
