import { RemovalPolicy, Stack, type StackProps, Token, Validations } from 'aws-cdk-lib';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as logs from 'aws-cdk-lib/aws-logs';
import type { Construct } from 'constructs';

export interface A2AAgentsStackProps extends StackProps {
  /** Bedrock foundation model the agents are allowed to invoke. */
  readonly modelId: string;
}

/**
 * Foundation for the A2A agents running on Amazon Bedrock AgentCore Runtime.
 *
 * For now it only holds the least-privilege runtime role and its log group, so the
 * quality gates (lint, types, tests, cdk-nag) have real infrastructure to guard.
 * The AgentCore runtimes, Cognito and the agents themselves come in later PRs.
 */
export class A2AAgentsStack extends Stack {
  public readonly runtimeRole: iam.Role;
  public readonly logGroup: logs.LogGroup;

  constructor(scope: Construct, id: string, props: A2AAgentsStackProps) {
    super(scope, id, props);

    this.logGroup = new logs.LogGroup(this, 'AgentsLogGroup', {
      retention: logs.RetentionDays.ONE_MONTH,
      removalPolicy: RemovalPolicy.DESTROY,
    });

    this.runtimeRole = new iam.Role(this, 'AgentRuntimeRole', {
      description: 'Execution role assumed by the AgentCore Runtime hosting the A2A agents',
      assumedBy: new iam.ServicePrincipal('bedrock-agentcore.amazonaws.com', {
        conditions: { StringEquals: { 'aws:SourceAccount': this.account } },
      }),
    });

    this.logGroup.grantWrite(this.runtimeRole);

    const foundationModelArn = `arn:${this.partition}:bedrock:*::foundation-model/${props.modelId}`;
    this.runtimeRole.addToPolicy(
      new iam.PolicyStatement({
        sid: 'InvokeAllowedModel',
        actions: ['bedrock:InvokeModel', 'bedrock:InvokeModelWithResponseStream'],
        resources: [
          foundationModelArn,
          `arn:${this.partition}:bedrock:${this.region}:${this.account}:inference-profile/*`,
        ],
      }),
    );

    // Every exception lives in code, scoped to one finding, with a written reason.
    const crossRegionReason =
      'Cross-region inference routes the request to any region of the profile, so the ' +
      'foundation-model ARN needs a region wildcard. The model id itself is pinned.';
    // cdk-nag reports pseudo parameters as <AWS::...> and concrete env values as literals.
    const nagValue = (value: string, pseudo: string): string =>
      Token.isUnresolved(value) ? `<AWS::${pseudo}>` : value;
    const partition = nagValue(this.partition, 'Partition');
    const region = nagValue(this.region, 'Region');
    const account = nagValue(this.account, 'AccountId');
    Validations.of(this.runtimeRole).acknowledge(
      {
        id: `AwsSolutions-IAM5[Resource::arn:${partition}:bedrock:*::foundation-model/${props.modelId}]`,
        reason: crossRegionReason,
      },
      {
        id: `AwsSolutions-IAM5[Resource::arn:${partition}:bedrock:${region}:${account}:inference-profile/*]`,
        reason: crossRegionReason,
      },
    );
  }
}
