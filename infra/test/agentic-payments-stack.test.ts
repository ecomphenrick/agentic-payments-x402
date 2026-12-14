import { Match, Template } from 'aws-cdk-lib/assertions';
import { beforeAll, describe, expect, it } from 'vitest';
import { buildStack, KMS_ARN } from './helpers.js';

let t: Template;
beforeAll(() => {
  t = Template.fromStack(buildStack().stack);
});

/** Propriedades de um recurso do template (o CDK as devolve como `any`). */
type Props = Record<string, unknown>;
const props = (recursos: Record<string, unknown>): Props[] =>
  Object.values(recursos).map((r) => (r as { Properties: Props }).Properties);

/** Todas as políticas IAM do template que citam uma ação. */
function politicasCom(acao: string): string[] {
  const politicas = t.findResources('AWS::IAM::Policy');
  return Object.entries(politicas)
    .filter(([, p]) => JSON.stringify(p).includes(acao))
    .map(([id]) => id);
}

describe('acesso ao agente', () => {
  it('Cognito só por convite (cadastro público desabilitado)', () => {
    t.hasResourceProperties('AWS::Cognito::UserPool', {
      AdminCreateUserConfig: { AllowAdminCreateUserOnly: true },
    });
  });

  it('todas as rotas do buyer exigem JWT do Cognito com escopo (token de acesso)', () => {
    const rotas = t.findResources('AWS::ApiGatewayV2::Route', {
      Properties: { RouteKey: Match.stringLikeRegexp('/tarefas') },
    });
    expect(Object.keys(rotas)).toHaveLength(3);
    for (const rota of props(rotas)) {
      expect(rota.AuthorizationType).toBe('JWT');
      expect(rota.AuthorizationScopes).toEqual(['openid']);
    }
  });

  it('o seller fica público (clientes x402 pagam sem login)', () => {
    t.hasResourceProperties('AWS::ApiGatewayV2::Route', {
      RouteKey: '$default',
      AuthorizationType: 'NONE',
    });
  });
});

describe('carteira e orçamento', () => {
  it('só o worker pode assinar com a chave do buyer', () => {
    const comSign = politicasCom('kms:Sign');
    expect(comSign).toHaveLength(1);
    expect(comSign[0]).toMatch(/^WorkerServiceRoleDefaultPolicy/);
    t.hasResourceProperties('AWS::IAM::Policy', {
      PolicyDocument: {
        Statement: Match.arrayWith([
          Match.objectLike({
            Sid: 'AssinarComAChaveDoBuyer',
            Action: ['kms:Sign', 'kms:GetPublicKey'],
            Resource: KMS_ARN,
          }),
        ]),
      },
    });
  });

  it('o worker não é repetido automaticamente (evita comprar duas vezes)', () => {
    t.hasResourceProperties('AWS::Lambda::EventInvokeConfig', { MaximumRetryAttempts: 0 });
  });

  it('a tabela de tarefas tem backup contínuo e índice por usuário', () => {
    t.hasResourceProperties('AWS::DynamoDB::Table', {
      PointInTimeRecoverySpecification: { PointInTimeRecoveryEnabled: true },
      GlobalSecondaryIndexes: [Match.objectLike({ IndexName: 'por_usuario' })],
    });
  });
});

describe('frontend', () => {
  it('local por padrão: sem S3/CloudFront e login só para localhost:8000', () => {
    t.resourceCountIs('AWS::CloudFront::Distribution', 0);
    t.resourceCountIs('AWS::S3::Bucket', 0);
    t.hasResourceProperties('AWS::Cognito::UserPoolClient', {
      CallbackURLs: ['http://localhost:8000/'],
    });
  });

  it('hospedado na AWS quando pedido', () => {
    const hospedado = Template.fromStack(buildStack({ frontendNaAws: true }).stack);
    hospedado.resourceCountIs('AWS::CloudFront::Distribution', 1);
  });
});

describe('APIs', () => {
  it('as duas APIs têm limite de requisições e logs de acesso', () => {
    const estagios = t.findResources('AWS::ApiGatewayV2::Stage');
    expect(Object.keys(estagios)).toHaveLength(2);
    for (const e of props(estagios)) {
      expect(e.DefaultRouteSettings).toMatchObject({ ThrottlingRateLimit: 10 });
      expect(e.AccessLogSettings).toBeDefined();
    }
  });
});
