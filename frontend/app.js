// Frontend do agente: login no Cognito (código + PKCE), cria tarefas e mostra o resultado.
// Tudo o que vem do servidor é inserido com textContent (nunca innerHTML): a resposta do
// modelo é texto livre e não pode virar HTML.

const cfg = await (await fetch('config.json', { cache: 'no-store' })).json();
const $ = (id) => document.getElementById(id);
const VOLTA = `${location.origin}/`;

// ---------- armazenamento (pode falhar em alguns navegadores) ----------
const guardar = (k, v) => { try { sessionStorage.setItem(k, v); } catch { /* sem storage */ } };
const ler = (k) => { try { return sessionStorage.getItem(k); } catch { return null; } };
const apagar = (k) => { try { sessionStorage.removeItem(k); } catch { /* sem storage */ } };

// ---------- login: Authorization Code + PKCE ----------
const base64url = (bytes) =>
  btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');

async function entrar() {
  const verificador = base64url(crypto.getRandomValues(new Uint8Array(32)));
  const estado = base64url(crypto.getRandomValues(new Uint8Array(16)));
  guardar('pkce', verificador);
  guardar('estado', estado);
  const desafio = base64url(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verificador)));
  const url = new URL(`${cfg.cognitoDominio}/oauth2/authorize`);
  Object.entries({
    response_type: 'code', client_id: cfg.clienteId, redirect_uri: VOLTA,
    scope: 'openid email', code_challenge_method: 'S256', code_challenge: desafio, state: estado,
  }).forEach(([k, v]) => url.searchParams.set(k, v));
  location.assign(url);
}

async function trocarCodigo(codigo, estado) {
  if (estado !== ler('estado')) throw new Error('estado do login não confere');
  const r = await fetch(`${cfg.cognitoDominio}/oauth2/token`, {
    method: 'POST',
    headers: { 'content-type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({
      grant_type: 'authorization_code', client_id: cfg.clienteId, code: codigo,
      redirect_uri: VOLTA, code_verifier: ler('pkce') ?? '',
    }),
  });
  if (!r.ok) throw new Error('login falhou');
  const tokens = await r.json();
  guardar('acesso', tokens.access_token); // token de ACESSO (é o que a API exige)
  guardar('email', JSON.parse(atob(tokens.id_token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))).email ?? '');
  apagar('pkce');
  apagar('estado');
  history.replaceState({}, '', VOLTA);
}

function sair() {
  ['acesso', 'email'].forEach(apagar);
  const url = new URL(`${cfg.cognitoDominio}/logout`);
  url.searchParams.set('client_id', cfg.clienteId);
  url.searchParams.set('logout_uri', VOLTA);
  location.assign(url);
}

// ---------- API do buyer ----------
async function api(caminho, opcoes = {}) {
  const r = await fetch(`${cfg.apiBuyer}${caminho}`, {
    ...opcoes,
    headers: { authorization: `Bearer ${ler('acesso')}`, 'content-type': 'application/json' },
  });
  if (r.status === 401) { apagar('acesso'); mostrarTela(); throw new Error('sessão expirada: entre de novo'); }
  const corpo = await r.json();
  if (!r.ok) throw new Error(corpo.erro ?? `erro ${r.status}`);
  return corpo;
}

// ---------- tela ----------
const el = (tag, texto, classe) => {
  const e = document.createElement(tag);
  if (texto !== undefined) e.textContent = texto;
  if (classe) e.className = classe;
  return e;
};

function mostrarTela() {
  const logado = Boolean(ler('acesso'));
  $('entrar').hidden = logado;
  $('app').hidden = !logado;
  $('sessao').replaceChildren();
  if (logado) {
    const botao = el('button', `Sair (${ler('email') ?? ''})`, 'link');
    botao.onclick = sair;
    $('sessao').append(botao);
    carregarTarefas();
  }
}

async function carregarTarefas() {
  const lista = await api('/tarefas').catch(() => []);
  $('tarefas').replaceChildren(
    ...lista.map((t) => {
      const li = el('li');
      const link = el('button', `${t.criada_em} · ${t.pedido.slice(0, 70)}`, 'link');
      link.onclick = () => acompanhar(t.tarefa_id);
      li.append(link, el('span', ` ${t.status}`, `selo ${t.status}`));
      return li;
    }),
  );
}

function desenhar(t) {
  $('resultado').hidden = false;
  $('status').textContent = t.status;
  $('status').className = `selo ${t.status === 'erro' ? 'erro-tarefa' : t.status}`;
  $('totais').textContent =
    `Teto: ${(t.teto / 1e6).toFixed(2)} USDC (definido fora do chat) · ` +
    `Gasto: ${t.gasto_usdc ?? '—'} USDC de teste`;
  $('resposta').textContent = t.resposta ?? (t.status === 'erro' ? `Erro: ${t.erro}` : 'O agente está trabalhando…');
  $('compras').replaceChildren(
    ...(t.compras ?? []).map((c) => {
      const tr = el('tr');
      const ultima = el('td');
      if (c.transacao) {
        const a = el('a', `${c.transacao.slice(0, 18)}…`);
        a.href = `https://sepolia.basescan.org/tx/${c.transacao}`;
        a.target = '_blank';
        a.rel = 'noopener';
        ultima.append(a);
      } else ultima.textContent = c.motivo ?? '';
      tr.append(el('td', c.produto_id), el('td', c.status, `selo ${c.status}`), el('td', c.valor_usdc ?? '—'), ultima);
      return tr;
    }),
  );
  $('detalhes').replaceChildren(
    ...(t.compras ?? []).map((c) => {
      const d = el('details');
      d.append(el('summary', `${c.produto_id} · ${c.status}`));
      const tabela = el('table');
      for (const e of c.etapas ?? []) {
        const { nome, hora, ...resto } = e;
        const tr = el('tr');
        tr.append(el('td', hora.slice(11, 19)), el('td', nome), el('td', JSON.stringify(resto)));
        tabela.append(tr);
      }
      d.append(tabela);
      return d;
    }),
  );
}

async function acompanhar(id) {
  for (let i = 0; i < 90; i++) {
    const t = await api(`/tarefas/${id}`);
    desenhar(t);
    if (t.status === 'concluida' || t.status === 'erro') break;
    await new Promise((ok) => setTimeout(ok, 2000));
  }
  carregarTarefas();
}

$('teto').value = cfg.tetoPadraoUsdc;
$('botao-entrar').onclick = entrar;
$('form-pedido').onsubmit = async (ev) => {
  ev.preventDefault();
  $('erro').textContent = '';
  const pedido = $('pedido').value.trim();
  if (!pedido) { $('erro').textContent = 'Escreva o pedido primeiro.'; return; }
  try {
    const { tarefa_id } = await api('/tarefas', {
      method: 'POST',
      body: JSON.stringify({ pedido, teto_usdc: $('teto').value.trim() }),
    });
    acompanhar(tarefa_id);
  } catch (erro) {
    $('erro').textContent = erro.message;
  }
};

const params = new URLSearchParams(location.search);
if (params.get('code')) {
  await trocarCodigo(params.get('code'), params.get('state')).catch((e) => { $('erro').textContent = e.message; });
}
mostrarTela();
