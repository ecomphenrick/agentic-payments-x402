import { CfnOutput, Duration, RemovalPolicy, Stack, type StackProps } from 'aws-cdk-lib';
import * as apigw from 'aws-cdk-lib/aws-apigatewayv2';
import { HttpJwtAuthorizer } from 'aws-cdk-lib/aws-apigatewayv2-authorizers';
import { HttpLambdaIntegration } from 'aws-cdk-lib/aws-apigatewayv2-integrations';
import * as cloudfront from 'aws-cdk-lib/aws-cloudfront';
import * as origins from 'aws-cdk-lib/aws-cloudfront-origins';
import * as cognito from 'aws-cdk-lib/aws-cognito';
import * as dynamodb from 'aws-cdk-lib/aws-dynamodb';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as lambda from 'aws-cdk-lib/aws-lambda';
import * as logs from 'aws-cdk-lib/aws-logs';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as s3deploy from 'aws-cdk-lib/aws-s3-deployment';
import type { Construct } from 'constructs';
import { reconhecerExcecoes } from './excecoes-nag.js';

export interface AgenticPaymentsStackProps extends StackProps {
  /** Perfil de inferência do Bedrock usado pelo agente (ex.: us.anthropic.claude-haiku-...). */
  readonly modelId: string;
  /** ARN da chave KMS secp256k1 do buyer (criada fora do CDK; a chave nunca sai do KMS). */
  readonly buyerKmsKeyArn: string;
  /** Endereço PÚBLICO que recebe os pagamentos do seller. */
  readonly sellerPayTo: string;
  /** Facilitador x402 (https). */
  readonly facilitadorUrl: string;
  /** Pacotes das Lambdas (infra/build/*, gerados por scripts/empacotar.sh). */
  readonly codigoSeller: lambda.Code;
  readonly codigoBuyer: lambda.Code;
  /**
   * Arquivos do frontend para hospedar na AWS (S3 + CloudFront). Ausente = o
   * frontend roda local (http://localhost:8000) e fala com as APIs na AWS.
   */
  readonly frontend?: s3deploy.ISource;
  /** Teto padrão quando o frontend não manda um (Opções avançadas). */
  readonly tetoPadraoUsdc?: string;
}

/**
 * Agentic Payments com x402 na AWS (deploy SEMPRE manual, nunca por CI/CD).
 *
 *   Navegador -> frontend (local ou CloudFront/S3) -> login Cognito (só convidados)
 *   Navegador -> API do buyer (JWT Cognito) -> Lambda api -> DynamoDB + worker
 *   Worker (agente) -> Bedrock, KMS (assina) -> API do seller (pública, x402)
 *   Seller -> facilitador x402 -> Base Sepolia
 */
export class AgenticPaymentsStack extends Stack {
  public readonly tabela: dynamodb.Table;
  public readonly worker: lambda.Function;
  public readonly api: lambda.Function;
  public readonly seller: lambda.Function;

  constructor(scope: Construct, id: string, props: AgenticPaymentsStackProps) {
    super(scope, id, props);

    // ---- Dados: tarefas, orçamento (reservas) e histórico das compras -------------
    this.tabela = new dynamodb.Table(this, 'Tarefas', {
      partitionKey: { name: 'pk', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'sk', type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      pointInTimeRecoverySpecification: { pointInTimeRecoveryEnabled: true },
      encryption: dynamodb.TableEncryption.AWS_MANAGED,
      removalPolicy: RemovalPolicy.DESTROY,
    });
    this.tabela.addGlobalSecondaryIndex({
      indexName: 'por_usuario',
      partitionKey: { name: 'usuario', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'criada_em', type: dynamodb.AttributeType.STRING },
    });

    const funcao = (nome: string, extra: Partial<lambda.FunctionProps>): lambda.Function => {
      const logGroup = new logs.LogGroup(this, `${nome}Logs`, {
        retention: logs.RetentionDays.ONE_MONTH,
        removalPolicy: RemovalPolicy.DESTROY,
      });
      return new lambda.Function(this, nome, {
        runtime: lambda.Runtime.PYTHON_3_13,
        architecture: lambda.Architecture.X86_64,
        memorySize: 512,
        timeout: Duration.seconds(30),
        logGroup,
        code: props.codigoBuyer,
        handler: 'index.handler',
        ...extra,
      });
    };

    // ---- Seller: API pública (clientes x402 pagam sem login) ---------------------
    this.seller = funcao('Seller', {
      code: props.codigoSeller,
      handler: 'seller.aws_lambda.handler',
      environment: {
        SELLER_PAY_TO: props.sellerPayTo,
        X402_FACILITATOR_URL: props.facilitadorUrl,
      },
    });
    const apiSeller = new apigw.HttpApi(this, 'ApiSeller', {
      description: 'Seller x402: /ofertas grátis e 3 rotas pagas (sem login, como pede o x402)',
      createDefaultStage: false,
      defaultIntegration: new HttpLambdaIntegration('SellerIntegracao', this.seller),
    });
    const estagioSeller = this.estagio(apiSeller, 'ApiSellerEstagio');

    // ---- Worker: roda o agente de uma tarefa ------------------------------------
    this.worker = funcao('Worker', {
      handler: 'buyer.aws_worker.handler',
      timeout: Duration.minutes(2),
      retryAttempts: 0, // não repetir: uma retentativa poderia comprar de novo
      environment: {
        TABELA: this.tabela.tableName,
        SELLER_URL: estagioSeller.url.replace(/\/$/, ''),
        BEDROCK_MODEL_ID: props.modelId,
        BUYER_KMS_KEY_ID: props.buyerKmsKeyArn,
      },
    });
    this.tabela.grantReadWriteData(this.worker);
    // A ÚNICA role com permissão de assinar com a chave do buyer (a política da
    // chave nega Sign aos demais; veja docs no README).
    this.worker.addToRolePolicy(
      new iam.PolicyStatement({
        sid: 'AssinarComAChaveDoBuyer',
        actions: ['kms:Sign', 'kms:GetPublicKey'],
        resources: [props.buyerKmsKeyArn],
      }),
    );
    const modeloBase = props.modelId.replace(/^(us|eu|apac|global)\./, '');
    this.worker.addToRolePolicy(
      new iam.PolicyStatement({
        sid: 'ChamarOModeloPermitido',
        actions: ['bedrock:InvokeModel'],
        resources: [
          `arn:${this.partition}:bedrock:*::foundation-model/${modeloBase}`,
          `arn:${this.partition}:bedrock:${this.region}:${this.account}:inference-profile/${props.modelId}`,
        ],
      }),
    );

    // ---- Login: Cognito só por convite -------------------------------------------
    const usuarios = new cognito.UserPool(this, 'Usuarios', {
      selfSignUpEnabled: false, // cadastro público desabilitado
      signInAliases: { email: true },
      userInvitation: {
        emailSubject: 'Convite: agente de frete (Agentic Payments x402)',
        emailBody: 'Usuário: {username} · senha temporária: {####}',
      },
      passwordPolicy: {
        minLength: 12,
        requireLowercase: true,
        requireUppercase: true,
        requireDigits: true,
        requireSymbols: true,
      },
      accountRecovery: cognito.AccountRecovery.EMAIL_ONLY,
      removalPolicy: RemovalPolicy.DESTROY,
    });

    // ---- Frontend: local por padrão; na AWS (S3 privado + CloudFront) se pedido --
    const LOCAL = 'http://localhost:8000';
    const hospedado = props.frontend ? this.hospedarFrontend() : undefined;
    const origens = hospedado ? [hospedado.url, LOCAL] : [LOCAL];

    const cliente = usuarios.addClient('Frontend', {
      generateSecret: false, // página no navegador: não guarda segredo
      authFlows: { userSrp: true },
      oAuth: {
        flows: { authorizationCodeGrant: true }, // com PKCE
        scopes: [cognito.OAuthScope.OPENID, cognito.OAuthScope.EMAIL],
        callbackUrls: origens.map((o) => `${o}/`),
        logoutUrls: origens.map((o) => `${o}/`),
      },
      accessTokenValidity: Duration.hours(1),
      idTokenValidity: Duration.hours(1),
      preventUserExistenceErrors: true,
    });
    const dominio = usuarios.addDomain('Dominio', {
      cognitoDomain: { domainPrefix: `agentic-x402-${this.account}` },
    });

    // ---- API do buyer: exige token de ACESSO do Cognito --------------------------
    this.api = funcao('ApiBuyer', {
      handler: 'buyer.aws_api.handler',
      environment: {
        TABELA: this.tabela.tableName,
        WORKER_FUNCAO: this.worker.functionName,
        TETO_PADRAO_USDC: props.tetoPadraoUsdc ?? '0.05',
      },
    });
    this.tabela.grantReadWriteData(this.api);
    this.worker.grantInvoke(this.api);

    const apiBuyer = new apigw.HttpApi(this, 'ApiBuyerHttp', {
      description: 'API do buyer: cria e consulta tarefas do agente (login obrigatório)',
      createDefaultStage: false,
      corsPreflight: {
        allowOrigins: origens,
        allowMethods: [apigw.CorsHttpMethod.GET, apigw.CorsHttpMethod.POST],
        allowHeaders: ['authorization', 'content-type'],
        maxAge: Duration.hours(1),
      },
    });
    const autorizador = new HttpJwtAuthorizer(
      'Cognito',
      `https://cognito-idp.${this.region}.amazonaws.com/${usuarios.userPoolId}`,
      { jwtAudience: [cliente.userPoolClientId] },
    );
    const integracaoApi = new HttpLambdaIntegration('ApiIntegracao', this.api);
    for (const [metodo, caminho] of [
      [apigw.HttpMethod.POST, '/tarefas'],
      [apigw.HttpMethod.GET, '/tarefas'],
      [apigw.HttpMethod.GET, '/tarefas/{id}'],
    ] as const) {
      apiBuyer.addRoutes({
        path: caminho,
        methods: [metodo],
        integration: integracaoApi,
        authorizer: autorizador,
        // Só o token de ACESSO tem escopo: um token de identidade é recusado (401).
        authorizationScopes: ['openid'],
      });
    }
    const estagioBuyer = this.estagio(apiBuyer, 'ApiBuyerEstagio');

    // Configuração do frontend (nada secreto). Local: scripts/config-frontend.sh gera
    // frontend/config.json a partir das saídas abaixo.
    const config = {
      apiBuyer: estagioBuyer.url.replace(/\/$/, ''),
      apiSeller: estagioSeller.url.replace(/\/$/, ''),
      cognitoDominio: dominio.baseUrl(),
      clienteId: cliente.userPoolClientId,
      tetoPadraoUsdc: props.tetoPadraoUsdc ?? '0.05',
    };
    if (hospedado && props.frontend) {
      new s3deploy.BucketDeployment(this, 'PublicarSite', {
        destinationBucket: hospedado.bucket,
        distribution: hospedado.distribuicao,
        sources: [props.frontend, s3deploy.Source.jsonData('config.json', config)],
      });
    }

    new CfnOutput(this, 'UrlSite', { value: hospedado?.url ?? LOCAL });
    new CfnOutput(this, 'CognitoDominio', { value: config.cognitoDominio });
    new CfnOutput(this, 'UrlApiBuyer', { value: estagioBuyer.url });
    new CfnOutput(this, 'UrlApiSeller', { value: estagioSeller.url });
    new CfnOutput(this, 'UserPoolId', { value: usuarios.userPoolId });
    new CfnOutput(this, 'ClienteId', { value: cliente.userPoolClientId });
    new CfnOutput(this, 'RoleWorker', { value: this.worker.role?.roleArn ?? '' });
    new CfnOutput(this, 'Tabela', { value: this.tabela.tableName });

    reconhecerExcecoes(this, props.modelId);
  }

  /** S3 privado + CloudFront (só quando o frontend é hospedado na AWS). */
  private hospedarFrontend(): {
    bucket: s3.IBucket;
    distribuicao: cloudfront.Distribution;
    url: string;
  } {
    const site = new s3.Bucket(this, 'Site', {
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      removalPolicy: RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
    });
    // Os tipos do CDK não fecham com `exactOptionalPropertyTypes` (isWebsite opcional).
    const bucket = site as unknown as s3.IBucket;
    const distribuicao = new cloudfront.Distribution(this, 'Cdn', {
      defaultRootObject: 'index.html',
      defaultBehavior: {
        origin: origins.S3BucketOrigin.withOriginAccessControl(bucket),
        viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
        responseHeadersPolicy: cloudfront.ResponseHeadersPolicy.SECURITY_HEADERS,
      },
    });
    return { bucket, distribuicao, url: `https://${distribuicao.distributionDomainName}` };
  }

  /** Estágio $default com logs de acesso e limite de requisições (contra abuso). */
  private estagio(api: apigw.HttpApi, id: string): apigw.HttpStage {
    const logGroup = new logs.LogGroup(this, `${id}Logs`, {
      retention: logs.RetentionDays.ONE_MONTH,
      removalPolicy: RemovalPolicy.DESTROY,
    });
    return new apigw.HttpStage(this, id, {
      httpApi: api,
      stageName: '$default',
      autoDeploy: true,
      throttle: { rateLimit: 10, burstLimit: 20 },
      accessLogSettings: { destination: new apigw.LogGroupLogDestination(logGroup) },
    });
  }
}
