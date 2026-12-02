// Fixture for `semgrep --test .semgrep/`: each `ruleid:` line must match, each `ok:` must not.
import * as iam from 'aws-cdk-lib/aws-iam';

// ruleid: cdk-iam-wildcard-resource
new iam.PolicyStatement({ actions: ['s3:GetObject'], resources: ['*'] });

// ok: cdk-iam-wildcard-resource
new iam.PolicyStatement({ actions: ['s3:GetObject'], resources: ['arn:aws:s3:::bucket/*'] });

// ruleid: cdk-iam-wildcard-action
new iam.PolicyStatement({ actions: ['s3:*'], resources: ['arn:aws:s3:::bucket'] });

// ok: cdk-iam-wildcard-action
new iam.PolicyStatement({ actions: ['s3:GetObject'], resources: ['arn:aws:s3:::bucket'] });
