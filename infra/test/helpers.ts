import { App, Validations } from 'aws-cdk-lib';
import * as lambda from 'aws-cdk-lib/aws-lambda';
import * as s3deploy from 'aws-cdk-lib/aws-s3-deployment';
import { AwsSolutionsChecks } from 'cdk-nag';
import { AgenticPaymentsStack } from '../lib/agentic-payments-stack.js';

export const MODEL_ID = 'us.anthropic.claude-haiku-4-5-20251001-v1:0';
export const KMS_ARN =
  'arn:aws:kms:us-east-1:123456789012:key/11111111-2222-3333-4444-555555555555';

const codigo = lambda.Code.fromInline('def handler(e, c):\n    return None\n');

/** @param envAgnostic sintetiza sem conta/região, como o `cdk synth` da CI. */
export function buildStack({ envAgnostic = false, soRegiao = false, frontendNaAws = false } = {}): {
  app: App;
  stack: AgenticPaymentsStack;
} {
  const app = new App();
  const stack = new AgenticPaymentsStack(app, 'TestStack', {
    modelId: MODEL_ID,
    buyerKmsKeyArn: KMS_ARN,
    sellerPayTo: '0x1111111111111111111111111111111111111111',
    facilitadorUrl: 'https://x402.org/facilitator',
    codigoSeller: codigo,
    codigoBuyer: codigo,
    ...(frontendNaAws && { frontend: s3deploy.Source.data('index.html', '<!doctype html>') }),
    ...(!envAgnostic && !soRegiao && { env: { account: '123456789012', region: 'us-east-1' } }),
    // Como a CLI faz sem credenciais: só a região conhecida.
    ...(soRegiao && { env: { region: 'us-east-1' } }),
  });
  return { app, stack };
}

/** O mesmo pacote de regras do `bin/app.ts`: o teste falha quando o `cdk synth` falharia. */
export function withNag(app: App): App {
  Validations.of(app).addPlugins(new AwsSolutionsChecks(app));
  return app;
}
