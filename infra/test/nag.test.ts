import * as iam from 'aws-cdk-lib/aws-iam';
import { describe, expect, it } from 'vitest';
import { buildStack, withNag } from './helpers.js';

describe('cdk-nag AwsSolutions', () => {
  it.each([
    ['a concrete account/region', false],
    ['an environment-agnostic stack', true],
  ])('synthesizes with no unacknowledged findings for %s', (_label, envAgnostic) => {
    const { app } = buildStack({ envAgnostic });
    expect(() => withNag(app).synth()).not.toThrow();
  });

  // Proves the gate is actually armed: a new wildcard without a reason breaks the synth.
  it('blocks a wildcard permission that has no acknowledgment', () => {
    const { app, stack } = buildStack();
    stack.runtimeRole.addToPolicy(
      new iam.PolicyStatement({ actions: ['s3:GetObject'], resources: ['*'] }),
    );
    expect(() => withNag(app).synth()).toThrow(/AwsSolutions-IAM5/);
  });
});
