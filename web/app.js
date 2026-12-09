'use strict';
const $ = id => document.getElementById(id);
const sem_acentos = t => t.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase();
const num = v => v === '' ? null : Number(v);
const fmt = (v, casas = 2) => v.toLocaleString('pt-PT', {maximumFractionDigits: casas});
const intervalo = ([a, b], casas = 2) => fmt(a, casas) === fmt(b, casas) ? fmt(a, casas) : `${fmt(a, casas)}–${fmt(b, casas)}`;

let catalogo = [];
let escolhido = null;
let pedido = 0;
let frequenciaEscolhida = {};

function el(tag, texto, classe) {
  const n = document.createElement(tag);
  if (texto != null) n.textContent = texto;
  if (classe) n.className = classe;
  return n;
}

function frequencia(tomas) {
  if (tomas === 1) return '1 vez por dia';
  const horas = 24 / tomas;
  return Number.isInteger(horas) ? `de ${horas} em ${horas} horas` : `${tomas} vezes por dia`;
}

function unidade(por, valor) {
  return por === 'mL' || valor <= 1 ? por : por + 's';
}

/* ---------- pesquisa ---------- */
const sugestoes = $('sugestoes');
let ativo = -1;

function mostrarSugestoes() {
  const termos = sem_acentos($('pesquisa').value.trim()).split(/\s+/).filter(Boolean);
  sugestoes.replaceChildren();
  ativo = -1;
  const lista = termos.length
    ? catalogo.filter(m => termos.every(t => sem_acentos(`${m.nome} ${m.substancia} ${m.apresentacao}`).includes(t)))
    : catalogo;
  for (const m of lista.slice(0, 8)) {
    const li = el('li', m.nome);
    li.role = 'option';
    li.append(el('small', `${m.substancia} · ${m.apresentacao}`));
    li.addEventListener('mousedown', e => { e.preventDefault(); escolher(m); });
    sugestoes.append(li);
  }
  if (!lista.length) sugestoes.append(el('li', 'Sem resultados'));
  sugestoes.hidden = false;
  $('pesquisa').setAttribute('aria-expanded', 'true');
}

function fecharSugestoes() {
  sugestoes.hidden = true;
  $('pesquisa').setAttribute('aria-expanded', 'false');
}

function escolher(m) {
  escolhido = m;
  $('pesquisa').value = `${m.nome} ${m.apresentacao}`;
  fecharSugestoes();
  calcular();
}

$('pesquisa').addEventListener('focus', () => { $('pesquisa').select(); mostrarSugestoes(); });
$('pesquisa').addEventListener('input', () => { escolhido = null; mostrarSugestoes(); });
$('pesquisa').addEventListener('blur', fecharSugestoes);
$('pesquisa').addEventListener('keydown', e => {
  const itens = [...sugestoes.querySelectorAll('li[role=option]')];
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    ativo = (ativo + (e.key === 'ArrowDown' ? 1 : -1) + itens.length) % itens.length;
    itens.forEach((li, i) => li.setAttribute('aria-selected', i === ativo));
  } else if (e.key === 'Enter' && itens.length) {
    e.preventDefault();
    itens[Math.max(ativo, 0)].dispatchEvent(new Event('mousedown'));
  } else if (e.key === 'Escape') {
    fecharSugestoes();
  }
});

/* ---------- cálculo ---------- */
let espera;
for (const id of ['idade', 'peso', 'unidade']) {
  $(id).addEventListener('input', () => { clearTimeout(espera); espera = setTimeout(calcular, 250); });
}

async function calcular() {
  const area = $('resultado');
  if (!escolhido) { area.hidden = true; return; }
  const meu = ++pedido;
  const corpo = {medicamento: escolhido.id, idade: num($('idade').value), unidade: $('unidade').value, peso: num($('peso').value)};
  let r;
  try {
    const resposta = await fetch('/api/calcular', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(corpo)});
    r = await resposta.json();
  } catch {
    r = {estado: 'erro', mensagem: 'Sem ligação ao servidor local.'};
  }
  if (meu !== pedido) return;
  desenhar(r);
}

function cabecalho(r) {
  const topo = el('div', null, 'cabecalho');
  const titulo = el('div');
  titulo.append(el('h2', r.medicamento ?? escolhido.nome), el('p', r.apresentacao ?? escolhido.apresentacao));
  topo.append(titulo, el('span', r.validado ? 'Validado' : r.automatica ? 'Extração automática · por validar' : 'Por validar', 'selo'));
  return topo;
}

function desenhar(r) {
  const area = $('resultado');
  area.replaceChildren(cabecalho(r));
  area.hidden = false;

  if (r.estado !== 'calculado') {
    area.append(el('p', r.mensagem, 'vazio'));
    if (r.excerto) area.append(el('blockquote', r.excerto));
    if (r.faixas_do_rcm) area.append(el('p', 'Faixas no RCM: ' + r.faixas_do_rcm, 'fonte'));
    return;
  }

  const [principal, ...outros] = r.resultados;
  area.append(blocoPrincipal(principal, r));
  for (const aviso of [...r.avisos, ...principal.avisos]) area.append(el('p', aviso, 'aviso'));

  const como = el('details', null, 'mais');
  como.append(el('summary', 'Como foi calculado'));
  const opcao = opcaoAtual(principal);
  como.append(el('div', opcao.conta, 'conta'), el('blockquote', principal.excerto));
  const f = r.fonte || {};
  como.append(el('p', [f.documento, f.secao && 'secção ' + f.secao, principal.pagina && 'p. ' + principal.pagina].filter(Boolean).join(' · '), 'fonte'));
  area.append(como);

  if (outros.length) {
    const mais = el('details', null, 'mais');
    mais.append(el('summary', outros.length === 1 ? 'Outro esquema do RCM' : `Outros ${outros.length} esquemas do RCM`));
    for (const o of outros) {
      const op = o.opcoes[0];
      const linha = el('div', null, 'outro');
      linha.append(el('b', o.indicacao ? `${o.descricao} — ${o.indicacao}` : o.descricao),
        el('span', `${o.ate ? 'até ' : ''}${intervalo(op.quantidade_toma)} ${unidade(op.unidade_quantidade, op.quantidade_toma[1])} · ${intervalo(op.mg_toma, 1)} mg por toma · ${frequencia(op.tomas_dia)}`));
      mais.append(linha);
    }
    area.append(mais);
  }
}

function opcaoAtual(esquema) {
  const t = frequenciaEscolhida[esquema.esquema];
  return esquema.opcoes.find(o => o.tomas_dia === t) ?? esquema.opcoes[0];
}

function blocoPrincipal(esquema, r) {
  const bloco = el('div');
  const op = opcaoAtual(esquema);
  const dose = el('p', `${esquema.ate ? 'até ' : ''}${intervalo(op.quantidade_toma)}`, 'dose');
  dose.append(el('small', unidade(op.unidade_quantidade, op.quantidade_toma[1])));
  const detalhe = el('p', null, 'detalhe');
  detalhe.append(el('strong', frequencia(op.tomas_dia)), ` · ${intervalo(op.mg_toma, 1)} mg por toma · ${intervalo(op.mg_dia, 1)} mg/dia`);
  bloco.append(dose, detalhe);
  if (esquema.indicacao) bloco.append(el('p', esquema.indicacao, 'fonte'));
  if (op.limitado_por.length) bloco.append(el('p', 'Limitado pelo ' + op.limitado_por.join(' e '), 'fonte'));
  if (esquema.opcoes.length > 1) {
    const escolhas = el('div', null, 'frequencias');
    for (const o of esquema.opcoes) {
      const b = el('button', o.tomas_dia === 1 ? '1×/dia' : `${o.tomas_dia}×/dia`);
      b.type = 'button';
      b.setAttribute('aria-pressed', o === op);
      b.addEventListener('click', () => { frequenciaEscolhida[esquema.esquema] = o.tomas_dia; desenhar(r); });
      escolhas.append(b);
    }
    bloco.append(escolhas);
  }
  return bloco;
}

/* ---------- importar RCM ---------- */
$('form-rcm').addEventListener('submit', async e => {
  e.preventDefault();
  const ficheiro = $('pdf').files[0];
  const botao = e.target.querySelector('button');
  if (!ficheiro) return;
  botao.disabled = true;
  $('estado-rcm').textContent = 'A ler o RCM… pode demorar um minuto.';
  try {
    const resposta = await fetch('/api/extrair', {method: 'POST', body: ficheiro,
      headers: {'Content-Type': 'application/pdf', 'X-Nome-Ficheiro': encodeURIComponent(ficheiro.name)}});
    const r = await resposta.json();
    if (!resposta.ok) throw new Error(r.erro);
    $('estado-rcm').textContent = r.bloqueada
      ? `Extraído, mas bloqueado para revisão: ${r.problemas.join(' ')}`
      : `${r.nome} ${r.apresentacao}: ${r.esquemas} esquema(s) adicionados. Já aparece na pesquisa (por validar).`;
    await carregarCatalogo();
  } catch (erro) {
    $('estado-rcm').textContent = erro.message || 'Não foi possível ler o PDF.';
  } finally {
    botao.disabled = false;
  }
});

async function carregarCatalogo() {
  catalogo = await (await fetch('/api/medicamentos')).json();
}
carregarCatalogo();
