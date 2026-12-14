#!/usr/bin/env node
import { existsSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { App, Validations } from 'aws-cdk-lib';
import * as lambda from 'aws-cdk-lib/aws-lambda';
import * as s3deploy from 'aws-cdk-lib/aws-s3-deployment';
import { AwsSolutionsChecks } from 'cdk-nag';
import { AgenticPaymentsStack } from '../lib/agentic-payments-stack.js';

const raiz = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const app = new App();

// Valores reais vêm da linha de comando no deploy (-c chave=valor), nunca do Git.
// Sem eles (ex.: o `cdk synth` da CI) usamos valores FICTÍCIOS, e o deploy é recusado.
const FICTICIOS = {
  buyerKmsKeyArn: 'arn:aws:kms:us-east-1:111111111111:key/00000000-0000-0000-0000-000000000000',
  sellerPayTo: '0x0000000000000000000000000000000000000000',
};
const contexto = (chave: string, padrao?: string): string => {
  const valor: unknown = app.node.tryGetContext(chave);
  if (typeof valor === 'string' && valor.length > 0) return valor;
  if (padrao !== undefined) return padrao;
  throw new Error(`Falta o valor de contexto "${chave}" (veja cdk.json)`);
};

const buyerKmsKeyArn = contexto('buyerKmsKeyArn', FICTICIOS.buyerKmsKeyArn);
const sellerPayTo = contexto('sellerPayTo', FICTICIOS.sellerPayTo);
const pacote = (projeto: string): lambda.Code => {
  const pasta = join(raiz, 'infra', 'build', projeto);
  return existsSync(pasta)
    ? lambda.Code.fromAsset(pasta)
    : lambda.Code.fromInline('def handler(e, c):\n    raise RuntimeError("pacote ausente")\n');
};

// O CDK roda este arquivo como subprocesso, sem saber o comando; scripts/deploy.sh
// avisa com CDK_DEPLOY=1. Sem ele, valores fictícios só servem para synth/testes.
const ehDeploy = process.env.CDK_DEPLOY === '1';
if (ehDeploy) {
  const faltando = [
    buyerKmsKeyArn === FICTICIOS.buyerKmsKeyArn && 'buyerKmsKeyArn',
    sellerPayTo === FICTICIOS.sellerPayTo && 'sellerPayTo',
    !existsSync(join(raiz, 'infra', 'build', 'seller')) && 'pacotes (rode scripts/empacotar.sh)',
  ].filter(Boolean);
  if (faltando.length > 0) throw new Error(`Deploy recusado, falta: ${faltando.join(', ')}`);
}

new AgenticPaymentsStack(app, 'AgenticPaymentsX402', {
  modelId: contexto('modelId'),
  buyerKmsKeyArn,
  sellerPayTo,
  facilitadorUrl: contexto('facilitadorUrl', 'https://x402.org/facilitator'),
  codigoSeller: pacote('seller'),
  codigoBuyer: pacote('buyer'),
  // Frontend na AWS (S3 + CloudFront) só com -c frontendNaAws=true; padrão: local.
  ...(app.node.tryGetContext('frontendNaAws') === 'true' && {
    frontend: s3deploy.Source.asset(join(raiz, 'frontend'), { exclude: ['config.json'] }),
  }),
  env: {
    ...(process.env.CDK_DEFAULT_ACCOUNT && { account: process.env.CDK_DEFAULT_ACCOUNT }),
    ...(process.env.CDK_DEFAULT_REGION && { region: process.env.CDK_DEFAULT_REGION }),
  },
});

// cdk-nag v3: achados sem exceção justificada reprovam o `cdk synth`.
Validations.of(app).addPlugins(new AwsSolutionsChecks(app, { verbose: true }));
