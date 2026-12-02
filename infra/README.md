# infra

CDK (TypeScript) app for the A2A agents on Amazon Bedrock AgentCore Runtime.

```bash
npm ci
npm run check      # format, lint, types, tests (with coverage) and synth with cdk-nag
npx cdk diff
```

`cdk synth` runs [cdk-nag](https://github.com/cdklabs/cdk-nag) `AwsSolutionsChecks` as an Aspect: any
unsuppressed error fails the synth. Suppressions live next to the resource, always with a `reason`.
