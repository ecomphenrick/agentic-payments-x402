#!/usr/bin/env bash
# Empacota o código Python das Lambdas (seller e buyer) SEM Docker.
#
# O uv baixa as dependências já na versão Linux (a da Lambda), mesmo rodando
# no Windows, e copia o código do projeto. O CDK depois zipa cada pasta.
#
# Uso (na raiz do repositório):  bash infra/scripts/empacotar.sh
set -euo pipefail

RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"
SAIDA="$RAIZ/infra/build"
rm -rf "$SAIDA"
mkdir -p "$SAIDA"

for projeto in seller buyer; do
  destino="$SAIDA/$projeto"
  requisitos="$SAIDA/$projeto-requisitos.txt"
  echo "== $projeto"
  # Versões exatas do uv.lock, sem as dependências de desenvolvimento.
  (cd "$RAIZ/$projeto" && uv export --frozen --no-dev --no-emit-project --no-hashes \
    --quiet -o "$requisitos")
  # Só pacotes prontos (wheels) para Linux x86_64 e Python 3.13: nada é compilado.
  uv pip install --quiet --target "$destino" \
    --python-platform x86_64-manylinux2014 --python-version 3.13 \
    --only-binary :all: -r "$requisitos"
  cp -r "$RAIZ/$projeto/src/$projeto" "$destino/"
  find "$destino" -name "__pycache__" -type d -prune -exec rm -rf {} +
  echo "   $(du -sh "$destino" | cut -f1) em $destino"
done
