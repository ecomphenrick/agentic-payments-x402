import { type CfnElement, type Stack, Token, Validations } from 'aws-cdk-lib';
import type { IConstruct } from 'constructs';

/**
 * Exceções do cdk-nag. Regra do workshop: toda exceção fica no código, presa a UM
 * recurso e a UM achado, com o motivo por escrito. Um achado novo sem motivo
 * continua reprovando o `cdk synth` (há teste disso em test/nag.test.ts).
 */
export function reconhecerExcecoes(stack: Stack, modelId: string): void {
  // cdk-nag mostra pseudo-parâmetros como <AWS::...> e valores concretos como texto.
  const nag = (valor: string, pseudo: string): string =>
    Token.isUnresolved(valor) ? `<AWS::${pseudo}>` : valor;
  const particao = nag(stack.partition, 'Partition');
  const regiao = nag(stack.region, 'Region');
  const conta = nag(stack.account, 'AccountId');
  const filho = (id: string): IConstruct => stack.node.findChild(id);
  const recurso = (logicalId: string): string =>
    // ex.: <TarefasD7F5A07D.Arn>; o id lógico vem do próprio construct
    `<${logicalId}.Arn>`;
  const idLogico = (c: IConstruct): string => stack.getLogicalId(c.node.defaultChild as CfnElement);

  const logsBasicos =
    'AWSLambdaBasicExecutionRole só dá permissão de escrever logs no CloudWatch; ' +
    'é a política padrão da AWS para isso e não dá acesso a dados.';
  const runtime =
    'Python 3.13 é o mesmo dos projetos e da CI (pacotes testados nele); ' +
    'atualizar o runtime é uma mudança planejada, não automática.';
  const indices =
    'grantReadWriteData inclui os índices da tabela (/index/*); só existe o índice ' +
    'por_usuario, usado para listar as tarefas do próprio usuário.';

  // O ARN de política gerenciada sempre usa o pseudo-parâmetro, mesmo com região conhecida.
  const politicaLogs =
    'AwsSolutions-IAM4[Policy::arn:<AWS::Partition>:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole]';
  for (const nome of ['Seller', 'Worker', 'ApiBuyer']) {
    Validations.of(filho(nome)).acknowledge(
      {
        id: politicaLogs,
        reason: logsBasicos,
      },
      { id: 'AwsSolutions-L1', reason: runtime },
    );
  }

  const tabela = `${recurso(idLogico(filho('Tarefas')))}/index/*`;
  Validations.of(filho('Worker')).acknowledge(
    { id: `AwsSolutions-IAM5[Resource::${tabela}]`, reason: indices },
    {
      id: `AwsSolutions-IAM5[Resource::arn:${particao}:bedrock:*::foundation-model/${modelId.replace(/^(us|eu|apac|global)\./, '')}]`,
      reason:
        'O perfil de inferência entre regiões (us.) pode atender em qualquer região do ' +
        'perfil, então o ARN do modelo precisa de curinga na região. O modelo é fixo.',
    },
  );
  Validations.of(filho('ApiBuyer')).acknowledge(
    { id: `AwsSolutions-IAM5[Resource::${tabela}]`, reason: indices },
    {
      id: `AwsSolutions-IAM5[Resource::${recurso(idLogico(filho('Worker')))}:*]`,
      reason: 'grantInvoke inclui as versões da função (:*); a API só dispara o worker.',
    },
  );

  Validations.of(filho('ApiSeller')).acknowledge({
    id: 'AwsSolutions-APIG4',
    reason:
      'O enunciado exige que clientes x402 consultem e paguem SEM login: a autorização ' +
      'destas rotas é o próprio pagamento x402 (402 + PAYMENT-SIGNATURE).',
  });

  Validations.of(filho('Usuarios')).acknowledge(
    {
      id: 'AwsSolutions-COG2',
      reason: 'Demo com contas só por convite; MFA fica como melhoria (custo de suporte).',
    },
    {
      id: 'AwsSolutions-COG8',
      reason: 'O plano Plus tem custo por usuário; cadastro público já está desabilitado.',
    },
  );

  const site = stack.node.tryFindChild('Site');
  const cdn = stack.node.tryFindChild('Cdn');
  if (site && cdn) {
    Validations.of(site).acknowledge({
      id: 'AwsSolutions-S1',
      reason:
        'Bucket privado só com arquivos estáticos públicos do frontend; acesso via CloudFront.',
    });
    Validations.of(cdn).acknowledge(
      {
        id: 'AwsSolutions-CFR1',
        reason: 'Demo acadêmica sem restrição geográfica de público.',
      },
      { id: 'AwsSolutions-CFR2', reason: 'WAF tem custo fixo mensal; a API tem limite de taxa.' },
      {
        id: 'AwsSolutions-CFR3',
        reason: 'Site estático sem dados de usuário; logs ficam nas APIs (logs de acesso).',
      },
      {
        id: 'AwsSolutions-CFR4',
        reason:
          'Sem domínio próprio, o certificado padrão do CloudFront fica em TLSv1 (fixo); ' +
          'com domínio próprio, usar TLS_V1_2_2021.',
      },
    );
  }

  // Função auxiliar do CDK que copia o frontend para o bucket (BucketDeployment).
  const copiador = stack.node.children.find((c) =>
    c.node.id.startsWith('Custom::CDKBucketDeployment'),
  );
  if (copiador) {
    const motivo =
      'Função auxiliar do próprio CDK (BucketDeployment) que copia os arquivos do ' +
      'frontend do bucket de assets para o bucket do site; roda só durante o deploy.';
    Validations.of(copiador).acknowledge(
      { id: politicaLogs, reason: motivo },
      { id: 'AwsSolutions-L1', reason: motivo },
      ...['s3:GetObject*', 's3:GetBucket*', 's3:List*', 's3:DeleteObject*', 's3:Abort*'].map(
        (acao) => ({ id: `AwsSolutions-IAM5[Action::${acao}]`, reason: motivo }),
      ),
      {
        id: `AwsSolutions-IAM5[Resource::arn:${particao}:s3:::cdk-hnb659fds-assets-${conta}-${regiao}/*]`,
        reason: motivo,
      },
      ...(site
        ? [{ id: `AwsSolutions-IAM5[Resource::${recurso(idLogico(site))}/*]`, reason: motivo }]
        : []),
      { id: 'AwsSolutions-IAM5[Resource::*]', reason: motivo },
    );
  }
}
