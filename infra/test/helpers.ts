import { App, Validations } from 'aws-cdk-lib';
import { AwsSolutionsChecks } from 'cdk-nag';
import { A2AAgentsStack } from '../lib/a2a-agents-stack.js';

export const MODEL_ID = 'anthropic.claude-sonnet-4-5-20250929-v1:0';

/** @param envAgnostic synthesize without account/region, as `cdk synth` does in CI. */
export function buildStack({ envAgnostic = false } = {}): { app: App; stack: A2AAgentsStack } {
  const app = new App();
  const stack = new A2AAgentsStack(app, 'TestStack', {
    modelId: MODEL_ID,
    ...(!envAgnostic && { env: { account: '123456789012', region: 'us-east-1' } }),
  });
  return { app, stack };
}

/** Same rule pack `bin/app.ts` registers, so tests fail exactly when `cdk synth` would. */
export function withNag(app: App): App {
  Validations.of(app).addPlugins(new AwsSolutionsChecks(app));
  return app;
}
