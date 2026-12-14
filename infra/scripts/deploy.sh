#!/usr/bin/env bash
# Deploy MANUAL da aplicação (o enunciado proíbe deploy por CI/CD).
#
# Uso (na raiz do repositório, com login SSO feito):
#   SELLER_PAY_TO=0xSEU-ENDERECO-DO-SELLER bash infra/scripts/deploy.sh
#
# 1. empacota as Lambdas Python (sem Docker);
# 2. descobre o ARN da chave KMS do buyer pelo alias (o ARN nunca vai para o Git);
# 3. roda `cdk deploy`, que mostra as mudanças de IAM e pede confirmação (y/n).
set -euo pipefail

: "${SELLER_PAY_TO:?defina SELLER_PAY_TO com o endereço público que recebe os pagamentos}"
PERFIL="${AWS_PROFILE:-desafio-1}"
CHAVE="${BUYER_KMS_KEY_ID:-alias/agentic-payments-x402-buyer}"
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"

ARN_CHAVE=$(aws kms describe-key --key-id "$CHAVE" --profile "$PERFIL" \
  --query KeyMetadata.Arn --output text)
echo "chave do buyer: $CHAVE"

bash "$RAIZ/infra/scripts/empacotar.sh"

cd "$RAIZ/infra"
CDK_DEPLOY=1 npx cdk deploy AgenticPaymentsX402 \
  --profile "$PERFIL" \
  --require-approval broadening \
  -c buyerKmsKeyArn="$ARN_CHAVE" \
  -c sellerPayTo="$SELLER_PAY_TO" \
  "$@"
