#!/usr/bin/env bash
# Gera frontend/config.json a partir das saídas da stack já publicada.
# Nada secreto: URLs públicas das APIs, domínio de login e id do cliente do Cognito.
#
# Uso (na raiz do repositório):  bash infra/scripts/config-frontend.sh
# Depois:  cd frontend && uv run --no-project python -m http.server 8000
set -euo pipefail

RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"
PERFIL="${AWS_PROFILE:-desafio-1}"
saida() {
  aws cloudformation describe-stacks --stack-name AgenticPaymentsX402 --profile "$PERFIL" \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text
}

cat > "$RAIZ/frontend/config.json" <<JSON
{
  "apiBuyer": "$(saida UrlApiBuyer | sed 's#/$##')",
  "apiSeller": "$(saida UrlApiSeller | sed 's#/$##')",
  "cognitoDominio": "$(saida CognitoDominio)",
  "clienteId": "$(saida ClienteId)",
  "tetoPadraoUsdc": "0.05"
}
JSON
echo "gerado: $RAIZ/frontend/config.json"
cat "$RAIZ/frontend/config.json"
