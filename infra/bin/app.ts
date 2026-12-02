#!/usr/bin/env node
import { App, Validations } from 'aws-cdk-lib';
import { AwsSolutionsChecks } from 'cdk-nag';
import { A2AAgentsStack } from '../lib/a2a-agents-stack.js';

const app = new App();

const modelId: unknown = app.node.tryGetContext('modelId');
if (typeof modelId !== 'string' || modelId.length === 0) {
  throw new Error('Missing context value "modelId" (see cdk.json)');
}

new A2AAgentsStack(app, 'A2AAgents', {
  modelId,
  env: {
    ...(process.env.CDK_DEFAULT_ACCOUNT && { account: process.env.CDK_DEFAULT_ACCOUNT }),
    ...(process.env.CDK_DEFAULT_REGION && { region: process.env.CDK_DEFAULT_REGION }),
  },
});

// cdk-nag v3 runs as a CDK policy-validation plugin: unacknowledged errors fail `cdk synth`.
Validations.of(app).addPlugins(new AwsSolutionsChecks(app, { verbose: true }));
