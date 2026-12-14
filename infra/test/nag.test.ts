import * as iam from 'aws-cdk-lib/aws-iam';
import { describe, expect, it } from 'vitest';
import { buildStack, withNag } from './helpers.js';

describe('cdk-nag AwsSolutions', () => {
  it.each([
    ['conta/região concretas', false, false],
    ['stack sem ambiente (como na CI)', true, false],
    ['só a região conhecida', false, true],
  ])('sintetiza sem achados sem justificativa: %s', (_rotulo, envAgnostic, soRegiao) => {
    const { app } = buildStack({ envAgnostic, soRegiao });
    expect(() => withNag(app).synth()).not.toThrow();
  });

  it('também com o frontend hospedado na AWS (S3 + CloudFront)', () => {
    const { app } = buildStack({ frontendNaAws: true });
    expect(() => withNag(app).synth()).not.toThrow();
  });

  // Prova que o portão está armado: um curinga novo sem motivo reprova o synth.
  it('bloqueia uma permissão curinga sem justificativa', () => {
    const { app, stack } = buildStack();
    stack.worker.addToRolePolicy(
      new iam.PolicyStatement({ actions: ['s3:GetObject'], resources: ['*'] }),
    );
    expect(() => withNag(app).synth()).toThrow(/AwsSolutions-IAM5/);
  });
});
