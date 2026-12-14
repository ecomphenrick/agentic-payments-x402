#!/usr/bin/env bash
# Restringe a chave KMS do buyer: SÓ a role do worker (Lambda) pode assinar.
#
# Acrescenta à política da chave uma negação explícita de kms:Sign para todo
# mundo que não seja a role do worker. A administração da chave (ver, trocar a
# política, agendar exclusão) continua com a conta. Uma negação explícita vence
# qualquer permissão, inclusive a de administrador.
#
# Uso (na raiz, depois do deploy):  bash infra/scripts/restringir-chave.sh
# Desfazer: aws kms put-key-policy --key-id alias/agentic-payments-x402-buyer \
#   --policy-name default --policy "file://$(cygpath -w ~/evidencias/kms-politica-antes.json)"
set -euo pipefail

PERFIL="${AWS_PROFILE:-desafio-1}"
CHAVE="${BUYER_KMS_KEY_ID:-alias/agentic-payments-x402-buyer}"
EVID="$HOME/evidencias"
mkdir -p "$EVID"
# O aws.exe do Windows não entende caminhos do Git Bash (/c/Users/...): converte.
caminho_aws() { if command -v cygpath >/dev/null 2>&1; then cygpath -w "$1"; else echo "$1"; fi; }

ROLE=$(aws cloudformation describe-stacks --stack-name AgenticPaymentsX402 --profile "$PERFIL" \
  --query "Stacks[0].Outputs[?OutputKey=='RoleWorker'].OutputValue" --output text)
ARN_CHAVE=$(aws kms describe-key --key-id "$CHAVE" --profile "$PERFIL" \
  --query KeyMetadata.Arn --output text)
echo "chave: $ARN_CHAVE"
echo "único que poderá assinar: $ROLE"

aws kms get-key-policy --key-id "$ARN_CHAVE" --policy-name default --profile "$PERFIL" \
  --query Policy --output text > "$EVID/kms-politica-antes.json"

ROLE="$ROLE" uv run --no-project python - "$EVID/kms-politica-antes.json" \
  "$EVID/kms-politica-depois.json" <<'PY'
import json, os, sys
politica = json.load(open(sys.argv[1], encoding="utf-8"))
politica["Statement"] = [s for s in politica["Statement"] if s.get("Sid") != "SoOWorkerAssina"]
politica["Statement"].append({
    "Sid": "SoOWorkerAssina",
    "Effect": "Deny",
    "Principal": "*",
    "Action": "kms:Sign",
    "Resource": "*",
    "Condition": {"StringNotEquals": {"aws:PrincipalArn": os.environ["ROLE"]}},
})
json.dump(politica, open(sys.argv[2], "w", encoding="utf-8"), indent=2)
PY

aws kms put-key-policy --key-id "$ARN_CHAVE" --policy-name default --profile "$PERFIL" \
  --policy "file://$(caminho_aws "$EVID/kms-politica-depois.json")"
echo "política aplicada (antes/depois salvos em $EVID)"
