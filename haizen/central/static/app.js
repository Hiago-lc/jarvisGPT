/* Central HAIZEN — página única, sem bibliotecas externas. */
"use strict";

// ── utilidades ────────────────────────────────────────────────────────────
const $ = (sel, raiz = document) => raiz.querySelector(sel);
const $$ = (sel, raiz = document) => [...raiz.querySelectorAll(sel)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const moedaFmt = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const moeda = (v) => moedaFmt.format(v || 0);
const moedaCurta = (v) => (Math.abs(v) >= 1000 ? `R$ ${(v / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} mil` : moeda(v));
const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const MESES_LONGOS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];
const dataBr = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : "");
const hojeIso = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10); };
const valorCampo = (v) => (v || v === 0 ? Number(v).toFixed(2).replace(".", ",") : "");
const guardar = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (_) { /* sem armazenamento */ } };
const lembrar = (k, padrao) => { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : padrao; } catch (_) { return padrao; } };

async function api(metodo, caminho, corpo) {
  const r = await fetch(`/api/${caminho}`, {
    method: metodo,
    headers: { "X-Central": "1", "Content-Type": "application/json" },
    body: corpo === undefined ? undefined : JSON.stringify(corpo),
  });
  const dados = await r.json().catch(() => ({}));
  if (r.status === 401 && dados.login) { location.href = dados.login; throw new Error("faça login de novo"); }
  if (!r.ok) throw new Error(dados.erro || `Erro ${r.status}`);
  return dados;
}

function avisar(texto) {
  const el = $("#aviso");
  el.textContent = texto;
  el.hidden = false;
  clearTimeout(avisar.t);
  avisar.t = setTimeout(() => { el.hidden = true; }, 3200);
}

let OPCOES = null;
async function opcoes(recarregar = false) {
  if (!OPCOES || recarregar) OPCOES = await api("GET", "opcoes");
  return OPCOES;
}
const nomeCliente = (id) => (OPCOES?.clientes.find((c) => c.id === id) || {}).nome || "";

// ── diálogo de formulário ─────────────────────────────────────────────────
function campo({ nome, rotulo, tipo = "text", valor = "", opcoes: ops, largo, obrig, ajuda }) {
  const cls = largo ? ' class="largo"' : "";
  const req = obrig ? " required" : "";
  if (tipo === "select") {
    const itens = ops.map((o) => {
      const [v, t] = Array.isArray(o) ? o : [o, o];
      return `<option value="${esc(v)}"${String(v) === String(valor ?? "") ? " selected" : ""}>${esc(t)}</option>`;
    }).join("");
    return `<label${cls}>${esc(rotulo)}<select name="${nome}"${req}>${itens}</select></label>`;
  }
  if (tipo === "textarea") return `<label${cls}>${esc(rotulo)}<textarea name="${nome}"${req}>${esc(valor)}</textarea></label>`;
  if (tipo === "checkbox") return `<label class="caixa${largo ? " largo" : ""}"><input type="checkbox" name="${nome}"${valor ? " checked" : ""}> ${esc(rotulo)}</label>`;
  const extra = tipo === "dinheiro" ? ' inputmode="decimal" placeholder="0,00"' : "";
  const t = tipo === "dinheiro" ? "text" : tipo;
  return `<label${cls}>${esc(rotulo)}<input type="${t}" name="${nome}" value="${esc(valor)}"${extra}${req}>${ajuda ? `<small>${esc(ajuda)}</small>` : ""}</label>`;
}

function lerFormulario(form) {
  const out = {};
  for (const el of form.elements) {
    if (!el.name) continue;
    out[el.name] = el.type === "checkbox" ? el.checked : el.value;
  }
  return out;
}

/* Abre o diálogo; cada ação recebe os valores do formulário e pode devolver
   uma promessa. Se ela falhar, a mensagem aparece no próprio diálogo. */
function dialogo({ titulo, corpo, acoes, aoAbrir }) {
  const dlg = $("#dialogo");
  $("#dialogo-titulo").textContent = titulo;
  $("#dialogo-corpo").innerHTML = corpo;
  const erro = $("#dialogo-erro");
  erro.hidden = true;
  const rodape = $("#dialogo-acoes");
  rodape.innerHTML = "";
  for (const a of acoes) {
    const b = document.createElement("button");
    b.type = a.enviar ? "submit" : "button";
    b.className = `botao ${a.classe || ""}`;
    b.textContent = a.texto;
    b.addEventListener("click", async (ev) => {
      ev.preventDefault();
      const form = $("#dialogo-form");
      if (a.enviar && !form.reportValidity()) return;
      try {
        b.disabled = true;
        const fechar = await a.acao(lerFormulario(form));
        if (fechar !== false) dlg.close();
      } catch (e) {
        erro.textContent = e.message;
        erro.hidden = false;
      } finally {
        b.disabled = false;
      }
    });
    rodape.appendChild(b);
  }
  if (!dlg.open) dlg.showModal();
  if (aoAbrir) aoAbrir($("#dialogo-corpo"));
  const primeiro = $("#dialogo-corpo input, #dialogo-corpo select, #dialogo-corpo textarea");
  if (primeiro) primeiro.focus();
}
$("[data-fechar]").addEventListener("click", () => $("#dialogo").close());

// Confirmação que não fecha o diálogo de quem pediu: um segundo <dialog>.
const confirmarExclusao = (texto) => new Promise((ok) => {
  const d = document.createElement("dialog");
  d.className = "confirmar";
  d.innerHTML = `<p>${esc(texto)}</p><div class="dialogo-acoes"><button class="botao" value="nao">Cancelar</button><button class="botao perigo" value="sim">Excluir</button></div>`;
  document.body.appendChild(d);
  d.addEventListener("click", (e) => { const v = e.target.closest("button")?.value; if (v) { d.close(); ok(v === "sim"); } });
  d.addEventListener("close", () => { d.remove(); ok(false); });
  d.showModal();
});

const confirmar = (texto) => new Promise((ok) => {
  dialogo({
    titulo: "Confirmar", corpo: `<p>${esc(texto)}</p>`,
    acoes: [{ texto: "Cancelar", acao: () => ok(false) }, { texto: "Apagar", classe: "perigo", acao: () => ok(true) }],
  });
});

// Pergunta de sim/não com o texto do botão certo, sem fechar o diálogo de quem pediu.
const confirmarAcao = (texto, botao = "Confirmar", nao = "Cancelar") => new Promise((ok) => {
  const d = document.createElement("dialog");
  d.className = "confirmar";
  d.innerHTML = `<p>${esc(texto)}</p><div class="dialogo-acoes"><button class="botao" value="nao">${esc(nao)}</button><button class="botao primario" value="sim">${esc(botao)}</button></div>`;
  document.body.appendChild(d);
  d.addEventListener("click", (e) => { const v = e.target.closest("button")?.value; if (v) { d.close(); ok(v === "sim"); } });
  d.addEventListener("close", () => { d.remove(); ok(false); });
  d.showModal();
});

// ── roteamento ────────────────────────────────────────────────────────────
const ROTAS = {};
const main = $("#conteudo");

// Dentro da janela do Atlas (?embutido=1), o próprio Atlas já conversa e
// ouve: a central esconde o chat dela para não haver dois assistentes.
const EMBUTIDO = new URLSearchParams(location.search).has("embutido");
if (EMBUTIDO) document.body.classList.add("embutido");

// Dentro da janela do Atlas (?app=1) a interface é a própria janela: a tela
// Atlas comanda o Atlas nativo (voz, PC), pela ponte /api/janela.
const APP = new URLSearchParams(location.search).has("app");
if (APP) document.body.classList.add("app");
let PONTE = false;          // a janela do Atlas está aberta e respondendo
let NATIVO = null;          // quem, na tela atual, quer saber do estado da janela

// Modo exportação (PDF/JPG dos indicadores): a página sai sem menu, botões e chat.
const EXPORTANDO = new URLSearchParams(location.search).has("exportar");
if (EXPORTANDO) document.documentElement.classList.add("exportando");

// Visual da sede: prédio como central e telas em janelas. Só a janela do Atlas no PC (?app=1) e a
// exportação de PDF/JPG usam o layout simples (lá não há espaço para o prédio).
const TEMA_PIXEL = !APP && !EXPORTANDO;
const SEDE_ATIVA = TEMA_PIXEL && !EMBUTIDO && typeof EscritorioIso !== "undefined";
document.body.classList.toggle("tema-pixel", TEMA_PIXEL);
document.body.classList.toggle("sede", SEDE_ATIVA);
if (!SEDE_ATIVA) document.body.classList.remove("carregando");

// Celular: a doca não cabe. O botão "Menu" fica sempre à vista e abre todas as telas em grade.
if (TEMA_PIXEL) {
  const trilho = document.querySelector(".trilho");
  const mais = document.createElement("button");
  mais.type = "button"; mais.className = "trilho-mais"; mais.setAttribute("aria-expanded", "false");
  mais.innerHTML = '<svg class="nav-icone" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/></svg><span>Menu</span>';
  trilho.appendChild(mais);
  const fecharMenu = () => { document.body.classList.remove("menu-aberto"); mais.setAttribute("aria-expanded", "false"); mais.lastChild.textContent = "Menu"; };
  mais.addEventListener("click", (e) => {
    e.stopPropagation();
    const abrir = !document.body.classList.contains("menu-aberto");
    document.body.classList.toggle("menu-aberto", abrir);
    mais.setAttribute("aria-expanded", String(abrir));
    mais.lastChild.textContent = abrir ? "Fechar" : "Menu";
    if (abrir) trilho.scrollTop = 0;
  });
  trilho.addEventListener("click", (e) => { if (e.target.closest("a, .trilho-botao")) fecharMenu(); });
  document.addEventListener("click", (e) => { if (!e.target.closest(".trilho")) fecharMenu(); });
  window.addEventListener("hashchange", fecharMenu);
}
setTimeout(() => document.body.classList.remove("carregando"), 4000);

async function navegar() {
  const padrao = SEDE_ATIVA ? "sede" : PONTE ? "jarvis" : "painel";
  const [rota, param] = (location.hash.replace(/^#\/?/, "") || padrao).split("/");
  const tela = ROTAS[rota] && !(EMBUTIDO && !PONTE && rota === "jarvis") ? rota : padrao;
  if (SEDE_ATIVA) abrirJanela(tela);
  $$(".trilho nav a").forEach((a) => {
    if (a.dataset.rota === tela) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  clearInterval(navegar.timer);
  NATIVO = null;
  if (CONVERSA.ligada && tela !== "jarvis") desligarConversa();   // sair da tela desliga o microfone
  try {
    await opcoes();
    chatDaTela(tela);
    await ROTAS[tela](param);
  } catch (e) {
    main.innerHTML = `<p class="erro">Não consegui carregar esta tela: ${esc(e.message)}. Confira se o Atlas está aberto e recarregue a página.</p>`;
  }
  atualizarSelo();
}
window.addEventListener("hashchange", navegar);

async function atualizarSelo() {
  try {
    const t = await api("GET", "trabalhos?status=aguardando_aprovacao&limite=99");
    const s = $("#selo-agentes");
    s.hidden = !t.length;
    s.textContent = t.length;
    s.title = `${t.length} entrega(s) aguardando sua aprovação`;
  } catch (_) { /* silencioso */ }
  try {
    const tr = await api("GET", "trafego");
    const n = tr.acoes.filter((a) => a.status === "proposta").length;
    const s = $("#selo-trafego");
    s.hidden = !n;
    s.textContent = n;
    s.title = `${n} otimização(ões) do Meta Ads esperando sua aprovação`;
  } catch (_) { /* silencioso */ }
  try {
    const ga = await api("GET", "googleads");
    const n = ga.contas.filter((c) => c.ativo).reduce((t, c) => t + c.propostas.length, 0);
    const s = $("#selo-googleads");
    s.hidden = !n; s.textContent = n; s.title = `${n} mudança(s) no Google Ads esperando sua aprovação`;
  } catch (_) { /* silencioso */ }
  try {
    const ec = await api("GET", "ecommerce");
    const n = ec.lojas.reduce((t, l) => t + l.propostas.length, 0);
    const s = $("#selo-ecommerce");
    s.hidden = !n;
    s.textContent = n;
    s.title = `${n} mudança(s) nas lojas esperando sua aprovação`;
  } catch (_) { /* silencioso */ }
  try {
    const so = await api("GET", "social");
    const posts = so.itens.filter((i) => ["ideia", "pronto"].includes(i.status)).length;
    const coms = (so.operando?.comentarios || []).filter((c) => c.status === "sugerido").length;
    const n = posts + coms;
    const s = $("#selo-social");
    s.hidden = !n;
    s.textContent = n;
    s.title = `${posts} post(s) e ${coms} resposta(s) de comentário esperando você`;
  } catch (_) { /* silencioso */ }
  sedeSelos();
}

// ── período ───────────────────────────────────────────────────────────────
function periodoPadrao(tipo) {
  const d = new Date();
  const y = d.getFullYear(), m = d.getMonth();
  const iso = (a, b, c) => `${a}-${String(b + 1).padStart(2, "0")}-${String(c).padStart(2, "0")}`;
  const fimMes = (a, b) => new Date(a, b + 1, 0).getDate();
  if (tipo === "anterior") { const a = m === 0 ? y - 1 : y, b = m === 0 ? 11 : m - 1; return { tipo, de: iso(a, b, 1), ate: iso(a, b, fimMes(a, b)) }; }
  if (tipo === "ano") return { tipo, de: `${y}-01-01`, ate: `${y}-12-31` };
  return { tipo: "mes", de: iso(y, m, 1), ate: iso(y, m, fimMes(y, m)) };
}

function descreverPeriodo(p) {
  if (p.de.slice(0, 7) === p.ate.slice(0, 7)) return `em ${MESES_LONGOS[+p.de.slice(5, 7) - 1]} de ${p.de.slice(0, 4)}`;
  if (p.de.endsWith("-01-01") && p.ate.endsWith("-12-31") && p.de.slice(0, 4) === p.ate.slice(0, 4)) return `em ${p.de.slice(0, 4)}`;
  return `de ${dataBr(p.de)} a ${dataBr(p.ate)}`;
}

function seletorPeriodo(p, aoMudar) {
  const html = `
    <div class="filtros" role="group" aria-label="Período">
      <div class="grupo">
        <button type="button" data-p="mes" aria-pressed="${p.tipo === "mes"}">Este mês</button>
        <button type="button" data-p="anterior" aria-pressed="${p.tipo === "anterior"}">Mês anterior</button>
        <button type="button" data-p="ano" aria-pressed="${p.tipo === "ano"}">Este ano</button>
      </div>
      <label class="campo-data">De <input type="date" name="de" value="${p.de}"></label>
      <label class="campo-data">até <input type="date" name="ate" value="${p.ate}"></label>
    </div>`;
  const ligar = (raiz) => {
    $$("[data-p]", raiz).forEach((b) => b.addEventListener("click", () => aoMudar(periodoPadrao(b.dataset.p))));
    $$('input[type="date"]', raiz).forEach((i) => i.addEventListener("change", () => {
      const de = $('input[name="de"]', raiz).value, ate = $('input[name="ate"]', raiz).value;
      if (de && ate) aoMudar({ tipo: "livre", de, ate });
    }));
  };
  return { html, ligar };
}

// ── painel ────────────────────────────────────────────────────────────────
function regua(serie, mesFoco) {
  const max = Math.max(1, ...serie.map((s) => Math.max(s.receita, s.custos)));
  const n = serie.length, l = 100 / n, alt = 150;
  const barras = serie.map((s, i) => {
    const h = (s.receita / max) * alt, hc = (s.custos / max) * alt;
    const foco = s.mes === mesFoco;
    const x = i * l + l * 0.18, w = l * 0.64;
    const titulo = `${MESES[+s.mes.slice(5) - 1]} ${s.mes.slice(0, 4)}: recebido ${moeda(s.receita)}, pago ${moeda(s.custos)}`;
    return `<g><title>${esc(titulo)}</title>
      <rect x="${x}%" y="${alt - h}" width="${w}%" height="${Math.max(h, 1)}" rx="2" fill="${foco ? "#9BC53D" : "#C9D6D3"}"/>
      ${hc > 0 ? `<rect x="${x}%" y="${alt - hc}" width="${w}%" height="2" fill="#0B1D23"/>` : ""}</g>`;
  }).join("");
  const rotulos = serie.map((s) => `<span${s.mes === mesFoco ? ' style="color:#0E1A1E;font-weight:600"' : ""}>${MESES[+s.mes.slice(5) - 1]}</span>`).join("");
  return `<div class="regua" aria-label="Recebido por mês nos últimos 12 meses">
    <svg viewBox="0 0 100 ${alt}" preserveAspectRatio="none" role="img">${barras}</svg>
    <div class="regua-legenda">${rotulos}</div>
    <p class="resultado-legenda" style="font-size:12px;margin-top:8px">Barra: recebido no mês. Traço escuro: custos pagos.</p>
  </div>`;
}

function barras(itens, chave, max) {
  if (!itens.length) return '<p class="vazio">Nada no período.</p>';
  const topo = max || Math.max(...itens.map((i) => i.valor));
  return `<ul class="barras">${itens.map((i) => `
    <li><span class="nome" title="${esc(i[chave])}">${esc(i[chave])}</span>
      <span class="trilha"><span class="cheio" style="width:${Math.max(2, (i.valor / topo) * 100)}%"></span></span>
      <span class="valor">${moeda(i.valor)}</span></li>`).join("")}</ul>`;
}

ROTAS.painel = async () => {
  let p = lembrar("central.periodo", periodoPadrao("mes"));
  if (!p || !p.de || !p.ate) p = periodoPadrao("mes");      // valor de outra tela ou corrompido
  const [d, rot] = await Promise.all([api("GET", `painel?de=${p.de}&ate=${p.ate}`), api("GET", "rotina").catch(() => null)]);
  const sel = seletorPeriodo(p, (novo) => { guardar("central.periodo", novo); ROTAS.painel(); });
  const hoje = hojeIso();
  const proximas = d.proximas_tarefas.map((t) => {
    const atrasada = t.data_entrega && t.data_entrega < hoje;
    return `<li><span>${esc(t.titulo)}${t.cliente_nome ? ` <span class="meta">${esc(t.cliente_nome)}</span>` : ""}</span>
      <span class="meta${atrasada ? " atrasada" : ""}">${t.data_entrega ? (atrasada ? "atrasada, " : "") + dataBr(t.data_entrega) : "sem data"}</span></li>`;
  }).join("") || '<li><span class="meta">Nenhuma tarefa aberta.</span></li>';
  const funil = d.pipeline.map((e) => `<div class="${e.etapa === "Ganho" ? "ganho" : ""}"><span>${esc(e.etapa)}</span><strong>${e.quantidade}</strong><span>${moedaCurta(e.valor)}</span></div>`).join("");
  main.innerHTML = `
    <div class="topo"><div><h1>Painel</h1><p class="sub">Como está a HAIZEN ${esc(descreverPeriodo(d.periodo))}</p></div>${sel.html}</div>
    ${rot ? htmlRotina(rot) : ""}
    <section class="resultado" aria-label="Resultado do período">
      <div>
        <p class="resultado-legenda">Lucro ${esc(descreverPeriodo(d.periodo))}</p>
        <p class="resultado-numero${d.lucro < 0 ? " negativo" : ""}">${moeda(d.lucro)}</p>
        <div class="resultado-partes">
          <div class="parte entra"><strong>${moeda(d.receita)}</strong><span>recebido</span></div>
          <div class="parte"><strong>${moeda(d.custos)}</strong><span>pago em custos</span></div>
          <div class="parte"><strong>${d.margem.toLocaleString("pt-BR")}%</strong><span>de margem</span></div>
        </div>
      </div>
      ${regua(d.serie, d.periodo.ate.slice(0, 7))}
    </section>
    <section class="faixa" aria-label="Pendências">
      <a href="#/financeiro/receitas" class="${d.vencido > 0 ? "alerta" : ""}"><strong>${moeda(d.a_receber)}</strong><span>a receber${d.vencido > 0 ? `, ${moeda(d.vencido)} vencido` : ""}</span></a>
      <a href="#/financeiro/despesas"><strong>${moeda(d.a_pagar)}</strong><span>a pagar</span></a>
      <a href="#/tarefas" class="${d.tarefas_atrasadas ? "alerta" : ""}"><strong>${d.tarefas_atrasadas}</strong><span>${d.tarefas_atrasadas === 1 ? "tarefa atrasada" : "tarefas atrasadas"} de ${d.tarefas_abertas} abertas</span></a>
      <a href="#/agentes"><strong>${d.entregas_aguardando}</strong><span>${d.entregas_aguardando === 1 ? "entrega dos agentes" : "entregas dos agentes"} para aprovar</span></a>
    </section>
    <div class="colunas">
      <section class="bloco"><div class="bloco-topo"><h2>Quem pagou no período</h2><a href="#/clientes">Clientes</a></div>${barras(d.top_clientes, "cliente")}</section>
      <section class="bloco"><div class="bloco-topo"><h2>Próximas entregas</h2><a href="#/tarefas">Tarefas</a></div><ul class="lista">${proximas}</ul></section>
      <section class="bloco"><div class="bloco-topo"><h2>Custos por categoria</h2><a href="#/financeiro/despesas">Despesas</a></div>${barras(d.categorias, "categoria")}</section>
      <section class="bloco"><div class="bloco-topo"><h2>Pipeline</h2><a href="#/pipeline">Abrir</a></div><div class="funil">${funil}</div>
        <p class="sub" style="font-size:13px">${d.tarefas_concluidas} ${d.tarefas_concluidas === 1 ? "tarefa concluída" : "tarefas concluídas"} ${esc(descreverPeriodo(d.periodo))}.</p></section>
    </div>`;
  sel.ligar(main);
  if (rot) ligarRotina(rot);
};

// ── rotina: resumo do dia, cobranças, relatórios mensais ──────────────────
function htmlRotina(r) {
  const blocos = Object.entries(r.resumo.blocos || {});
  const resumo = blocos.length
    ? blocos.map(([nome, itens]) => `<div class="hoje-bloco"><h3>${esc(nome)}</h3><ul>${itens.map((i) => `<li>${esc(i)}</li>`).join("")}</ul></div>`).join("")
    : '<p class="vazio">Nada pendente hoje. Dia livre para produzir.</p>';
  const cob = (r.cobrancas || []).map((c) => `<li><span>${esc(c.cliente || c.descricao || "Cliente")} · ${moeda(c.valor)} · vence ${dataBr(c.vencimento)}
      <span class="meta">${{ antes: "lembrete antes", dia: "vence hoje", atraso: "em atraso" }[c.etapa] || ""}${c.status === "falhou" ? " · não enviou" : ""}</span></span>
      <span class="hoje-botoes"><button class="botao pequeno" data-cob-ver="${c.id}">Revisar e enviar</button><button class="botao pequeno" data-cob-desc="${c.id}">Descartar</button></span></li>`).join("");
  const rel = (r.relatorios || []).filter((x) => x.status !== "enviado").map((x) => `<li><span>${esc(x.cliente || x.conta)} · ${esc(x.mes)}
      <span class="meta">${{ gerando: "gerando…", pronto: "pronto para aprovar", aprovado: "aprovado, falta enviar", erro: "erro: " + esc((x.erro || "").slice(0, 80)) }[x.status] || x.status}</span></span>
      <span class="hoje-botoes">${["pronto", "aprovado"].includes(x.status) ? `<a class="botao pequeno" href="/api/rotina/relatorios/${x.id}/pdf" target="_blank" rel="noopener">Ver PDF</a>` : ""}
      ${x.status === "pronto" ? `<button class="botao pequeno primario" data-rel-aprovar="${x.id}">Aprovar</button>` : ""}
      ${x.status === "aprovado" ? `<button class="botao pequeno primario" data-rel-enviar="${x.id}">Enviar ao cliente</button>` : ""}</span></li>`).join("");
  return `<section class="bloco hoje" aria-label="Hoje">
    <div class="bloco-topo"><h2>${esc(r.resumo.titulo)}</h2><span class="hoje-botoes">
      <button class="botao pequeno" id="rotina-enviar">Mandar no meu WhatsApp</button>
      <button class="botao pequeno" id="rotina-ajustes">Rotina</button></span></div>
    <div class="hoje-grade">${resumo}</div>
    ${cob ? `<h3 class="hoje-sub">Cobranças para aprovar</h3><ul class="lista hoje-lista">${cob}</ul>` : ""}
    ${rel ? `<h3 class="hoje-sub">Relatórios mensais de tráfego</h3><ul class="lista hoje-lista">${rel}</ul>` : ""}
  </section>`;
}

function ligarRotina(r) {
  const recarregar = () => ROTAS.painel();
  $("#rotina-enviar")?.addEventListener("click", async () => {
    try { const x = await api("POST", "rotina/resumo/enviar"); avisar(x.whatsapp ? "Resumo enviado no seu WhatsApp" : "Configure seu WhatsApp em Rotina"); } catch (e) { avisar(e.message); }
  });
  $("#rotina-ajustes")?.addEventListener("click", () => ajustesRotina(r));
  $$("[data-cob-desc]").forEach((b) => b.addEventListener("click", async () => {
    await api("POST", `rotina/cobrancas/${b.dataset.cobDesc}/descartar`); avisar("Lembrete descartado"); recarregar();
  }));
  $$("[data-cob-ver]").forEach((b) => b.addEventListener("click", () => {
    const c = r.cobrancas.find((x) => String(x.id) === b.dataset.cobVer);
    dialogo({
      titulo: `Cobrança · ${c.cliente || "cliente"}`,
      corpo: `<div class="campos">
        ${campo({ nome: "contato", rotulo: "WhatsApp do cliente", valor: c.contato, largo: true, ajuda: "Nome do contato ou número com DDD" })}
        ${campo({ nome: "texto", rotulo: "Mensagem", tipo: "textarea", valor: c.texto, largo: true })}</div>
        <p class="sub">A mensagem só sai quando você clicar em Enviar.</p>`,
      acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Enviar no WhatsApp", classe: "primario", enviar: true, acao: async (v) => {
        const x = await api("POST", `rotina/cobrancas/${c.id}/enviar`, v);
        if (x.status !== "enviada") throw new Error(`Não enviou: ${x.erro || "confira o WhatsApp"}`);
        avisar("Cobrança enviada"); recarregar();
      } }],
    });
  }));
  $$("[data-rel-aprovar]").forEach((b) => b.addEventListener("click", async () => {
    try { await api("POST", `rotina/relatorios/${b.dataset.relAprovar}/aprovar`); avisar("Aprovado: o PDF foi para a pasta do cliente"); recarregar(); } catch (e) { avisar(e.message); }
  }));
  $$("[data-rel-enviar]").forEach((b) => b.addEventListener("click", () => {
    const x = r.relatorios.find((y) => String(y.id) === b.dataset.relEnviar);
    dialogo({
      titulo: `Relatório · ${x.cliente || x.conta}`,
      corpo: `<div class="campos">
        ${campo({ nome: "contato", rotulo: "WhatsApp do cliente (vazio = o do cadastro)", valor: "", largo: true })}
        ${campo({ nome: "texto", rotulo: "Mensagem", tipo: "textarea", valor: x.mensagem, largo: true })}</div>
        <p class="sub">Depois de enviar, anexe o PDF na conversa (ele está na pasta do cliente, em "Relatórios de tráfego").</p>`,
      acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Enviar no WhatsApp", classe: "primario", enviar: true, acao: async (v) => {
        await api("POST", `rotina/relatorios/${x.id}/enviar`, v); avisar("Mensagem enviada"); recarregar();
      } }],
    });
  }));
}

function ajustesRotina(r) {
  const c = r.config;
  dialogo({
    titulo: "Rotina diária",
    corpo: `<div class="campos">
      ${campo({ nome: "resumo_ativo", rotulo: "Resumo da manhã", tipo: "checkbox", valor: c.resumo_ativo })}
      ${campo({ nome: "resumo_horario", rotulo: "Horário", tipo: "time", valor: c.resumo_horario })}
      ${campo({ nome: "resumo_whatsapp", rotulo: "Mandar no meu WhatsApp", tipo: "checkbox", valor: c.resumo_whatsapp })}
      ${campo({ nome: "whatsapp_contato", rotulo: "Meu WhatsApp (o seu, não de cliente)", valor: c.whatsapp_contato, ajuda: r.contato && !c.whatsapp_contato ? `Usando o da tela Tráfego: ${r.contato}` : "" })}
      ${campo({ nome: "backup_ativo", rotulo: "Backup diário do banco", tipo: "checkbox", valor: c.backup_ativo })}
      ${campo({ nome: "backup_dias", rotulo: "Guardar quantos dias", tipo: "number", valor: c.backup_dias })}
      ${campo({ nome: "backup_pasta", rotulo: "Pasta do backup", valor: c.backup_pasta, largo: true, ajuda: `Vazio = ${r.pasta_backup}${r.backups.length ? ` · último: ${r.backups[0].dia}` : ""}` })}
      ${campo({ nome: "cobranca_ativa", rotulo: "Preparar lembretes de cobrança", tipo: "checkbox", valor: c.cobranca_ativa })}
      ${campo({ nome: "cobranca_dias_antes", rotulo: "Dias antes do vencimento", tipo: "number", valor: c.cobranca_dias_antes })}
      ${campo({ nome: "cobranca_dias_atraso", rotulo: "Dias depois (atraso)", tipo: "number", valor: c.cobranca_dias_atraso })}
      ${campo({ nome: "cobranca_pagamento", rotulo: "Como pagar (vai na mensagem)", tipo: "textarea", valor: c.cobranca_pagamento, largo: true })}
      ${campo({ nome: "cobranca_assinatura", rotulo: "Assinatura", valor: c.cobranca_assinatura })}
      ${campo({ nome: "relatorio_ativo", rotulo: "Relatório mensal de tráfego (dia 1)", tipo: "checkbox", valor: c.relatorio_ativo })}
      ${campo({ nome: "vigia_whatsapp", rotulo: "Avisar no meu WhatsApp se algo cair", tipo: "checkbox", valor: c.vigia_whatsapp })}
      ${campo({ nome: "aprovacao_whatsapp", rotulo: "Mandar entregas prontas no meu WhatsApp (responder \"aprovar 12\" ou \"ajustar 12: …\")", tipo: "checkbox", valor: c.aprovacao_whatsapp, largo: true })}
      ${campo({ nome: "ntfy_topico", rotulo: "Aviso no celular (tópico do app ntfy)", valor: c.ntfy_topico, ajuda: "Instale o app ntfy, assine um nome difícil de adivinhar (ex.: haizen-atlas-7k2q) e coloque o mesmo aqui." })}
    </div>
    ${r.saude?.itens ? `<div class="saude"><strong>Saúde do sistema</strong>${r.saude.itens.map((i) => `<span class="saude-item ${i.ok ? "ok" : "erro"}" title="${esc(i.texto)}">${i.ok ? "●" : "▲"} ${esc(i.nome)}</span>`).join("")}
      ${Object.values(r.saude.problemas || {}).map((t) => `<p class="sub" style="margin:4px 0 0">${esc(t)}</p>`).join("")}</div>` : ""}`,
    acoes: [
      { texto: "Fazer backup agora", classe: "esquerda", acao: async () => { const x = await api("POST", "rotina/backup"); avisar(`Backup feito: ${x.arquivo}`); return false; } },
      { texto: "Gerar relatórios do mês passado", classe: "esquerda", acao: async () => { await api("POST", "rotina/relatorios", {}); avisar("Gerando os relatórios: aparecem no painel quando ficarem prontos"); } },
      { texto: "Cancelar", acao: () => {} },
      { texto: "Salvar", classe: "primario", enviar: true, acao: async (v) => { await api("POST", "rotina/config", v); avisar("Rotina salva"); ROTAS.painel(); } },
    ],
  });
}

// ── financeiro ────────────────────────────────────────────────────────────
function formReceita(r = {}) {
  const clientes = [["", "Sem cliente"], ...OPCOES.clientes.map((c) => [c.id, c.nome])];
  return `<div class="campos">
    ${campo({ nome: "cliente_id", rotulo: "Cliente", tipo: "select", opcoes: clientes, valor: r.cliente_id ?? "", largo: true })}
    ${campo({ nome: "descricao", rotulo: "Serviço", valor: r.descricao, largo: true })}
    ${campo({ nome: "valor", rotulo: "Valor (R$)", tipo: "dinheiro", valor: valorCampo(r.valor), obrig: true })}
    ${campo({ nome: "vencimento", rotulo: "Vencimento", tipo: "date", valor: r.vencimento || hojeIso() })}
    ${campo({ nome: "recebido", rotulo: "Já recebi", tipo: "checkbox", valor: r.recebido })}
    ${campo({ nome: "data_recebimento", rotulo: "Recebido em", tipo: "date", valor: r.data_recebimento })}
  </div>`;
}

function formDespesa(r = {}) {
  return `<div class="campos">
    ${campo({ nome: "descricao", rotulo: "Despesa", valor: r.descricao, largo: true, obrig: true })}
    ${campo({ nome: "categoria", rotulo: "Categoria", tipo: "select", opcoes: OPCOES.categorias, valor: r.categoria || "Assinaturas" })}
    ${campo({ nome: "valor", rotulo: "Valor (R$)", tipo: "dinheiro", valor: valorCampo(r.valor), obrig: true })}
    ${campo({ nome: "vencimento", rotulo: "Vencimento", tipo: "date", valor: r.vencimento || hojeIso() })}
    ${campo({ nome: "pago", rotulo: "Já paguei", tipo: "checkbox", valor: r.pago })}
    ${campo({ nome: "data_pagamento", rotulo: "Pago em", tipo: "date", valor: r.data_pagamento })}
  </div>`;
}

function editarLancamento(tipo, item, depois, extra = {}) {
  const ent = tipo === "receitas" ? "receitas" : "despesas";
  const novo = !item.id;
  const acoes = [];
  if (!novo) acoes.push({ texto: "Apagar", classe: "perigo esquerda", acao: async () => {
    if (!(await confirmar("Apagar este lançamento? Não dá para desfazer."))) return;
    await api("DELETE", `${ent}/${item.id}`); avisar("Lançamento apagado"); depois();
  } });
  acoes.push({ texto: "Cancelar", acao: () => {} });
  acoes.push({ texto: novo ? "Adicionar" : "Salvar", classe: "primario", enviar: true, acao: async (v) => {
    if (novo) await api("POST", ent, { ...extra, ...v }); else await api("PATCH", `${ent}/${item.id}`, v);
    avisar(novo ? "Lançamento adicionado" : "Alterações salvas"); depois();
  } });
  dialogo({
    titulo: `${novo ? "Nova" : "Editar"} ${tipo === "receitas" ? "receita" : "despesa"}`,
    corpo: tipo === "receitas" ? formReceita({ ...extra, ...item }) : formDespesa(item),
    acoes,
  });
}

ROTAS.financeiro = async (aba) => {
  aba = aba === "despesas" ? "despesas" : "receitas";
  const f = lembrar("central.fin", { de: `${new Date().getFullYear()}-01-01`, ate: `${new Date().getFullYear()}-12-31`, situacao: "", cliente: "", busca: "" });
  const q = new URLSearchParams({ de: f.de, ate: f.ate });
  if (aba === "receitas" && f.cliente) q.set("cliente_id", f.cliente);
  let itens = await api("GET", `${aba}?${q}`);
  const ok = aba === "receitas" ? "recebido" : "pago";
  const hoje = hojeIso();
  if (f.situacao === "abertas") itens = itens.filter((i) => !i[ok]);
  if (f.situacao === "quitadas") itens = itens.filter((i) => i[ok]);
  if (f.busca) { const b = f.busca.toLowerCase(); itens = itens.filter((i) => `${i.descricao} ${i.cliente_nome || ""} ${i.categoria || ""}`.toLowerCase().includes(b)); }
  const total = itens.reduce((s, i) => s + i.valor, 0);
  const quitado = itens.filter((i) => i[ok]).reduce((s, i) => s + i.valor, 0);
  const linhas = itens.map((i) => {
    const vencida = !i[ok] && i.vencimento && i.vencimento < hoje;
    const rotulo = i[ok] ? (aba === "receitas" ? "Recebido" : "Pago") : vencida ? "Vencido" : "Em aberto";
    return `<tr>
      <td><button class="situacao ${i[ok] ? "ok" : vencida ? "vencida" : ""}" data-alternar="${i.id}" title="Clique para marcar como ${i[ok] ? "em aberto" : aba === "receitas" ? "recebido" : "pago"}">${rotulo}</button></td>
      ${aba === "receitas" ? `<td>${esc(i.cliente_nome || "—")}</td>` : `<td>${esc(i.categoria)}</td>`}
      <td>${esc(i.descricao)}</td>
      <td>${dataBr(i.vencimento)}</td>
      <td>${dataBr(aba === "receitas" ? i.data_recebimento : i.data_pagamento)}</td>
      <td class="num">${moeda(i.valor)}</td>
      <td><button class="botao-icone" data-editar="${i.id}" aria-label="Editar">Editar</button></td></tr>`;
  }).join("");
  const clientes = [["", "Todos os clientes"], ...OPCOES.clientes.map((c) => [c.id, c.nome])];
  main.innerHTML = `
    <div class="topo"><div><h1>Financeiro</h1><p class="sub">${aba === "receitas" ? "O que entra" : "O que sai"} de ${dataBr(f.de)} a ${dataBr(f.ate)}</p></div>
      <button class="botao primario" id="novo">${aba === "receitas" ? "Nova receita" : "Nova despesa"}</button></div>
    <div class="filtros">
      <div class="grupo" role="tablist">
        <button type="button" role="tab" aria-pressed="${aba === "receitas"}" data-aba="receitas">Receitas</button>
        <button type="button" role="tab" aria-pressed="${aba === "despesas"}" data-aba="despesas">Despesas</button>
      </div>
      <label class="campo-data">De <input type="date" id="f-de" value="${f.de}"></label>
      <label class="campo-data">até <input type="date" id="f-ate" value="${f.ate}"></label>
      ${aba === "receitas" ? `<select id="f-cliente" aria-label="Cliente">${clientes.map(([v, t]) => `<option value="${v}"${String(v) === String(f.cliente) ? " selected" : ""}>${esc(t)}</option>`).join("")}</select>` : ""}
      <select id="f-situacao" aria-label="Situação">
        <option value="">Todas</option><option value="abertas"${f.situacao === "abertas" ? " selected" : ""}>Em aberto</option>
        <option value="quitadas"${f.situacao === "quitadas" ? " selected" : ""}>${aba === "receitas" ? "Recebidas" : "Pagas"}</option></select>
      <input type="search" id="f-busca" placeholder="Buscar" value="${esc(f.busca)}" aria-label="Buscar">
    </div>
    <p class="totais"><span>Total <strong>${moeda(total)}</strong></span><span>${aba === "receitas" ? "Recebido" : "Pago"} <strong>${moeda(quitado)}</strong></span><span>Em aberto <strong>${moeda(total - quitado)}</strong></span><span>${itens.length} lançamentos</span></p>
    <div class="tabela-caixa">${itens.length ? `<table>
      <thead><tr><th>Situação</th><th>${aba === "receitas" ? "Cliente" : "Categoria"}</th><th>Descrição</th><th>Vencimento</th><th>${aba === "receitas" ? "Recebido em" : "Pago em"}</th><th class="num">Valor</th><th></th></tr></thead>
      <tbody>${linhas}</tbody></table>` : `<p class="vazio">Nenhum lançamento nesse filtro. Use "${aba === "receitas" ? "Nova receita" : "Nova despesa"}" para adicionar.</p>`}</div>`;
  const recarregar = () => ROTAS.financeiro(aba);
  const salvarFiltro = (k, v) => { f[k] = v; guardar("central.fin", f); recarregar(); };
  $$("[data-aba]").forEach((b) => b.addEventListener("click", () => { location.hash = `#/financeiro/${b.dataset.aba}`; }));
  $("#f-de").addEventListener("change", (e) => salvarFiltro("de", e.target.value));
  $("#f-ate").addEventListener("change", (e) => salvarFiltro("ate", e.target.value));
  $("#f-situacao").addEventListener("change", (e) => salvarFiltro("situacao", e.target.value));
  $("#f-cliente")?.addEventListener("change", (e) => salvarFiltro("cliente", e.target.value));
  let t; $("#f-busca").addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => salvarFiltro("busca", e.target.value), 350); });
  $("#novo").addEventListener("click", () => editarLancamento(aba, {}, recarregar));
  $$("[data-editar]").forEach((b) => b.addEventListener("click", () => editarLancamento(aba, itens.find((i) => i.id === +b.dataset.editar), recarregar)));
  $$("[data-alternar]").forEach((b) => b.addEventListener("click", async () => {
    const i = itens.find((x) => x.id === +b.dataset.alternar);
    await api("PATCH", `${aba}/${i.id}`, { [ok]: !i[ok] });
    avisar(!i[ok] ? (aba === "receitas" ? "Marcado como recebido" : "Marcado como pago") : "Marcado como em aberto");
    recarregar();
  }));
};

// No servidor, "abrir pasta/arquivo" volta com o link do Google Drive: abre numa aba nova. A aba é
// aberta já no clique (senão o navegador bloqueia como pop-up) e fecha se for o PC abrindo direto.
async function abrirNoDrive(chamada) {
  const aba = window.open("", "_blank");
  const escrever = (html) => { try { aba.document.title = "Google Drive"; aba.document.body.innerHTML =
    `<div style="font:16px system-ui;padding:40px;color:#333">${html}</div>`; } catch (_) { /* outra origem */ } };
  if (aba) escrever("Procurando a pasta no Google Drive…");
  try {
    const r = await chamada();
    if (r && r.url) {
      if (aba) { escrever(`Abrindo… <a href="${esc(r.url)}">clique aqui se não abrir</a>`); aba.location.href = r.url; }
      else window.open(r.url, "_blank");
    } else if (aba) aba.close();
    return r;
  } catch (e) {
    if (aba) escrever(`Não consegui abrir no Google Drive.<br><br><b>${esc(e.message)}</b>`);
    throw e;
  }
}

function ligarPasta(cliente, depois) {
  api("GET", "marcas/pastas-novas").then((r) => {
    const ops = [["__nova__", `Criar pasta nova: "${cliente.nome}"`], ...r.pastas.map((p) => [p.pasta, p.nome])];
    dialogo({
      titulo: `Pasta no Drive de ${cliente.nome}`,
      corpo: `<p class="sub" style="margin-top:0">É onde os agentes leem o material do cliente e gravam os trabalhos${r.raiz ? ` (em ${esc(r.raiz)})` : ""}.</p>
        <div class="campos">${campo({ nome: "pasta", rotulo: "Pasta", tipo: "select", opcoes: ops, valor: r.pastas.find((p) => p.nome.toLowerCase().includes(cliente.nome.toLowerCase()))?.pasta || "__nova__", largo: true })}
        ${campo({ nome: "nome", rotulo: "Nome da pasta nova (o número vem sozinho)", valor: cliente.nome, largo: true })}</div>`,
      acoes: [
        { texto: "Agora não", acao: () => {} },
        { texto: "Ligar pasta", classe: "primario", enviar: true, acao: async (v) => {
          const corpo = { cliente_id: cliente.id, ...(v.pasta === "__nova__" ? { nome: v.nome } : { pasta: v.pasta }) };
          const m = await api("POST", "marcas/nova-pasta", corpo);
          avisar(`Pasta ligada: ${m.pasta.split(/[\\/]/).pop()}`); depois && depois();
        } },
      ],
    });
  }).catch((e) => avisar(e.message));
}

// ── clientes ──────────────────────────────────────────────────────────────
function editarCliente(c, depois) {
  const novo = !c.id;
  dialogo({
    titulo: novo ? "Novo cliente" : "Editar cliente",
    corpo: `<div class="campos">
      ${campo({ nome: "nome", rotulo: "Nome", valor: c.nome, largo: true, obrig: true })}
      ${campo({ nome: "status", rotulo: "Situação", tipo: "select", opcoes: OPCOES.status_cliente, valor: c.status || "Ativo" })}
      ${campo({ nome: "contato", rotulo: "Telefone / WhatsApp", valor: c.contato })}
      ${campo({ nome: "email", rotulo: "E-mail", tipo: "email", valor: c.email, largo: true })}
      ${campo({ nome: "endereco", rotulo: "Endereço", valor: c.endereco, largo: true })}
      ${campo({ nome: "site", rotulo: "Site ou loja virtual", valor: c.site || "", largo: true, ajuda: "Ex.: sualoja.com.br. O agente acha ali o produto certo, o preço e as fotos." })}
      ${campo({ nome: "notas", rotulo: "Notas (os agentes leem: tom de voz, cores, público)", tipo: "textarea", valor: c.notas, largo: true })}
    </div>`,
    acoes: [
      ...(novo ? [] : [{ texto: "Apagar", classe: "perigo esquerda", acao: async () => {
        if (!(await confirmar(`Apagar ${c.nome}? Receitas e tarefas dele ficam sem cliente.`))) return;
        await api("DELETE", `clientes/${c.id}`); await opcoes(true); location.hash = "#/clientes"; avisar("Cliente apagado");
      } }]),
      { texto: "Cancelar", acao: () => {} },
      { texto: novo ? "Adicionar" : "Salvar", classe: "primario", enviar: true, acao: async (v) => {
        const r = novo ? await api("POST", "clientes", v) : await api("PATCH", `clientes/${c.id}`, v);
        await opcoes(true); avisar(novo ? "Cliente adicionado" : "Alterações salvas"); depois(r);
        if (novo && r && r.id) setTimeout(() => ligarPasta(r, () => depois(r)), 300);   // já liga a pasta do Drive
      } },
    ],
  });
}

function editarMarca(m, depois) {
  const clientes = [["", "Sem cliente"], ...OPCOES.clientes.map((c) => [c.id, c.nome])];
  dialogo({
    titulo: m.nome,
    corpo: `<div class="campos">
      ${campo({ nome: "cliente_id", rotulo: "Quem paga por esta marca", tipo: "select", opcoes: clientes, valor: m.cliente_id ?? "", largo: true })}
      ${campo({ nome: "pasta", rotulo: "Pasta no Drive", valor: m.pasta, largo: true })}
      ${campo({ nome: "notas", rotulo: "Notas", tipo: "textarea", valor: m.notas, largo: true })}
    </div>`,
    acoes: [
      { texto: "Abrir pasta", classe: "esquerda", acao: async () => { await abrirNoDrive(() => api("POST", `marcas/${m.id}/abrir`)); return false; } },
      { texto: "Cancelar", acao: () => {} },
      { texto: "Salvar", classe: "primario", enviar: true, acao: async (v) => { await api("PATCH", `marcas/${m.id}`, v); avisar("Marca atualizada"); depois(); } },
    ],
  });
}

ROTAS.clientes = async (param) => {
  const todos = await api("GET", "clientes");
  const marcasSoltas = (await api("GET", "marcas")).filter((m) => !m.cliente_id);
  const filtro = lembrar("central.cli.busca", "");
  const selecionado = param ? +param : (todos[0] || {}).id;
  const listaHtml = () => {
    const b = filtro.toLowerCase();
    return todos.filter((c) => !b || c.nome.toLowerCase().includes(b)).map((c) => `
      <button data-cli="${c.id}" aria-current="${c.id === selecionado}">
        <span class="${c.status !== "Ativo" ? "inativo" : ""}">${esc(c.nome)}</span>
        <span class="meta" style="color:var(--cinza);font-size:13px">${c.status !== "Ativo" ? esc(c.status) : ""}</span></button>`).join("");
  };
  main.innerHTML = `
    <div class="topo"><div><h1>Clientes</h1><p class="sub">${todos.filter((c) => c.status === "Ativo").length} ativos de ${todos.length}</p></div>
      <button class="botao primario" id="novo-cli">Novo cliente</button></div>
    <div class="dividido">
      <div>
        <div class="filtros"><input type="search" id="busca-cli" placeholder="Buscar cliente" value="${esc(filtro)}" aria-label="Buscar cliente" style="width:100%"></div>
        <nav class="lista-clientes" id="lista-cli" aria-label="Clientes">${listaHtml()}</nav>
        ${marcasSoltas.length ? `<section class="bloco" style="margin-top:16px"><h2>Pastas sem cliente</h2><div class="pastas">${marcasSoltas.map((m) => `<button class="pasta" data-marca="${m.id}">${esc(m.nome)}</button>`).join("")}</div></section>` : ""}
      </div>
      <div class="ficha" id="ficha">${selecionado ? '<p class="carregando">Carregando ficha…</p>' : '<p class="vazio">Nenhum cliente ainda. Use "Novo cliente" ou importe do Base44.</p>'}</div>
    </div>`;
  const ir = (id) => { location.hash = `#/clientes/${id}`; };
  $("#lista-cli").addEventListener("click", (e) => { const b = e.target.closest("[data-cli]"); if (b) ir(b.dataset.cli); });
  $("#busca-cli").addEventListener("input", (e) => { guardar("central.cli.busca", e.target.value); const v = e.target.value.toLowerCase();
    $$("#lista-cli [data-cli]").forEach((b) => { b.hidden = !b.textContent.toLowerCase().includes(v); }); });
  $("#novo-cli").addEventListener("click", () => editarCliente({}, (r) => ir(r.id)));
  $$("[data-marca]").forEach((b) => b.addEventListener("click", () => editarMarca(marcasSoltas.find((m) => m.id === +b.dataset.marca), () => ROTAS.clientes(param))));
  if (selecionado) await fichaCliente(selecionado, () => ROTAS.clientes(selecionado));
};

const TIPO_MEMORIA = { regra: "Regra", estilo: "Estilo", nota: "Nota" };
function htmlMemoria(itens) {
  if (!itens.length) return '<p class="sub" style="margin:0">Nada ainda. Cada ajuste que você pedir nas entregas deste cliente vira uma regra aqui, e os agentes passam a seguir.</p>';
  return `<ul class="memoria">${itens.map((i) => `<li data-mem="${i.id}">
      <span class="mem-tipo ${esc(i.tipo)}">${esc(TIPO_MEMORIA[i.tipo] || i.tipo)}</span>
      <span class="mem-texto">${esc(i.texto)}${i.vezes >= 2 ? ` <b class="mem-vezes" title="Pedido ${i.vezes} vezes">${i.vezes}×</b>` : ""}
        ${i.origem ? `<small>${esc(i.origem)}</small>` : ""}</span>
      <span class="mem-acoes"><button type="button" class="botao-icone" data-mem-editar="${i.id}" aria-label="Editar">✎</button>
        <button type="button" class="botao-icone" data-mem-apagar="${i.id}" aria-label="Apagar">✕</button></span></li>`).join("")}</ul>`;
}
function editarMemoria(cid, item, depois) {
  dialogo({
    titulo: item ? "Editar regra" : "Nova regra para este cliente",
    corpo: `<div class="campos">
      ${campo({ nome: "texto", rotulo: "Regra", tipo: "textarea", valor: item?.texto || "", largo: true, obrig: true })}
      ${campo({ nome: "tipo", rotulo: "Tipo", tipo: "select", opcoes: [["regra", "Regra (sempre/nunca)"], ["estilo", "Estilo e preferência"], ["nota", "Nota"]], valor: item?.tipo || "regra" })}
    </div><p class="sub">Escreva como regra geral, curta: "Nunca cortar o produto no recorte." Os agentes leem antes de criar e o revisor confere.</p>`,
    acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Salvar", classe: "primario", acao: async (d) => {
      if (item) await api("POST", `memoria/${item.id}`, d);
      else await api("POST", `clientes/${cid}/memoria`, { ...d, origem: "escrito por você" });
      avisar("Memória salva"); depois();
    } }],
  });
}

async function fichaCliente(id, recarregar) {
  const f = await api("GET", `clientes/${id}/ficha`);
  const mem = await api("GET", `clientes/${id}/memoria`).catch(() => ({ itens: [] }));
  const c = f.cliente;
  const abertas = f.tarefas.filter((t) => t.status !== "Concluída");
  const recentes = f.receitas.slice(0, 8).map((r) => `<tr><td>${dataBr(r.data_recebimento || r.vencimento)}</td><td>${esc(r.descricao)}</td>
    <td>${r.recebido ? "Recebido" : "Em aberto"}</td><td class="num">${moeda(r.valor)}</td></tr>`).join("");
  const contato = [c.contato, c.email].filter(Boolean).map(esc).join(", ");
  $("#ficha").innerHTML = `
    <div class="ficha-cabeca"><div><h2 style="font-size:24px;margin:0">${esc(c.nome)}</h2>
      <p class="sub">${esc(c.status)}${contato ? `, ${contato}` : ""}</p></div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <button class="botao" id="cli-receita">Nova receita</button>
        <button class="botao" id="cli-tarefa">Nova tarefa</button>
        <button class="botao" id="cli-relatorio">Relatório do mês</button>
        <button class="botao" id="cli-editar">Editar</button></div></div>
    <div class="ficha-numeros">
      <div><strong>${moeda(f.total_recebido)}</strong><span>recebido no total</span></div>
      <div><strong>${moeda(f.em_aberto)}</strong><span>em aberto</span></div>
      <div><strong>${abertas.length}</strong><span>${abertas.length === 1 ? "tarefa aberta" : "tarefas abertas"}</span></div>
    </div>
    ${c.notas ? `<section class="bloco"><h2>Notas</h2><p style="white-space:pre-wrap;margin:0">${esc(c.notas)}</p></section>` : ""}
    ${f.marcas.length ? `<section class="bloco"><div class="bloco-topo"><h2>Kit da marca</h2><button class="botao" id="cli-kit">Atualizar kit</button></div>
      <p class="sub" style="margin-top:0">Logos, cores, fontes e peças aprovadas, lidos da pasta do cliente. Todos os agentes usam.</p>
      <a href="/api/clientes/${c.id}/kit.jpg?v=${Date.now() >> 16}" target="_blank" rel="noopener"><img class="kit-img" src="/api/clientes/${c.id}/kit.jpg?v=${Date.now() >> 16}" alt="Kit da marca de ${esc(c.nome)}" loading="lazy" onerror="this.closest('a').replaceWith(Object.assign(document.createElement('p'),{className:'sub',textContent:'Não consegui montar o kit (a pasta do cliente respondeu?).'}))"></a></section>` : ""}
    <section class="bloco"><div class="bloco-topo"><h2>Memória do cliente</h2><button class="botao" id="cli-mem-nova">Nova regra</button></div>
      <p class="sub" style="margin-top:0">O que os agentes aprenderam com as suas revisões. Eles seguem antes de criar e o revisor confere.</p>
      ${htmlMemoria(mem.itens)}</section>
    <section class="bloco"><div class="bloco-topo"><h2>Marcas e pastas no Drive</h2><button class="botao" id="cli-pasta">Ligar pasta</button></div>${f.marcas.length ? `<div class="pastas">${f.marcas.map((m) => `<button class="pasta" data-marca="${m.id}" title="${esc(m.pasta)}">${esc(m.nome)}</button>`).join("")}</div>` : '<p class="sub" style="margin:0">Nenhuma pasta ligada. As pastas sem cliente aparecem na coluna ao lado.</p>'}</section>
    <section class="bloco"><div class="bloco-topo"><h2>Tarefas abertas</h2><a href="#/tarefas">Ver todas</a></div>
      ${abertas.length ? `<ul class="lista">${abertas.map((t) => `<li><span>${esc(t.titulo)}</span><span class="meta">${esc(t.status)}${t.data_entrega ? `, ${dataBr(t.data_entrega)}` : ""}</span></li>`).join("")}</ul>` : '<p class="sub" style="margin:0">Nenhuma tarefa aberta.</p>'}</section>
    <section class="bloco"><div class="bloco-topo"><h2>Últimos lançamentos</h2><a href="#/financeiro/receitas">Financeiro</a></div>
      ${recentes ? `<div class="tabela-caixa" style="border:0"><table><tbody>${recentes}</tbody></table></div>` : '<p class="sub" style="margin:0">Nenhuma receita registrada.</p>'}</section>
    ${f.trabalhos.length ? `<section class="bloco"><h2>Entregas dos agentes</h2><ul class="lista">${f.trabalhos.map((t) => `<li><a href="#/agentes/${t.id}">Trabalho ${t.id}, ${esc(t.agente)}</a><span class="meta status-${t.status}">${esc(STATUS_TRAB[t.status] || t.status)}</span></li>`).join("")}</ul></section>` : ""}`;
  $("#cli-editar").addEventListener("click", () => editarCliente(c, recarregar));
  const deNovo = () => fichaCliente(id, recarregar);
  $("#cli-relatorio").addEventListener("click", () => {
    const hoje = new Date(), ant = new Date(hoje.getFullYear(), hoje.getMonth() - 1, 1);
    const mesAnt = `${ant.getFullYear()}-${String(ant.getMonth() + 1).padStart(2, "0")}`;
    dialogo({
      titulo: `Relatório do mês: ${c.nome}`,
      corpo: `<div class="campos">${campo({ nome: "mes", rotulo: "Mês", tipo: "month", valor: mesAnt })}</div>
        <p class="sub">Junta as entregas aprovadas no mês (com miniaturas), os projetos, o tráfego (se houver o relatório de tráfego do mês) e o próximo mês. Fica no Painel para você aprovar e enviar.</p>`,
      acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Gerar PDF", classe: "primario", acao: async (v) => {
        avisar("Gerando o relatório…");
        const r = await api("POST", `clientes/${c.id}/relatorio`, { mes: v.mes });
        if (r.status === "erro") throw new Error(r.erro || "não consegui gerar");
        avisar("Relatório pronto: abrindo o PDF"); window.open(`/api/rotina/relatorios/${r.id}/pdf`, "_blank", "noopener");
      } }],
    });
  });
  $("#cli-kit")?.addEventListener("click", async () => {
    avisar("Montando o kit…");
    try { await api("POST", `clientes/${c.id}/kit`); avisar("Kit atualizado"); deNovo(); } catch (e) { avisar(e.message); }
  });
  $("#cli-mem-nova").addEventListener("click", () => editarMemoria(c.id, null, deNovo));
  $$("#ficha [data-mem-editar]").forEach((b) => b.addEventListener("click", () =>
    editarMemoria(c.id, mem.itens.find((i) => i.id === +b.dataset.memEditar), deNovo)));
  $$("#ficha [data-mem-apagar]").forEach((b) => b.addEventListener("click", async () => {
    if (!(await confirmarExclusao("Apagar esta regra da memória do cliente?"))) return;
    try { await api("DELETE", `memoria/${b.dataset.memApagar}`); avisar("Regra apagada"); deNovo(); } catch (e) { avisar(e.message); }
  }));
  $("#cli-pasta").addEventListener("click", () => ligarPasta(c, recarregar));
  $("#cli-receita").addEventListener("click", () => editarLancamento("receitas", {}, recarregar, { cliente_id: c.id }));
  $("#cli-tarefa").addEventListener("click", () => editarTarefa({ cliente_id: c.id }, recarregar));
  $$("#ficha [data-marca]").forEach((b) => b.addEventListener("click", () => editarMarca(f.marcas.find((m) => m.id === +b.dataset.marca), recarregar)));
}

// ── quadro arrastável (tarefas e pipeline) ────────────────────────────────
function ligarQuadro(raiz, ent, campoColuna, recarregar) {
  let arrastando = null;
  $$(".cartao", raiz).forEach((c) => {
    c.draggable = true;
    c.addEventListener("dragstart", (e) => { arrastando = c.dataset.id; c.setAttribute("aria-grabbed", "true"); e.dataTransfer.effectAllowed = "move"; });
    c.addEventListener("dragend", () => c.removeAttribute("aria-grabbed"));
  });
  $$(".coluna", raiz).forEach((col) => {
    col.addEventListener("dragover", (e) => { e.preventDefault(); col.classList.add("alvo"); });
    col.addEventListener("dragleave", () => col.classList.remove("alvo"));
    col.addEventListener("drop", async (e) => {
      e.preventDefault(); col.classList.remove("alvo");
      if (!arrastando) return;
      try {
        await api("PATCH", `${ent}/${arrastando}`, { [campoColuna]: col.dataset.coluna });
        avisar(`Movido para ${col.dataset.coluna}`);
      } catch (err) { avisar(err.message); }
      arrastando = null; recarregar();
    });
  });
}

// ── tarefas ───────────────────────────────────────────────────────────────
async function editarTarefa(t, depois) {
  const novo = !t.id;
  const clientes = [["", "Sem cliente"], ...OPCOES.clientes.map((c) => [c.id, c.nome])];
  const subs = novo ? [] : await api("GET", `subtarefas?tarefa_id=${t.id}`);
  const comentarios = (t.comentarios || []).map((c) => `<li><span style="white-space:pre-wrap">${esc(c.texto)}</span><span class="meta">${esc((c.data || "").slice(0, 10).split("-").reverse().join("/"))}</span></li>`).join("");
  dialogo({
    titulo: novo ? "Nova tarefa" : "Tarefa",
    corpo: `<div class="campos">
      ${campo({ nome: "titulo", rotulo: "Título", valor: t.titulo, largo: true, obrig: true })}
      ${campo({ nome: "cliente_id", rotulo: "Cliente", tipo: "select", opcoes: clientes, valor: t.cliente_id ?? "" })}
      ${campo({ nome: "status", rotulo: "Situação", tipo: "select", opcoes: OPCOES.status_tarefa, valor: t.status || "A Fazer" })}
      ${campo({ nome: "prioridade", rotulo: "Prioridade", tipo: "select", opcoes: OPCOES.prioridades, valor: t.prioridade || "Média" })}
      ${campo({ nome: "data_entrega", rotulo: "Entrega", tipo: "date", valor: t.data_entrega })}
      ${campo({ nome: "descricao", rotulo: "Descrição", tipo: "textarea", valor: t.descricao, largo: true })}
      <div class="largo acessos" id="acessos">
        ${t.tem_acessos ? '<strong>Esta tarefa tem logins e senhas guardados.</strong> <button type="button" class="botao" id="ver-acessos" style="margin-left:8px">Mostrar acessos</button>'
          : '<strong>Acessos</strong> <span class="sub">(logins e senhas ficam aqui, fora da descrição e longe dos agentes)</span> <button type="button" class="botao" id="ver-acessos" style="margin-left:8px">Adicionar</button>'}
      </div>
      ${novo ? "" : `<div class="largo"><strong style="font-size:13px;color:var(--cinza)">Etapas</strong>
        <ul class="subtarefas" id="subs">${subs.map((s) => `<li><label><input type="checkbox" data-sub="${s.id}"${s.concluida ? " checked" : ""}> ${esc(s.titulo)}</label></li>`).join("")}</ul>
        <div style="display:flex;gap:8px;margin-top:6px"><input id="nova-sub" placeholder="Nova etapa" style="flex:1;border:1px solid var(--linha);border-radius:6px;padding:6px 8px"><button type="button" class="botao" id="add-sub">Adicionar</button></div></div>`}
      ${comentarios ? `<div class="largo"><strong style="font-size:13px;color:var(--cinza)">Comentários</strong><ul class="lista">${comentarios}</ul></div>` : ""}
    </div>`,
    acoes: [
      ...(novo ? [] : [{ texto: "Apagar", classe: "perigo esquerda", acao: async () => {
        if (!(await confirmar("Apagar esta tarefa?"))) return; await api("DELETE", `tarefas/${t.id}`); avisar("Tarefa apagada"); depois();
      } }]),
      { texto: "Cancelar", acao: () => {} },
      { texto: novo ? "Adicionar" : "Salvar", classe: "primario", enviar: true, acao: async (v) => {
        if (v.acessos === undefined) delete v.acessos;
        if (novo) await api("POST", "tarefas", v); else await api("PATCH", `tarefas/${t.id}`, v);
        avisar(novo ? "Tarefa adicionada" : "Alterações salvas"); depois();
      } },
    ],
    aoAbrir: (raiz) => {
      $("#ver-acessos", raiz).addEventListener("click", async () => {
        const texto = t.id && t.tem_acessos ? (await api("GET", `tarefas/${t.id}/acessos`)).acessos : "";
        $("#acessos", raiz).innerHTML = `<label style="display:flex;flex-direction:column;gap:4px;color:var(--cinza);font-size:13px">Acessos (só neste computador)
          <textarea name="acessos" style="min-height:110px;font:13px/1.5 var(--texto)">${esc(texto)}</textarea></label>`;
      });
      $$("[data-sub]", raiz).forEach((cx) => cx.addEventListener("change", () => api("PATCH", `subtarefas/${cx.dataset.sub}`, { concluida: cx.checked })));
      $("#add-sub", raiz)?.addEventListener("click", async () => {
        const i = $("#nova-sub", raiz); if (!i.value.trim()) return;
        const s = await api("POST", "subtarefas", { tarefa_id: t.id, titulo: i.value, ordem: subs.length });
        $("#subs", raiz).insertAdjacentHTML("beforeend", `<li><label><input type="checkbox" data-sub="${s.id}"> ${esc(s.titulo)}</label></li>`);
        $(`[data-sub="${s.id}"]`, raiz).addEventListener("change", (e) => api("PATCH", `subtarefas/${s.id}`, { concluida: e.target.checked }));
        i.value = "";
      });
    },
  });
}

ROTAS.tarefas = async () => {
  const f = lembrar("central.tar", { cliente: "", busca: "", todasConcluidas: false });
  let tarefas = await api("GET", `tarefas${f.cliente ? `?cliente_id=${f.cliente}` : ""}`);
  if (f.busca) { const b = f.busca.toLowerCase(); tarefas = tarefas.filter((t) => `${t.titulo} ${t.cliente_nome || ""}`.toLowerCase().includes(b)); }
  const hoje = hojeIso();
  const cartao = (t) => {
    const atrasada = t.status !== "Concluída" && t.data_entrega && t.data_entrega < hoje;
    return `<button class="cartao" data-id="${t.id}">
      <p class="cartao-titulo">${esc(t.titulo)}</p>
      <span class="cartao-meta">${t.cliente_nome ? `<span>${esc(t.cliente_nome)}</span>` : ""}
        ${t.data_entrega ? `<span class="${atrasada ? "atrasada" : ""}">${atrasada ? "Atrasada, " : ""}${dataBr(t.data_entrega)}</span>` : ""}
        ${t.prioridade !== "Média" ? `<span class="prioridade-${esc(t.prioridade)}">${esc(t.prioridade)}</span>` : ""}
        ${t.tem_acessos ? "<span>Tem acessos</span>" : ""}</span></button>`;
  };
  const colunas = OPCOES.status_tarefa.map((s) => {
    let lista = tarefas.filter((t) => t.status === s);
    const total = lista.length;
    if (s === "Concluída") {
      lista.sort((a, b) => (b.concluida_em || "").localeCompare(a.concluida_em || ""));
      if (!f.todasConcluidas) lista = lista.slice(0, 12);
    }
    return `<section class="coluna" data-coluna="${esc(s)}"><h2>${esc(s)} <span>${total}</span></h2>
      ${lista.map(cartao).join("")}
      ${s === "Concluída" && total > 12 ? `<button class="mais" id="ver-concluidas">${f.todasConcluidas ? "Mostrar só as recentes" : `Mostrar todas (${total})`}</button>` : ""}
      ${s === "A Fazer" ? '<button class="mais" id="nova-tarefa-col">Nova tarefa</button>' : ""}</section>`;
  }).join("");
  const clientes = [["", "Todos os clientes"], ...OPCOES.clientes.map((c) => [c.id, c.nome])];
  main.innerHTML = `
    <div class="topo"><div><h1>Tarefas</h1><p class="sub">Arraste um cartão para mudar a situação. Clique para abrir.</p></div>
      <button class="botao primario" id="nova-tarefa">Nova tarefa</button></div>
    <div class="filtros">
      <select id="f-cli" aria-label="Cliente">${clientes.map(([v, t]) => `<option value="${v}"${String(v) === String(f.cliente) ? " selected" : ""}>${esc(t)}</option>`).join("")}</select>
      <input type="search" id="f-busca" placeholder="Buscar tarefa" value="${esc(f.busca)}" aria-label="Buscar tarefa">
    </div>
    <div class="quadro" id="quadro">${colunas}</div>`;
  const recarregar = () => ROTAS.tarefas();
  const salvar = (k, v) => { f[k] = v; guardar("central.tar", f); recarregar(); };
  $("#f-cli").addEventListener("change", (e) => salvar("cliente", e.target.value));
  let tm; $("#f-busca").addEventListener("input", (e) => { clearTimeout(tm); tm = setTimeout(() => salvar("busca", e.target.value), 350); });
  $("#ver-concluidas")?.addEventListener("click", () => salvar("todasConcluidas", !f.todasConcluidas));
  $("#nova-tarefa").addEventListener("click", () => editarTarefa({}, recarregar));
  $("#nova-tarefa-col").addEventListener("click", () => editarTarefa({}, recarregar));
  $$(".cartao").forEach((c) => c.addEventListener("click", () => editarTarefa(tarefas.find((t) => t.id === +c.dataset.id), recarregar)));
  ligarQuadro($("#quadro"), "tarefas", "status", recarregar);
};

// ── pipeline ──────────────────────────────────────────────────────────────
function editarOportunidade(o, depois) {
  const novo = !o.id;
  const clientes = [["", "Ainda não é cliente"], ...OPCOES.clientes.map((c) => [c.id, c.nome])];
  dialogo({
    titulo: novo ? "Nova oportunidade" : "Oportunidade",
    corpo: `<div class="campos">
      ${campo({ nome: "titulo", rotulo: "O que é", valor: o.titulo, largo: true, obrig: true })}
      ${campo({ nome: "cliente_id", rotulo: "Cliente", tipo: "select", opcoes: clientes, valor: o.cliente_id ?? "" })}
      ${campo({ nome: "contato", rotulo: "Contato", valor: o.contato })}
      ${campo({ nome: "servico", rotulo: "Serviço", valor: o.servico })}
      ${campo({ nome: "valor", rotulo: "Valor estimado (R$)", tipo: "dinheiro", valor: valorCampo(o.valor) })}
      ${campo({ nome: "etapa", rotulo: "Etapa", tipo: "select", opcoes: OPCOES.etapas, valor: o.etapa || "Lead" })}
      ${campo({ nome: "previsao", rotulo: "Previsão de fechar", tipo: "date", valor: o.previsao })}
      ${campo({ nome: "notas", rotulo: "Notas", tipo: "textarea", valor: o.notas, largo: true })}
    </div>`,
    acoes: [
      ...(novo ? [] : [{ texto: "Apagar", classe: "perigo esquerda", acao: async () => {
        if (!(await confirmar("Apagar esta oportunidade?"))) return; await api("DELETE", `oportunidades/${o.id}`); avisar("Oportunidade apagada"); depois();
      } }]),
      { texto: "Cancelar", acao: () => {} },
      { texto: novo ? "Adicionar" : "Salvar", classe: "primario", enviar: true, acao: async (v) => {
        if (novo) await api("POST", "oportunidades", v); else await api("PATCH", `oportunidades/${o.id}`, v);
        avisar(novo ? "Oportunidade adicionada" : "Alterações salvas"); depois();
      } },
    ],
  });
}

ROTAS.pipeline = async () => {
  const ops = await api("GET", "oportunidades");
  const abertas = ops.filter((o) => !["Ganho", "Perdido"].includes(o.etapa));
  const colunas = OPCOES.etapas.map((e) => {
    const lista = ops.filter((o) => o.etapa === e);
    const soma = lista.reduce((s, o) => s + o.valor, 0);
    return `<section class="coluna" data-coluna="${esc(e)}"><h2>${esc(e)} <span>${lista.length ? moedaCurta(soma) : ""}</span></h2>
      ${lista.map((o) => `<button class="cartao" data-id="${o.id}"><p class="cartao-titulo">${esc(o.titulo)}</p>
        <span class="cartao-meta">${o.cliente_nome || o.contato ? `<span>${esc(o.cliente_nome || o.contato)}</span>` : ""}${o.valor ? `<span>${moeda(o.valor)}</span>` : ""}${o.previsao ? `<span>${dataBr(o.previsao)}</span>` : ""}</span></button>`).join("")}
      ${e === "Lead" ? '<button class="mais" id="nova-op-col">Nova oportunidade</button>' : ""}</section>`;
  }).join("");
  main.innerHTML = `
    <div class="topo"><div><h1>Pipeline</h1><p class="sub">${abertas.length ? `${abertas.length} em aberto, ${moeda(abertas.reduce((s, o) => s + o.valor, 0))} em negociação` : "Comece registrando quem pediu orçamento."}</p></div>
      <button class="botao primario" id="nova-op">Nova oportunidade</button></div>
    <div class="quadro" id="quadro">${colunas}</div>`;
  const recarregar = () => ROTAS.pipeline();
  $("#nova-op").addEventListener("click", () => editarOportunidade({}, recarregar));
  $("#nova-op-col").addEventListener("click", () => editarOportunidade({}, recarregar));
  $$(".cartao").forEach((c) => c.addEventListener("click", () => editarOportunidade(ops.find((o) => o.id === +c.dataset.id), recarregar)));
  ligarQuadro($("#quadro"), "oportunidades", "etapa", recarregar);
};

// ── agentes ───────────────────────────────────────────────────────────────
const STATUS_TRAB = { na_fila: "Na fila", executando: "Em execução", aguardando_aprovacao: "Aguardando aprovação", aprovado: "Aprovado", rejeitado: "Refeito", erro: "Com erro", esperando: "Esperando etapas anteriores", aguardando_resposta: "Pergunta para você" };

// Os arquivos que o agente produziu: miniaturas das imagens, vídeos e PDFs
// (buscados com o cabeçalho da central e mostrados como blob).
// ── anexos: fotos, vídeos, PDFs que você envia ao Atlas e aos projetos ─────
// Envio com XMLHttpRequest: mostra o progresso byte a byte (o fetch não mostra) e desiste de uma
// conexão travada depois de `limite` ms para tentar de novo.
function anexoApi(url, corpo, aoProgresso = () => {}, limite = 0) {
  return new Promise((ok, falha) => {
    const x = new XMLHttpRequest();
    x.open("POST", url);
    x.setRequestHeader("X-Central", "1");
    x.setRequestHeader("Content-Type", "application/octet-stream");
    if (limite) x.timeout = limite;
    x.upload.onprogress = (e) => { if (e.lengthComputable) aoProgresso(e.loaded); };
    const erroRede = (msg) => { const e = new Error(msg); e.rede = true; falha(e); };
    x.onerror = () => erroRede("a conexão caiu");
    x.ontimeout = () => erroRede("a conexão travou");
    x.onload = () => {
      let d = {};
      try { d = JSON.parse(x.responseText || "{}"); } catch (_) {}
      if (x.status >= 200 && x.status < 300) return ok(d);
      const e = new Error(d.erro || (x.status === 413 ? "arquivo grande demais para o servidor" : `erro ${x.status}`));
      e.rede = x.status >= 500 || x.status === 0;
      falha(e);
    };
    x.send(corpo);
  });
}

// Arquivo pequeno vai de uma vez; vídeo vai em pedaços de 4 MB, cada um com novas tentativas
// (rede de celular oscila). `progresso({pct, mbps, falta})` atualiza a tela.
async function enviarAnexo(arquivo, progresso = () => {}) {
  const nome = encodeURIComponent(arquivo.name || "arquivo");
  const total = arquivo.size || 1, inicio = Date.now();
  const contar = (feitos) => {
    const seg = Math.max(0.5, (Date.now() - inicio) / 1000), vel = feitos / seg;
    progresso({ pct: Math.min(99, Math.floor(feitos / total * 100)), mbps: vel / 1e6, falta: vel > 0 ? (total - feitos) / vel : null });
  };
  if (arquivo.size <= 2 * 1024 * 1024) return anexoApi(`/api/anexos?nome=${nome}`, arquivo, contar, 120000);
  const ini = await anexoApi(`/api/anexos/inicio?nome=${nome}&tamanho=${arquivo.size}`, new Blob([]), () => {}, 30000);
  const passo = 4 * 1024 * 1024;
  for (let pos = 0; pos < arquivo.size; pos += passo) {
    const parte = arquivo.slice(pos, Math.min(arquivo.size, pos + passo));
    for (let tentativa = 1; ; tentativa++) {
      try {
        // até 3 min por pedaço de 4 MB (mesmo numa rede bem lenta); travou, tenta de novo
        await anexoApi(`/api/anexos/parte?upload=${ini.upload}&inicio=${pos}`, parte, (n) => contar(pos + n), 180000);
        break;
      } catch (e) {
        if (!e.rede || tentativa >= 6) throw new Error(`${e.message} (parte ${Math.floor(pos / passo) + 1} de ${Math.ceil(arquivo.size / passo)})`);
        contar(pos);
        await new Promise((ok) => setTimeout(ok, 1500 * tentativa));
      }
    }
  }
  return anexoApi(`/api/anexos/fim?upload=${ini.upload}`, new Blob([]), () => {}, 60000);
}

const tamanhoLegivel = (n) => (n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`);

// Um seletor de anexos dentro de `caixa`; `alvo` também aceita arrastar e colar.
function seletorAnexos(caixa, alvo = caixa, { compacto = false } = {}) {
  const itens = [];               // {id, nome, tamanho, imagem, url, enviando, erro}
  let pendentes = 0;
  caixa.innerHTML = `<div class="anexos-lista"></div>${compacto ? "" : '<button type="button" class="botao anexar-botao">Anexar arquivos</button>'}
    <input type="file" multiple hidden>`;
  const lista = $(".anexos-lista", caixa);
  const input = $("input[type=file]", caixa);
  const desenhar = () => {
    lista.innerHTML = itens.map((a, i) => `<span class="anexo-chip${a.erro ? " erro" : ""}" title="${esc(a.erro || a.nome)}">
      ${a.url ? `<img src="${a.url}" alt="">` : '<span class="anexo-icone" aria-hidden="true">📎</span>'}
      <span class="anexo-nome">${esc(a.nome)}</span><span class="meta">${a.enviando ? (a.pct != null ? `${a.pct}% de ${tamanhoLegivel(a.tamanho)}${a.falta != null && a.pct > 0 ? ` · ${a.mbps >= 1 ? a.mbps.toFixed(1) + " MB/s" : Math.round(a.mbps * 1000) + " KB/s"} · faltam ${a.falta > 90 ? Math.ceil(a.falta / 60) + " min" : Math.ceil(a.falta) + " s"}` : ""}` : `na fila · ${tamanhoLegivel(a.tamanho)}`) : a.erro ? "falhou" : tamanhoLegivel(a.tamanho)}</span>
      ${a.erro ? `<button type="button" class="anexo-repetir" data-repetir="${i}">Tentar de novo</button><span class="anexo-erro">${esc(a.erro)}</span>` : ""}
      <button type="button" class="anexo-tirar" data-tirar="${i}" aria-label="Tirar ${esc(a.nome)}">×</button></span>`).join("");
    $$("[data-tirar]", lista).forEach((b) => b.addEventListener("click", () => {
      const [a] = itens.splice(+b.dataset.tirar, 1);
      if (a?.url) URL.revokeObjectURL(a.url);
      desenhar();
    }));
    $$("[data-repetir]", lista).forEach((b) => b.addEventListener("click", () => {
      const a = itens[+b.dataset.repetir];
      if (a?.arquivo) { Object.assign(a, { erro: "", enviando: true, pct: null }); fila.push(a); pendentes++; desenhar(); andar(); }
    }));
  };
  // um arquivo por vez: no celular, vários vídeos juntos disputam a mesma conexão e caem
  const fila = [];
  let andando = false;
  const andar = async () => {
    if (andando) return;
    andando = true;
    while (fila.length) {
      const a = fila.shift();
      a.pct = 0; desenhar();
      try {
        let ultimo = 0;
        const d = await enviarAnexo(a.arquivo, (p) => {
          Object.assign(a, p);
          if (Date.now() - ultimo > 400) { ultimo = Date.now(); desenhar(); }   // não redesenhar a cada byte
        });
        Object.assign(a, { id: d.id, enviando: false });
      } catch (e) {
        Object.assign(a, { enviando: false, erro: e.message });
      }
      pendentes--; desenhar();
    }
    andando = false;
  };
  const adicionar = async (arquivos) => {
    for (const f of arquivos) {
      const a = { nome: f.name || "arquivo", tamanho: f.size, enviando: true, pct: null, arquivo: f,
        url: f.type?.startsWith("image/") ? URL.createObjectURL(f) : "" };
      itens.push(a);
      fila.push(a);
      pendentes++;
    }
    desenhar();
    andar();
  };
  $(".anexar-botao", caixa)?.addEventListener("click", () => input.click());
  input.addEventListener("change", () => { adicionar([...input.files]); input.value = ""; });
  alvo.addEventListener("dragover", (e) => { if (e.dataTransfer?.types?.includes("Files")) { e.preventDefault(); alvo.classList.add("arrastando"); } });
  alvo.addEventListener("dragleave", () => alvo.classList.remove("arrastando"));
  alvo.addEventListener("drop", (e) => {
    if (!e.dataTransfer?.files?.length) return;
    e.preventDefault(); alvo.classList.remove("arrastando"); adicionar([...e.dataTransfer.files]);
  });
  alvo.addEventListener("paste", (e) => {
    const fs = [...(e.clipboardData?.files || [])];
    if (fs.length) { e.preventDefault(); adicionar(fs); }
  });
  return {
    abrir: () => input.click(),
    ids: () => itens.filter((a) => a.id).map((a) => a.id),
    nomes: () => itens.filter((a) => a.id).map((a) => a.nome),
    enviando: () => pendentes > 0,
    limpar: () => { itens.forEach((a) => a.url && URL.revokeObjectURL(a.url)); itens.length = 0; desenhar(); },
  };
}

function exigirAnexosProntos(sel) {
  if (sel?.enviando()) throw new Error("Espere os arquivos terminarem de enviar.");
  return sel ? sel.ids() : [];
}

// Miniaturas dos anexos no histórico ([anexo:id] no texto).
const ANEXO_RE = /\n?\[anexo:([^\]\n]+)\]/g;
const URLS_ANEXOS = new Map();
function separarAnexos(texto) {
  const ids = [...String(texto || "").matchAll(ANEXO_RE)].map((m) => m[1]);
  return { texto: String(texto || "").replace(ANEXO_RE, "").trim(), ids };
}
function htmlAnexos(ids) {
  if (!ids.length) return "";
  return `<div class="msg-anexos">${ids.map((id) => {
    const nome = id.replace(/^\d{8}-\d{6}-\d{3}-/, "");
    const img = /\.(png|jpe?g|gif|webp)$/i.test(id);
    return `<a class="msg-anexo" data-anexo="${esc(id)}" href="#" title="${esc(nome)}">${img ? '<span class="msg-anexo-img"></span>' : `📎 ${esc(nome)}`}</a>`;
  }).join("")}</div>`;
}
async function urlAnexo(id) {
  if (URLS_ANEXOS.has(id)) return URLS_ANEXOS.get(id);
  const r = await fetch(`/api/anexos/${encodeURIComponent(id)}`, { headers: { "X-Central": "1" } });
  if (!r.ok) throw new Error("arquivo não encontrado");
  const url = URL.createObjectURL(await r.blob());
  URLS_ANEXOS.set(id, url);
  return url;
}
function hidratarAnexos(caixa) {
  $$("[data-anexo]:not([data-pronto])", caixa).forEach(async (a) => {
    a.dataset.pronto = "1";
    a.addEventListener("click", async (e) => {
      e.preventDefault();
      try { window.open(await urlAnexo(a.dataset.anexo), "_blank", "noopener"); } catch (err) { avisar(err.message); }
    });
    const ph = $(".msg-anexo-img", a);
    if (ph) {
      try { ph.outerHTML = `<img src="${await urlAnexo(a.dataset.anexo)}" alt="">`; } catch (_) { ph.textContent = "📎"; }
    }
  });
}

async function arquivoBlob(id, nome) {
  const r = await fetch(`/api/trabalhos/${id}/arquivo?nome=${encodeURIComponent(nome)}`, { headers: { "X-Central": "1" } });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).erro || `Erro ${r.status}`);
  return URL.createObjectURL(await r.blob());
}

async function galeriaTrabalho(t, caixa) {
  let r;
  try { r = await api("GET", `trabalhos/${t.id}/arquivos`); } catch (_) { return; }
  if (!r.arquivos.length) { if (r.pasta) caixa.innerHTML = `<p class="sub">Pasta do trabalho: ${esc(r.pasta)} (ainda sem arquivos)</p>`; return; }
  const finais = r.arquivos.filter((a) => !a.fonte && !["md", "html", "css", "js", "json"].includes(a.tipo));
  const outros = r.arquivos.filter((a) => !finais.includes(a));
  const img = ["png", "jpg", "jpeg", "webp", "gif", "svg"];
  caixa.innerHTML = `<h3 class="galeria-titulo">Arquivos produzidos <span class="sub">(${finais.length})</span></h3>
    <div class="galeria">${finais.map((a, i) => `<figure class="peca" data-i="${i}">
      ${img.includes(a.tipo) ? '<div class="peca-img carregando-img"></div>' : `<button type="button" class="peca-tipo" data-abrir-arq="${i}">${a.tipo === "mp4" || a.tipo === "mov" || a.tipo === "webm" ? "▶ Vídeo" : a.tipo.toUpperCase()}</button>`}
      <figcaption title="${esc(a.nome)}">${esc(a.nome)}</figcaption></figure>`).join("")}</div>
    ${outros.length ? `<details class="fontes"><summary>Arquivos-fonte e relatório (${outros.length})</summary><ul>${outros.map((a) => `<li>${esc(a.nome)}</li>`).join("")}</ul></details>` : ""}
    <p class="sub galeria-pasta">${esc(r.pasta)}</p>`;
  finais.forEach(async (a, i) => {
    const fig = $(`.peca[data-i="${i}"]`, caixa);
    if (img.includes(a.tipo)) {
      try {
        const url = await arquivoBlob(t.id, a.nome);
        fig.querySelector(".peca-img").outerHTML = `<a href="${url}" target="_blank" rel="noopener"><img src="${url}" alt="${esc(a.nome)}"></a>`;
      } catch (_) { fig.querySelector(".peca-img").textContent = "não abriu"; }
    }
  });
  $$("[data-abrir-arq]", caixa).forEach((b) => b.addEventListener("click", async () => {
    const a = finais[+b.dataset.abrirArq];
    b.disabled = true; b.textContent = "Abrindo…";
    try {
      const url = await arquivoBlob(t.id, a.nome);
      if (["mp4", "webm", "mov"].includes(a.tipo)) b.outerHTML = `<video src="${url}" controls autoplay muted playsinline></video>`;
      else if (a.tipo === "pdf") { window.open(url, "_blank"); b.disabled = false; b.textContent = "PDF"; }   // o navegador mostra o PDF
      else { URL.revokeObjectURL(url); await abrirNoDrive(() => api("POST", `trabalhos/${t.id}/abrir`, { nome: a.nome })); b.disabled = false; b.textContent = a.tipo.toUpperCase(); }
    } catch (e) { avisar(e.message); b.disabled = false; b.textContent = "Tentar abrir"; }
  }));
}

async function abrirTrabalho(id, recarregar) {
  const t = await api("GET", `trabalhos/${id}`);
  let sel = null;
  const pode = t.status === "aguardando_aprovacao";
  const cancelavel = ["executando", "na_fila", "esperando", "aguardando_resposta"].includes(t.status);
  const cancelar = cancelavel ? [{ texto: t.status === "executando" ? "Cancelar (parar agora)" : "Cancelar", classe: "perigo esquerda", acao: async () => {
    if (!(await confirmarAcao(t.status === "executando"
      ? `Parar o trabalho ${t.id} agora? O agente é interrompido; o que já foi feito fica na pasta e "Tentar de novo" continua de onde parou.`
      : `Tirar o trabalho ${t.id} da fila? Dá para colocar de volta com "Tentar de novo".`,
      t.status === "executando" ? "Parar agora" : "Tirar da fila", "Voltar"))) return false;
    await api("POST", `trabalhos/${t.id}/cancelar`, {}); avisar(t.status === "executando" ? "Parando o agente…" : "Trabalho cancelado"); recarregar();
  } }] : [];
  if (t.status === "na_fila") cancelar.push({ texto: t.urgente ? "Tirar a urgência" : "Urgente (passar na frente)", acao: async () => {
    const r = await api("POST", `trabalhos/${t.id}/urgente`, { urgente: !t.urgente });
    avisar(r.aviso || (t.urgente ? "Voltou para a ordem normal" : "Marcado como urgente")); recarregar();
  } });
  if (t.executor === "claude" && t.pasta) cancelar.push({ texto: t.status === "executando" ? "Ver ao vivo" : "Ver como foi feito", acao: () => { location.hash = `#/aovivo/${t.id}`; } });
  const excluir = t.status === "executando" ? cancelar : [...cancelar, { texto: "Excluir", classe: "perigo esquerda", acao: async () => {
    if (!(await confirmarExclusao(`Excluir o trabalho ${t.id}${t.arquivo ? " e o arquivo da entrega" : ""}? Não dá para desfazer.`))) return false;
    await api("DELETE", `trabalhos/${t.id}`); avisar("Trabalho excluído"); recarregar();
  } }];
  dialogo({
    titulo: t.titulo ? `${t.titulo} (trabalho ${t.id}, ${t.agente})` : `Trabalho ${t.id}, ${t.agente}`,
    corpo: `<p class="sub" style="margin-top:0">${esc(t.cliente_nome || "Sem cliente")}, <span class="status-${t.status}">${esc(STATUS_TRAB[t.status] || t.status)}</span>, feito por ${t.executor === "claude" ? "Claude Code" : "modelo local"}</p>
      <p style="white-space:pre-wrap;margin:0 0 12px"><strong>Pedido:</strong> ${esc(t.pedido)}</p>
      ${t.erro ? `<p class="erro">${esc(t.erro)}</p>${/not logged in|\/login/i.test(t.erro) && !/sudo jarvis|conectar-claude/.test(t.erro) ? '<p class="sub">O Claude Code deste PC não está conectado à sua conta. Abra o Prompt de Comando, digite <code>claude</code>, Enter, depois <code>/login</code> e escolha a conta com assinatura. Depois clique em Tentar de novo (ou tente agora: sem a conexão, o agente usa o modelo local).</p>' : ""}` : ""}
      ${t.observacao ? `<p class="sub">${esc(t.observacao)}</p>` : ""}
      ${t.status === "aguardando_resposta" && t.opcoes ? `<div class="pergunta-agente opcoes-agente"><p><strong>${esc(t.agente)} preparou duas opções de conceito.</strong> Veja as duas abaixo (opcao-A e opcao-B) e escolha, ou peça para misturar.</p><div class="md">${mdSimples(t.pergunta)}</div>
        <div class="opcoes-botoes"><button type="button" class="botao primario" data-escolha="A">Seguir a opção A</button><button type="button" class="botao primario" data-escolha="B">Seguir a opção B</button></div></div>` : ""}
      ${t.status === "aguardando_resposta" ? `<div class="pergunta-agente">${t.opcoes ? "" : `<p><strong>${esc(t.agente)} pergunta:</strong></p><div class="md">${mdSimples(t.pergunta)}</div>`}
        <div class="campos">${campo({ nome: "resposta", rotulo: t.opcoes ? "Quer misturar ou mudar algo? Escreva aqui (opcional) e clique na opção, ou responda livre" : "Sua resposta", tipo: "textarea", largo: true })}</div></div>` : ""}
      <div id="galeria-trabalho"></div>
      ${t.entrega ? `<details class="relatorio"${t.pasta ? "" : " open"}><summary>Relatório do agente</summary><div class="entrega">${esc(t.entrega)}</div></details>` : t.status === "executando" || t.status === "na_fila" ? '<p class="sub">Ainda sem entrega. Esta tela atualiza sozinha.</p>' : ""}
      ${pode ? `<div class="campos" style="margin-top:14px">${campo({ nome: "ajuste", rotulo: "Se quiser outra versão, diga o que mudar (só isso muda; o resto fica igual)", tipo: "textarea", largo: true })}
        ${["criativos", "designer", "social", "video"].includes(t.agente) ? campo({ nome: "recriar", rotulo: "Refazer do zero, com outras referências (marque se não gostou da peça inteira)", tipo: "checkbox", valor: false, largo: true }) : ""}
        <div class="largo"><span class="rotulo-anexos">Arquivos novos para esta versão (opcional)</span><div id="aj-anexos" class="anexos-caixa"></div></div></div>` : ""}`,
    aoAbrir: (corpo) => {
      galeriaTrabalho(t, $("#galeria-trabalho")); if (pode) sel = seletorAnexos($("#aj-anexos", corpo), corpo);
      $$("[data-escolha]", corpo).forEach((b) => b.addEventListener("click", async () => {
        const extra = ($("[name=resposta]", corpo)?.value || "").trim();
        try {
          await api("POST", `trabalhos/${t.id}/responder`, { resposta: `Escolho a opção ${b.dataset.escolha}.${extra ? ` ${extra}` : ""}` });
          avisar(`Opção ${b.dataset.escolha} escolhida: o agente finaliza`); $("#dialogo").close(); recarregar();
        } catch (e) { avisar(e.message); }
      }));
    },
    acoes: pode ? [
      ...excluir,
      ...(t.pasta ? [{ texto: "Abrir pasta", acao: async () => { await abrirNoDrive(() => api("POST", `trabalhos/${t.id}/pasta`, {})); return false; } }] : []),
      { texto: "Pedir nova versão", acao: async (v) => {
        if (!v.ajuste.trim() && !v.recriar) throw new Error("Escreva o que deve mudar na nova versão.");
        await api("POST", `trabalhos/${t.id}/refazer`, { ajuste: v.ajuste, recriar: !!v.recriar, anexos: exigirAnexosProntos(sel) }); avisar("Nova versão na fila"); recarregar();
      } },
      { texto: "Fechar", acao: () => {} },
      { texto: "Aprovar", classe: "primario", acao: async () => { await api("POST", `trabalhos/${t.id}/aprovar`, {}); avisar("Entrega aprovada"); recarregar(); } },
    ] : t.status === "aguardando_resposta" ? [...excluir,
      { texto: "Fechar", acao: () => {} },
      { texto: "Responder e continuar", classe: "primario", acao: async (v) => {
        if (!v.resposta.trim()) throw new Error("Escreva a resposta.");
        await api("POST", `trabalhos/${t.id}/responder`, { resposta: v.resposta }); avisar("Respondido: o agente continua"); recarregar();
      } }] : [...excluir,
      ...(t.pasta ? [{ texto: "Abrir pasta", acao: async () => { await abrirNoDrive(() => api("POST", `trabalhos/${t.id}/pasta`, {})); return false; } }] : []),
      ...(t.status === "erro" ? [{ texto: "Tentar de novo", classe: "primario", acao: async () => {
        await api("POST", `trabalhos/${t.id}/tentar`, {}); avisar("De volta à fila"); recarregar(); } }] : []),
      { texto: "Fechar", acao: () => {} }],
  });
}

ROTAS.agentes = async (param) => {
  const [lista, ags, fila] = await Promise.all([api("GET", "trabalhos?limite=60"), api("GET", "agentes"),
    api("GET", "trabalhos/fila").catch(() => ({}))]);
  const linhas = lista.map((t) => `<tr data-trab="${t.id}" style="cursor:pointer">
    <td>${t.id}</td><td>${esc(t.agente)}</td><td>${esc(t.cliente_nome || "—")}</td>
    <td class="pedido-curto" title="${esc(t.pedido)}">${esc(t.pedido.length > 60 ? `${t.pedido.slice(0, 60)}…` : t.pedido)}</td>
    <td class="status-${t.status}">${esc(STATUS_TRAB[t.status] || t.status)}${t.urgente && t.status === "na_fila" ? ' <b class="urg">urgente</b>' : ""}</td>
    <td>${new Date(t.criado_em * 1000).toLocaleDateString("pt-BR")}</td>
    <td>${t.executor === "claude" ? "Claude Code" : "Modelo local"}</td></tr>`).join("");
  main.innerHTML = `
    <div class="topo"><div><h1>Agentes</h1><p class="sub">Peça um trabalho, acompanhe a fila e aprove as entregas.</p></div>
      <div class="acoes-topo">${fila.economia && fila.economia.modo !== "normal" && !fila.pausada
        ? `<span class="eco-aviso" title="${esc(fila.economia.motivo)}">Modo econômico · ${esc(fila.economia.modo === "leve" ? "pesados esperando" : "só urgentes")}</span>` : ""}${fila.pausada
        ? `<span class="sub">Fila pausada${fila.na_fila ? `: ${fila.na_fila} esperando` : ""}${fila.rodando ? ` (o nº ${fila.rodando} ainda termina)` : ""}</span><button class="botao primario" id="fila-retomar">Retomar fila</button>`
        : `<button class="botao" id="fila-pausar" title="Para de começar trabalhos novos. O que está rodando termina (ou cancele ele).">Pausar fila</button>`}</div></div>
    ${fila.atual ? `<div class="traf-faixa"><strong>Rodando agora:</strong> ${esc(fila.atual.nome)} (nº ${fila.atual.id}), há ${Math.max(1, Math.round((Date.now() / 1000 - fila.atual.desde) / 60))} min${fila.atual.ultimo_sinal && Date.now() / 1000 - fila.atual.ultimo_sinal > 900 ? `. Sem novidade há ${Math.round((Date.now() / 1000 - fila.atual.ultimo_sinal) / 60)} min: se parecer travado, cancele e use Tentar de novo` : ""}${fila.na_fila ? `. ${fila.na_fila} esperando a vez (roda um por vez)` : ""}.</div>` : ""}
    ${fila.sem_login && !fila.pausada ? `<div class="traf-faixa erro"><strong>Os agentes estão parados.</strong> ${esc(fila.sem_login)}
      <button class="botao primario" id="fila-ja-liberou">Já conectei, retomar agora</button></div>` : ""}
    ${fila.limite_ate && !fila.pausada && !fila.sem_login ? `<div class="traf-faixa eco-faixa"><strong>Esperando o limite do Claude.</strong> Volta sozinho às ${new Date(fila.limite_ate * 1000).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}, ou antes, se o limite liberar.
      <button class="botao primario" id="fila-ja-liberou">Já liberou, retomar agora</button></div>` : ""}
    ${fila.economia && fila.economia.modo !== "normal" && !fila.pausada && !fila.limite_ate ? `<div class="traf-faixa eco-faixa"><strong>Modo econômico ligado.</strong> ${esc(fila.economia.motivo)}
      Para rodar algo agora, abra o trabalho e marque <em>Urgente</em>. Dá para desligar em Uso do Claude.</div>` : ""}
    <div class="colunas" style="grid-template-columns:minmax(0,1fr) minmax(0,1.6fr)">
      <section class="bloco"><h2>Pedir um trabalho</h2>
        <form id="delegar" class="campos">
          ${campo({ nome: "agente", rotulo: "Agente", tipo: "select", opcoes: ags.map((a) => [a.nome, `${a.titulo} (${a.executor === "claude" ? "Claude Code" : "local"})`]), largo: true })}
          ${campo({ nome: "cliente", rotulo: "Cliente", tipo: "select", opcoes: [["", "Sem cliente"], ...OPCOES.clientes.map((c) => [c.nome, c.nome])], largo: true })}
          ${campo({ nome: "pedido", rotulo: "O que o agente deve fazer", tipo: "textarea", largo: true, obrig: true })}
          ${campo({ nome: "duas_opcoes", rotulo: "Mostrar duas opções de conceito antes de finalizar", tipo: "checkbox", valor: false, largo: true })}
          ${campo({ nome: "urgente", rotulo: "Urgente (passa na frente da fila)", tipo: "checkbox", valor: false, largo: true })}
          <div class="largo"><button class="botao primario" type="submit">Enviar para a fila</button></div>
        </form>
        <p class="sub" style="font-size:13px">${esc(ags.map((a) => `${a.titulo}: ${a.descricao}`).join(" "))}</p></section>
      <section class="bloco"><h2>Trabalhos</h2>
        ${lista.length ? `<div class="tabela-caixa" style="border:0"><table><thead><tr><th>Nº</th><th>Agente</th><th>Cliente</th><th>Pedido</th><th>Situação</th><th>Pedido em</th><th>Feito por</th></tr></thead><tbody>${linhas}</tbody></table></div>`
          : '<p class="vazio">Nenhum trabalho ainda. Peça o primeiro ao lado ou pela voz ao Atlas.</p>'}</section>
    </div>`;
  const recarregar = () => ROTAS.agentes();
  $("#fila-pausar")?.addEventListener("click", async () => {
    await api("POST", "trabalhos/fila/pausar", {});
    avisar(fila.rodando ? `Fila pausada. O trabalho ${fila.rodando} ainda está rodando: abra ele para cancelar.` : "Fila pausada"); recarregar();
  });
  $("#fila-ja-liberou")?.addEventListener("click", async () => { await api("POST", "trabalhos/fila/retomar", {}); avisar("Trabalhos retomados de onde pararam"); recarregar(); });
  $("#fila-retomar")?.addEventListener("click", async () => { await api("POST", "trabalhos/fila/retomar", {}); avisar("Fila retomada"); recarregar(); });
  $("#delegar").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const r = await api("POST", "trabalhos", lerFormulario(e.target));
      avisar(`${r.aviso ? `${r.aviso} ` : ""}Trabalho ${r.trabalho.id} na fila`);
      recarregar();
    } catch (err) { avisar(err.message); }
  });
  $$("[data-trab]").forEach((tr) => tr.addEventListener("click", () => abrirTrabalho(+tr.dataset.trab, recarregar)));
  if (param) abrirTrabalho(+param, recarregar);
  clearInterval(navegar.timer);
  if (lista.some((t) => ["na_fila", "executando"].includes(t.status))) {
    navegar.timer = setInterval(() => { if (!$("#dialogo").open) recarregar(); }, 8000);
  }
};

// ── agenda (Google Agenda dentro do sistema) ──────────────────────────────
// Dia, semana e mês desenhados a partir dos eventos do Google Agenda. Clique
// num horário vazio para criar, num evento para editar; arraste para mover
// e puxe a borda de baixo para mudar o fim.
const AG_HORA = 48;                       // altura de uma hora na grade, em px
const AG_DIAS = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"];
const AG_CORES = [["", "Padrão"], ["7", "Pavão"], ["9", "Mirtilo"], ["1", "Lavanda"], ["3", "Uva"], ["4", "Flamingo"],
  ["11", "Tomate"], ["6", "Tangerina"], ["5", "Banana"], ["2", "Sálvia"], ["10", "Manjericão"], ["8", "Grafite"]];
const AG = { vista: lembrar("central.agenda.vista", window.innerWidth < 600 ? "dia" : "semana"), ancora: new Date(), eventos: [] };

const agIso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const agHm = (d) => `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
const agDia = (iso) => { const [a, m, d] = iso.slice(0, 10).split("-").map(Number); return new Date(a, m - 1, d); };
const agMais = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
const agTextoCor = (hex) => { const n = parseInt(hex.slice(1), 16); const l = (0.299 * (n >> 16) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)) / 255; return l > 0.66 ? "#1F1F1F" : "#fff"; };

function agIntervalo() {
  const a = new Date(AG.ancora.getFullYear(), AG.ancora.getMonth(), AG.ancora.getDate());
  if (AG.vista === "dia") return [a, agMais(a, 1)];
  if (AG.vista === "semana") { const ini = agMais(a, -a.getDay()); return [ini, agMais(ini, 7)]; }
  const primeiro = new Date(a.getFullYear(), a.getMonth(), 1);
  const ini = agMais(primeiro, -primeiro.getDay());
  return [ini, agMais(ini, 42)];
}

function agTitulo() {
  const [ini, fim] = agIntervalo();
  const ultimo = agMais(fim, -1);
  if (AG.vista === "dia") return ini.toLocaleDateString("pt-BR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  if (AG.vista === "mes") return `${MESES_LONGOS[AG.ancora.getMonth()]} de ${AG.ancora.getFullYear()}`;
  const mesmoMes = ini.getMonth() === ultimo.getMonth();
  return `${ini.getDate()}${mesmoMes ? "" : ` de ${MESES[ini.getMonth()]}`} a ${ultimo.getDate()} de ${MESES[ultimo.getMonth()]} de ${ultimo.getFullYear()}`;
}

// Pedaços de cada evento por dia (um evento que vira a meia-noite aparece nos dois dias).
function agPedacos(dias) {
  const porDia = Object.fromEntries(dias.map((d) => [agIso(d), { todo: [], hora: [] }]));
  for (const ev of AG.eventos) {
    if (ev.dia_todo) {
      for (let d = agDia(ev.inicio); d < agDia(ev.fim); d = agMais(d, 1)) if (porDia[agIso(d)]) porDia[agIso(d)].todo.push(ev);
      continue;
    }
    const ini = new Date(ev.inicio), fim = new Date(ev.fim);
    for (let d = new Date(ini.getFullYear(), ini.getMonth(), ini.getDate()); d < fim; d = agMais(d, 1)) {
      const k = agIso(d);
      if (!porDia[k]) continue;
      const a = Math.max(0, (ini - d) / 6e4), b = Math.min(1440, (fim - d) / 6e4);
      if (b > a) porDia[k].hora.push({ ev, a, b });
    }
  }
  for (const k in porDia) {               // lado a lado quando se sobrepõem
    const lista = porDia[k].hora.sort((x, y) => x.a - y.a || y.b - x.b);
    let grupo = [], fimGrupo = -1;
    const fechar = () => { const cols = []; for (const p of grupo) { let c = cols.findIndex((f) => f <= p.a); if (c < 0) { c = cols.length; cols.push(0); } cols[c] = p.b; p.col = c; } grupo.forEach((p) => { p.ncols = cols.length; }); };
    for (const p of lista) { if (p.a >= fimGrupo && grupo.length) { fechar(); grupo = []; } grupo.push(p); fimGrupo = Math.max(fimGrupo, p.b); }
    if (grupo.length) fechar();
  }
  return porDia;
}

function agEventoHtml(p) {
  const { ev } = p, h = ((p.b - p.a) / 60) * AG_HORA;
  const larg = 100 / p.ncols, esq = p.col * larg;
  const ini = new Date(ev.inicio), fim = new Date(ev.fim);
  const curto = h < 34;
  return `<div class="ag-ev${curto ? " curto" : ""}${ev.editavel ? "" : " so-ler"}" data-ev="${esc(ev.id)}" tabindex="0"
      style="top:${(p.a / 60) * AG_HORA}px;height:${Math.max(h - 2, 16)}px;left:calc(${esq}% + 1px);width:calc(${p.col === p.ncols - 1 ? larg : larg * 1.15}% - 3px);--c:${ev.cor};color:${agTextoCor(ev.cor)}"
      title="${esc(`${ev.titulo}\n${agHm(ini)} – ${agHm(fim)}${ev.local ? `\n${ev.local}` : ""}`)}">
    <strong>${esc(ev.titulo)}</strong>${curto ? `<span>, ${agHm(ini)}</span>` : `<span>${agHm(ini)} – ${agHm(fim)}</span>`}
    ${ev.editavel ? '<i class="ag-alca" aria-hidden="true"></i>' : ""}</div>`;
}

function agGrade(dias) {
  const porDia = agPedacos(dias), hoje = agIso(new Date()), agora = new Date();
  const temTodo = dias.some((d) => porDia[agIso(d)].todo.length);
  const horas = Array.from({ length: 24 }, (_, h) => `<span style="top:${h * AG_HORA}px">${h ? `${String(h).padStart(2, "0")}:00` : ""}</span>`).join("");
  return `<div class="ag-semana" style="--dias:${dias.length};--hora:${AG_HORA}px">
    <div class="ag-cab"><div></div>${dias.map((d) => `<button class="ag-dia-cab${agIso(d) === hoje ? " hoje" : ""}" data-ir-dia="${agIso(d)}"><span>${AG_DIAS[d.getDay()]}</span><b>${d.getDate()}</b></button>`).join("")}</div>
    ${temTodo ? `<div class="ag-todo"><div class="ag-rot">dia todo</div>${dias.map((d) => `<div class="ag-todo-dia" data-novo-dia="${agIso(d)}">${porDia[agIso(d)].todo.map((ev) => `<div class="ag-chip" data-ev="${esc(ev.id)}" tabindex="0" style="--c:${ev.cor};color:${agTextoCor(ev.cor)}">${esc(ev.titulo)}</div>`).join("")}</div>`).join("")}</div>` : ""}
    <div class="ag-corpo" id="ag-corpo">
      <div class="ag-horas">${horas}</div>
      ${dias.map((d) => { const k = agIso(d); const min = agora.getHours() * 60 + agora.getMinutes();
        return `<div class="ag-col${k === hoje ? " hoje" : ""}" data-dia="${k}">${porDia[k].hora.map(agEventoHtml).join("")}${k === hoje ? `<div class="ag-agora" style="top:${(min / 60) * AG_HORA}px"></div>` : ""}</div>`; }).join("")}
    </div></div>`;
}

function agMes() {
  const [ini] = agIntervalo(), dias = Array.from({ length: 42 }, (_, i) => agMais(ini, i));
  const porDia = agPedacos(dias), hoje = agIso(new Date()), mes = AG.ancora.getMonth();
  return `<div class="ag-mes"><div class="ag-mes-cab">${AG_DIAS.map((d) => `<span>${d}</span>`).join("")}</div>
    <div class="ag-mes-grade">${dias.map((d) => { const k = agIso(d), p = porDia[k];
      const itens = [...p.todo.map((ev) => ({ ev, todo: true })), ...p.hora.filter((x) => x.a === Math.max(0, (new Date(x.ev.inicio) - d) / 6e4)).map((x) => ({ ev: x.ev }))];
      const vis = itens.slice(0, 3);
      return `<div class="ag-mes-dia${d.getMonth() !== mes ? " fora" : ""}${k === hoje ? " hoje" : ""}" data-novo-dia="${k}">
        <button class="ag-mes-num" data-ir-dia="${k}">${d.getDate()}</button>
        ${vis.map(({ ev, todo }) => todo ? `<div class="ag-chip" data-ev="${esc(ev.id)}" tabindex="0" style="--c:${ev.cor};color:${agTextoCor(ev.cor)}">${esc(ev.titulo)}</div>`
          : `<div class="ag-linha" data-ev="${esc(ev.id)}" tabindex="0"><i style="background:${ev.cor}"></i>${agHm(new Date(ev.inicio))} ${esc(ev.titulo)}</div>`).join("")}
        ${itens.length > 3 ? `<button class="ag-mais" data-ir-dia="${k}">+${itens.length - 3} mais</button>` : ""}</div>`; }).join("")}</div></div>`;
}

function agFormulario(ev, padrao) {
  const e = ev || padrao;
  const todo = !!e.dia_todo;
  const ini = todo ? null : new Date(e.inicio), fim = todo ? null : new Date(e.fim);
  const data = todo ? e.inicio.slice(0, 10) : agIso(ini);
  const dataFim = todo ? agIso(agMais(agDia(e.fim), -1)) : agIso(fim);
  return `<div class="campos">
    ${campo({ nome: "titulo", rotulo: "Título", valor: ev ? ev.titulo : "", largo: true, obrig: true })}
    ${campo({ nome: "dia_todo", rotulo: "Dia inteiro", tipo: "checkbox", valor: todo, largo: true })}
    ${campo({ nome: "data", rotulo: "Data", tipo: "date", valor: data })}
    <label class="ag-so-todo">Até<input type="date" name="data_fim" value="${dataFim}"></label>
    <label class="ag-so-hora">Início<input type="time" name="hora_ini" value="${ini ? agHm(ini) : "09:00"}" step="300"></label>
    <label class="ag-so-hora">Fim<input type="time" name="hora_fim" value="${fim ? agHm(fim) : "10:00"}" step="300"></label>
    ${campo({ nome: "local", rotulo: "Local", valor: e.local || "", largo: true })}
    ${campo({ nome: "descricao", rotulo: "Descrição", tipo: "textarea", valor: e.descricao || "", largo: true })}
    ${campo({ nome: "cor_id", rotulo: "Cor", tipo: "select", opcoes: AG_CORES, valor: e.cor_id || "" })}
  </div>`;
}

function agLerFormulario(v) {
  if (!v.titulo.trim()) throw new Error("Dê um nome ao evento.");
  const base = { titulo: v.titulo.trim(), local: v.local, descricao: v.descricao, cor_id: v.cor_id, dia_todo: v.dia_todo };
  if (v.dia_todo) return { ...base, inicio: v.data, fim: agIso(agMais(agDia(v.data_fim || v.data), 1)) };
  let dataFim = v.data;
  if (v.hora_fim <= v.hora_ini) dataFim = agIso(agMais(agDia(v.data), 1));     // passa da meia-noite
  return { ...base, inicio: `${v.data}T${v.hora_ini}`, fim: `${dataFim}T${v.hora_fim}` };
}

function agAlternarCampos(corpo) {
  const caixa = $('[name="dia_todo"]', corpo);
  const aplicar = () => { corpo.classList.toggle("ag-todo-on", caixa.checked); };
  caixa.addEventListener("change", aplicar); aplicar();
}

function agNovo(padrao, recarregar) {
  dialogo({
    titulo: "Novo evento", corpo: agFormulario(null, padrao), aoAbrir: agAlternarCampos,
    acoes: [{ texto: "Cancelar", acao: () => {} },
      { texto: "Criar no Google Agenda", classe: "primario", enviar: true, acao: async (v) => {
        await api("POST", "agenda/eventos", agLerFormulario(v)); avisar("Evento criado"); recarregar(); } }],
  });
}

function agAbrir(ev, recarregar) {
  if (!ev.editavel) {
    dialogo({ titulo: ev.titulo, corpo: `<p class="sub" style="margin-top:0">${ev.dia_todo ? "Dia inteiro" : `${agHm(new Date(ev.inicio))} – ${agHm(new Date(ev.fim))}`} · Feriado nacional (somente leitura)</p>`,
      acoes: [{ texto: "Fechar", classe: "primario", acao: () => {} }] });
    return;
  }
  dialogo({
    titulo: ev.titulo,
    corpo: `${ev.recorrente ? '<p class="sub" style="margin-top:0">Evento recorrente: a mudança vale só para esta ocorrência.</p>' : ""}${agFormulario(ev)}`,
    aoAbrir: agAlternarCampos,
    acoes: [
      { texto: "Excluir", classe: "perigo esquerda", acao: async () => {
        if (!(await confirmarExclusao(`Excluir "${ev.titulo}" do Google Agenda?`))) return false;
        await api("DELETE", `agenda/eventos/${encodeURIComponent(ev.id)}`); avisar("Evento excluído"); recarregar(); } },
      ...(ev.link ? [{ texto: "Abrir no Google", acao: () => { window.open(ev.link, "_blank"); return false; } }] : []),
      { texto: "Cancelar", acao: () => {} },
      { texto: "Salvar", classe: "primario", enviar: true, acao: async (v) => {
        await api("PATCH", `agenda/eventos/${encodeURIComponent(ev.id)}`, agLerFormulario(v)); avisar("Evento atualizado"); recarregar(); } },
    ],
  });
}

// Arrastar: mover (o evento inteiro) ou esticar (a alça de baixo). Passos de 15 min.
function agArrastar(recarregar) {
  const corpo = $("#ag-corpo");
  if (!corpo) return;
  $$(".ag-ev", corpo).forEach((el) => el.addEventListener("pointerdown", (e) => {
    const ev = AG.eventos.find((x) => x.id === el.dataset.ev);
    if (!ev || !ev.editavel || e.button !== 0) return;
    const esticar = e.target.classList.contains("ag-alca");
    const cols = $$(".ag-col", corpo), y0 = e.clientY, x0 = e.clientX, topo0 = el.offsetTop, alt0 = el.offsetHeight;
    const col0 = cols.indexOf(el.parentElement);
    let mexeu = false, dMin = 0, dDia = 0;
    el.setPointerCapture(e.pointerId);
    const mover = (m) => {
      if (!mexeu && Math.abs(m.clientY - y0) + Math.abs(m.clientX - x0) < 5) return;
      mexeu = true; el.classList.add("arrastando");
      dMin = Math.round(((m.clientY - y0) / AG_HORA) * 60 / 15) * 15;
      if (esticar) { el.style.height = `${Math.max(alt0 + (dMin / 60) * AG_HORA, AG_HORA / 4)}px`; return; }
      el.style.top = `${topo0 + (dMin / 60) * AG_HORA}px`;
      const alvo = cols.findIndex((c) => { const r = c.getBoundingClientRect(); return m.clientX >= r.left && m.clientX < r.right; });
      dDia = alvo < 0 ? dDia : alvo - col0;
      el.style.transform = `translateX(${dDia * (cols[0].getBoundingClientRect().width)}px)`;
    };
    const soltar = async () => {
      el.removeEventListener("pointermove", mover); el.removeEventListener("pointerup", soltar);
      if (!mexeu) { agAbrir(ev, recarregar); return; }
      const ini = new Date(ev.inicio), fim = new Date(ev.fim);
      let nIni = ini, nFim = new Date(fim.getTime() + dMin * 6e4);
      if (!esticar) { nIni = new Date(ini.getTime() + dMin * 6e4); nIni.setDate(nIni.getDate() + dDia); nFim = new Date(nIni.getTime() + (fim - ini)); }
      if (nFim <= nIni) nFim = new Date(nIni.getTime() + 15 * 6e4);
      try {
        await api("PATCH", `agenda/eventos/${encodeURIComponent(ev.id)}`, { inicio: `${agIso(nIni)}T${agHm(nIni)}`, fim: `${agIso(nFim)}T${agHm(nFim)}`, dia_todo: false });
        avisar(esticar ? `"${ev.titulo}" agora termina às ${agHm(nFim)}` : `"${ev.titulo}" movido para ${nIni.toLocaleDateString("pt-BR", { weekday: "short", day: "numeric" })}, ${agHm(nIni)}`);
      } catch (err) { avisar(err.message); }
      recarregar();
    };
    el.addEventListener("pointermove", mover); el.addEventListener("pointerup", soltar);
  }));
}

ROTAS.agenda = async () => {
  main.innerHTML = `<div class="ag">
    <div class="ag-barra">
      <div class="ag-nav"><button class="botao" id="ag-hoje">Hoje</button>
        <button class="botao-icone" id="ag-ant" aria-label="Anterior">‹</button><button class="botao-icone" id="ag-prox" aria-label="Próximo">›</button>
        <h1 id="ag-titulo"></h1></div>
      <div class="ag-acoes"><div class="grupo filtros" role="group" aria-label="Visão">${[["dia", "Dia"], ["semana", "Semana"], ["mes", "Mês"]].map(([v, t]) => `<button type="button" data-vista="${v}" aria-pressed="${AG.vista === v}">${t}</button>`).join("")}</div>
        <button class="botao primario" id="ag-novo">Novo evento</button></div>
    </div>
    <div id="ag-area" class="ag-area"><p class="sub">Carregando o Google Agenda…</p></div></div>`;
  let rolagem = null;
  const desenhar = async () => {
    const [ini, fim] = agIntervalo();
    $("#ag-titulo").textContent = agTitulo();
    $$("[data-vista]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.vista === AG.vista)));
    try {
      const r = await api("GET", `agenda/eventos?de=${agIso(ini)}&ate=${agIso(fim)}`);
      AG.eventos = r.eventos;
    } catch (e) {
      $("#ag-area").innerHTML = `<div class="bloco"><p class="erro" style="margin-top:0">Não consegui ler o Google Agenda: ${esc(e.message)}</p>
        <p class="sub">Se a conexão com o Google expirou, reconecte no PC: na pasta do Atlas, rode <code>python connect_google_calendar.py</code> e autorize no navegador.</p></div>`;
      return;
    }
    const antiga = $("#ag-corpo");
    if (antiga) rolagem = antiga.scrollTop;
    const dias = Array.from({ length: Math.round((fim - ini) / 864e5) }, (_, i) => agMais(ini, i));
    $("#ag-area").innerHTML = AG.vista === "mes" ? agMes() : agGrade(dias);
    const corpo = $("#ag-corpo");
    if (corpo) {
      const agora = new Date();
      corpo.scrollTop = rolagem ?? Math.max(0, (dias.some((d) => agIso(d) === agIso(agora)) ? agora.getHours() - 2 : 7) * AG_HORA);
      corpo.addEventListener("click", (e) => {
        const col = e.target.closest(".ag-col");
        if (!col || e.target.closest(".ag-ev")) return;
        const min = Math.floor(((e.clientY - col.getBoundingClientRect().top) / AG_HORA) * 2) * 30;
        const ini = new Date(agDia(col.dataset.dia).getTime() + min * 6e4);
        agNovo({ inicio: ini.toISOString(), fim: new Date(ini.getTime() + 36e5).toISOString() }, desenhar);
      });
      agArrastar(desenhar);
    }
    $$("#ag-area [data-ev]:not(.ag-ev)").forEach((el) => {
      const abrir = (e) => { e.stopPropagation(); agAbrir(AG.eventos.find((x) => x.id === el.dataset.ev), desenhar); };
      el.addEventListener("click", abrir);
      el.addEventListener("keydown", (e) => { if (e.key === "Enter") abrir(e); });
    });
    $$("#ag-area .ag-ev").forEach((el) => el.addEventListener("keydown", (e) => { if (e.key === "Enter") agAbrir(AG.eventos.find((x) => x.id === el.dataset.ev), desenhar); }));
    $$("#ag-area [data-ir-dia]").forEach((b) => b.addEventListener("click", (e) => { e.stopPropagation(); AG.ancora = agDia(b.dataset.irDia); AG.vista = "dia"; guardar("central.agenda.vista", "dia"); rolagem = null; desenhar(); }));
    $$("#ag-area [data-novo-dia]").forEach((c) => c.addEventListener("click", (e) => {
      if (e.target !== c) return;
      const d = agDia(c.dataset.novoDia);
      if (c.classList.contains("ag-todo-dia")) agNovo({ dia_todo: true, inicio: c.dataset.novoDia, fim: agIso(agMais(d, 1)) }, desenhar);
      else agNovo({ inicio: new Date(d.getTime() + 9 * 36e5).toISOString(), fim: new Date(d.getTime() + 10 * 36e5).toISOString() }, desenhar);
    }));
  };
  const andar = (n) => {
    const a = AG.ancora;
    AG.ancora = AG.vista === "mes" ? new Date(a.getFullYear(), a.getMonth() + n, 1) : agMais(a, n * (AG.vista === "dia" ? 1 : 7));
    rolagem = null; desenhar();
  };
  $("#ag-hoje").addEventListener("click", () => { AG.ancora = new Date(); rolagem = null; desenhar(); });
  $("#ag-ant").addEventListener("click", () => andar(-1));
  $("#ag-prox").addEventListener("click", () => andar(1));
  $$("[data-vista]").forEach((b) => b.addEventListener("click", () => { AG.vista = b.dataset.vista; guardar("central.agenda.vista", AG.vista); rolagem = null; desenhar(); }));
  $("#ag-novo").addEventListener("click", () => {
    const d = new Date(); d.setMinutes(0, 0, 0); d.setHours(d.getHours() + 1);
    agNovo({ inicio: d.toISOString(), fim: new Date(d.getTime() + 36e5).toISOString() }, desenhar);
  });
  await desenhar();
  clearInterval(navegar.timer);
  navegar.timer = setInterval(() => { if (!$("#dialogo").open && !document.hidden && !$(".ag-ev.arrastando")) desenhar().catch(() => {}); }, 60000);
};

// ── escritório ────────────────────────────────────────────────────────────
// A equipe de agentes como um escritório: cada um na sua mesa, com o que está
// fazendo agora num balão. Atualiza sozinho a cada poucos segundos.
const ESTADO_AGENTE = {
  trabalhando: "Trabalhando", esperando_voce: "Esperando você", erro: "Travou", na_fila: "Com tarefa na fila", livre: "Livre",
};
const SITUACAO_PROJ = { planejando: "Gerente planejando", andamento: "Em andamento", aguardando: "Esperando você", concluido: "Concluído", erro: "Com erro" };
const PELES = ["#F1C7A5", "#D9A47E", "#B07A55", "#7A4E33"];
const CABELOS = ["#2B1D14", "#4A3426", "#1B1B1B", "#7A5230", "#B9A48A"];

function hashNome(n) { let h = 0; for (const c of n) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h; }

function pessoa(a) {
  // Personagem original, desenhado aqui: cabeça, cabelo, corpo na cor do agente.
  const h = hashNome(a.nome), cor = a.cor || "#5E6E72";
  const pele = PELES[h % PELES.length], cabelo = CABELOS[(h >> 3) % CABELOS.length];
  const cabeloForma = (h >> 6) % 3;
  const cab = [
    `<path d="M86 41c0-11 7-17 14-17s14 6 14 17c-3-6-8-8-14-8s-11 2-14 8z" fill="${cabelo}"/>`,
    `<path d="M85 44c-1-13 6-20 15-20s16 7 15 20c-2-4-4-6-6-7-5 3-13 3-18 0-2 1-4 3-6 7z" fill="${cabelo}"/>`,
    `<path d="M86 40c1-10 7-16 14-16 8 0 14 6 14 16l-1 9c-1-6-3-10-6-12-4 2-10 2-14 0-3 2-5 6-6 12z" fill="${cabelo}"/>`,
  ][cabeloForma];
  const trabalhando = a.estado === "trabalhando";
  const tela = trabalhando ? cor : a.estado === "erro" ? "#C2483B" : "#DCE3E2";
  const linhas = trabalhando ? `<g class="tela-linhas"><rect x="132" y="58" width="22" height="2.4" rx="1" fill="#fff" opacity=".85"/><rect x="132" y="64" width="16" height="2.4" rx="1" fill="#fff" opacity=".7"/><rect x="132" y="70" width="19" height="2.4" rx="1" fill="#fff" opacity=".55"/></g>` : "";
  const papeis = a.fila + a.esperando > 0 ? `<g><rect x="40" y="86" width="22" height="5" rx="1" fill="#fff" stroke="#C9D6D3"/><rect x="42" y="82" width="22" height="5" rx="1" fill="#fff" stroke="#C9D6D3"/><text x="53" y="80" text-anchor="middle" font-size="9" font-weight="700" fill="#5E6E72">${a.fila + a.esperando}</text></g>` : "";
  const mao = a.estado === "esperando_voce"
    ? `<path class="mao-erguida" d="M117 70l9-24" stroke="${cor}" stroke-width="7" stroke-linecap="round"/><circle class="mao-erguida" cx="127" cy="43" r="4.5" fill="${pele}"/>`
    : "";
  const bracos = a.estado === "esperando_voce"
    ? `<path d="M84 72l-6 16" stroke="${cor}" stroke-width="7" stroke-linecap="round"/>`
    : `<g class="${trabalhando ? "digitando" : ""}"><path d="M84 72l18 16" stroke="${cor}" stroke-width="7" stroke-linecap="round"/><path d="M116 72l-6 16" stroke="${cor}" stroke-width="7" stroke-linecap="round"/></g>`;
  const extra = a.estado === "livre" ? `<g class="xicara"><rect x="163" y="80" width="9" height="9" rx="2" fill="#fff" stroke="#9AA9AB"/><path d="M172 83h3v3h-3" fill="none" stroke="#9AA9AB"/><path class="vapor" d="M166 77c-2-3 2-4 0-7M170 77c-2-3 2-4 0-7" stroke="#9AA9AB" fill="none" stroke-linecap="round"/></g>` : "";
  return `<svg class="cena" viewBox="0 0 200 120" role="img" aria-label="${esc(a.titulo)}: ${esc(ESTADO_AGENTE[a.estado])}">
    <ellipse cx="100" cy="112" rx="78" ry="6" fill="#0B1D23" opacity=".06"/>
    <rect x="86" y="92" width="28" height="22" rx="4" fill="#C9D6D3"/>
    <path d="M78 64c0-8 10-12 22-12s22 4 22 12v28H78z" fill="${cor}"/>
    <rect x="94" y="46" width="12" height="9" fill="${pele}"/>
    <circle cx="100" cy="38" r="13" fill="${pele}"/>
    ${cab}
    ${a.estado === "livre" ? '<path d="M95 40h3M102 40h3" stroke="#0E1A1E" stroke-width="1.6" stroke-linecap="round"/>' : '<circle cx="96" cy="39" r="1.5" fill="#0E1A1E"/><circle cx="104" cy="39" r="1.5" fill="#0E1A1E"/>'}
    ${bracos}${mao}
    <rect x="24" y="88" width="152" height="8" rx="2" fill="#E6ECEB" stroke="#C9D6D3"/>
    <rect x="34" y="96" width="5" height="18" fill="#C9D6D3"/><rect x="161" y="96" width="5" height="18" fill="#C9D6D3"/>
    <rect x="126" y="50" width="34" height="27" rx="3" fill="${tela}" stroke="#0B1D23" stroke-width="2"/>${linhas}
    <rect x="140" y="77" width="6" height="11" fill="#0B1D23"/>
    ${papeis}${extra}
    ${a.estado === "erro" ? '<text x="143" y="70" text-anchor="middle" font-size="16" font-weight="800" fill="#fff">!</text>' : ""}
  </svg>`;
}

function balaoAgente(a) {
  const alvo = (t) => [t.titulo || t.pedido, t.cliente].filter(Boolean).join(" · ");
  if (a.estado === "trabalhando") return `Fazendo agora: ${alvo(a.atual)}`;
  if (a.estado === "esperando_voce") return a.aprovar[0].pergunta ? `Tenho uma pergunta: ${a.aprovar[0].pergunta}` : `Terminei "${a.aprovar[0].titulo || a.aprovar[0].pedido.slice(0, 50)}". Pode conferir?`;
  if (a.estado === "erro") return /not logged in|\/login/i.test(a.erro.erro || "") ? "Travei: o Claude Code não está conectado à sua conta. Clique para ver como resolver." : `Travei: ${a.erro.erro || "erro sem detalhe"}`;
  if (a.estado === "na_fila") return `Próximo: ${alvo(a.proximo)}`;
  if (a.esperando) return `Aguardando a etapa anterior (${a.esperando})`;
  return a.ultimo ? `Livre. Último: ${alvo(a.ultimo)}` : "Livre";
}

function mesa(a) {
  return `<button class="mesa estado-${a.estado}" data-agente="${esc(a.nome)}" style="--cor:${esc(a.cor || "#5E6E72")}">
    <span class="balao">${esc(balaoAgente(a))}</span>
    ${pessoa(a)}
    <span class="mesa-nome">${esc(a.titulo)}</span>
    <span class="mesa-meta"><span class="ponto-estado"></span>${esc(a.estado === "livre" && a.esperando ? "Aguardando etapa anterior" : ESTADO_AGENTE[a.estado])}${a.fila > 1 || (a.fila && a.estado !== "na_fila") ? ` · ${a.fila} na fila` : ""}
      · ${a.executor === "claude" ? "Claude Code" : "local"}</span>
  </button>`;
}

function cartaoProjeto(p, cores) {
  const [feitas, total] = p.progresso;
  const etapas = p.etapas.filter((e) => e.agente !== "gerente" || p.situacao === "planejando");
  return `<article class="projeto sit-${p.situacao}">
    <div class="projeto-topo"><div><h3>${esc(p.titulo)}</h3><p class="sub">${esc(p.cliente_nome || "Sem cliente")} · <span class="sit">${esc(SITUACAO_PROJ[p.situacao] || p.situacao)}</span></p></div>
      <button class="botao-icone" data-apagar-proj="${p.id}" title="Excluir projeto" aria-label="Excluir projeto ${esc(p.titulo)}">✕</button></div>
    <div class="projeto-pasta"><span class="sub" title="${esc(p.pasta_destino || "")}">📁 ${esc(p.pasta_destino ? p.pasta_destino.split(/[\\/]/).slice(-2).join(" / ") : "sem pasta definida")}</span>
      <span>${p.pasta_destino ? `<button class="link-botao" data-abrir-proj="${p.id}">Abrir</button> · ` : ""}<button class="link-botao" data-pasta-proj="${p.id}">Mudar pasta</button></span></div>
    <div class="progresso" role="progressbar" aria-valuemin="0" aria-valuemax="${total}" aria-valuenow="${feitas}"><span style="width:${total ? (feitas / total) * 100 : 4}%"></span></div>
    <ol class="etapas">${etapas.map((e) => `<li><button class="etapa st-${e.status}" data-trab="${e.id}" style="--cor:${esc(cores[e.agente] || "#5E6E72")}" title="${esc(STATUS_TRAB[e.status] || e.status)}">
      <span class="etapa-ponto"></span>${esc(e.titulo || e.agente)}${e.aprovacao && e.status !== "aprovado" ? ' <span class="etapa-aprova" title="Precisa da sua aprovação">✓?</span>' : ""}</button></li>`).join("")}</ol>
  </article>`;
}

function novoProjeto(recarregar) {
  let sel = null;
  api("GET", "marcas").then((ms) => {
    const sel = $("#np-marca");
    if (sel) sel.insertAdjacentHTML("beforeend", ms.filter((m) => m.pasta).map((m) => `<option value="${esc(m.nome)}">${esc(m.nome)}${m.cliente_nome ? ` (${esc(m.cliente_nome)})` : ""}</option>`).join(""));
  }).catch(() => {});
  dialogo({
    titulo: "Novo projeto",
    corpo: `<p class="sub" style="margin-top:0">Descreva o que o cliente precisa. O gerente monta o plano, distribui as etapas para a equipe e te chama para aprovar nos pontos importantes.</p>
      <div class="campos">
        ${campo({ nome: "cliente", rotulo: "Cliente", tipo: "select", opcoes: [["", "Sem cliente"], ...OPCOES.clientes.map((c) => [c.nome, c.nome])], largo: true })}
        <label class="largo">Pasta do cliente (onde estão logos e fotos, e onde o projeto será salvo)<select name="marca" id="np-marca"><option value="">Automático (pela marca citada ou pelo cliente)</option></select></label>
        <label class="largo">Nome da pasta do projeto, dentro da pasta do cliente<input name="pasta_projeto" id="np-pasta" placeholder="Ex.: 80 - Campanha de Natal (vazio: número seguinte + título)"></label>
        ${campo({ nome: "pedido", rotulo: "O que o projeto precisa", tipo: "textarea", largo: true, obrig: true })}
        <div class="largo"><span class="rotulo-anexos">Fotos, vídeos, logos ou referências (opcional; vão para a pasta do projeto)</span><div id="np-anexos" class="anexos-caixa"></div></div>
      </div>`,
    aoAbrir: (corpo) => {
      sel = seletorAnexos($("#np-anexos", corpo), corpo);
      $("#np-marca", corpo).addEventListener("change", async (e) => {
        const campoPasta = $("#np-pasta", corpo);
        if (!e.target.value) return;
        try {
          const r = await api("GET", `projetos/proxima-pasta?marca=${encodeURIComponent(e.target.value)}`);
          if (r.numero && (!campoPasta.value || /^\d+ - $/.test(campoPasta.value))) campoPasta.value = `${r.numero} - `;
        } catch (_) { /* sem sugestão */ }
      });
    },
    acoes: [
      { texto: "Cancelar", acao: () => {} },
      { texto: "Começar projeto", classe: "primario", enviar: true, acao: async (v) => {
        if (!v.pedido.trim()) throw new Error("Descreva o que o projeto precisa.");
        const r = await api("POST", "projetos", { ...v, anexos: exigirAnexosProntos(sel) });
        if (r.aviso) avisar(r.aviso);
        avisar(`${r.aviso ? `${r.aviso} ` : ""}Projeto aberto: o gerente está montando o plano`);
        recarregar();
      } },
    ],
  });
}

function mudarPastaProjeto(p, recarregar) {
  const atual = p.pasta_destino ? p.pasta_destino.split(/[\\/]/).pop() : "";
  api("GET", "marcas").then((ms) => {
    const ops = [["", "A mesma pasta de cliente"], ...ms.filter((m) => m.pasta).map((m) => [m.nome, `${m.nome}${m.cliente_nome ? ` (${m.cliente_nome})` : ""}`])];
    dialogo({
      titulo: `Pasta do projeto: ${p.titulo}`,
      corpo: `<p class="sub" style="margin-top:0">Onde as etapas deste projeto gravam os arquivos. Se a pasta atual já tem arquivos, ela é movida com tudo dentro.</p>
        <div class="campos">${campo({ nome: "marca", rotulo: "Pasta do cliente", tipo: "select", opcoes: ops, largo: true })}
        ${campo({ nome: "nome", rotulo: "Nome da pasta do projeto", valor: atual, largo: true, ajuda: "Ex.: 80 - Campanha de Natal. Sem número, o Atlas põe o próximo." })}</div>`,
      acoes: [
        { texto: "Cancelar", acao: () => {} },
        { texto: "Salvar", classe: "primario", enviar: true, acao: async (v) => {
          const r = await api("POST", `projetos/${p.id}/pasta`, v);
          avisar(`Projeto agora grava em ${r.pasta_destino.split(/[\\/]/).slice(-2).join(" / ")}`); recarregar();
        } },
      ],
    });
  }).catch((e) => avisar(e.message));
}

async function fichaAgente(a, recarregar) {
  await opcoes().catch(() => null);
  const itens = [...(a.atual ? [a.atual] : []), ...a.aprovar, ...(a.erro ? [a.erro] : []), ...(a.proximo ? [a.proximo] : [])];
  dialogo({
    titulo: a.titulo,
    corpo: `<p class="sub" style="margin-top:0">${esc(a.descricao)}<br>Feito por ${a.executor === "claude" ? "Claude Code (assinatura)" : "modelo local"}.</p>
      ${itens.length ? `<ul class="lista">${itens.map((t) => `<li><a href="#" data-abrir="${t.id}">${esc(t.titulo || t.pedido.slice(0, 70))}</a><span class="meta status-${t.status}">${esc(STATUS_TRAB[t.status] || t.status)}</span></li>`).join("")}</ul>` : '<p class="vazio">Sem trabalhos agora.</p>'}
      <details class="pedido-rapido"><summary>Mandar um trabalho para ${esc(a.titulo)}</summary><div class="campos">
        ${campo({ nome: "cliente", rotulo: "Cliente", tipo: "select", opcoes: [["", "Sem cliente"], ...(OPCOES?.clientes || []).map((c) => [c.nome, c.nome])], largo: true })}
        ${campo({ nome: "pedido", rotulo: "O que ele deve fazer", tipo: "textarea", largo: true })}
        ${campo({ nome: "duas_opcoes", rotulo: "Mostrar duas opções de conceito antes", tipo: "checkbox", valor: false })}
        ${campo({ nome: "urgente", rotulo: "Urgente", tipo: "checkbox", valor: false })}</div></details>`,
    acoes: [{ texto: "Fechar", acao: () => {} }, { texto: "Mandar para a fila", classe: "primario", acao: async (v) => {
      if (!(v.pedido || "").trim()) { location.hash = "#/agentes"; return; }
      const r = await api("POST", "trabalhos", { agente: a.nome, pedido: v.pedido, cliente: v.cliente, duas_opcoes: v.duas_opcoes, urgente: v.urgente });
      avisar(`${r.aviso ? `${r.aviso} ` : ""}Trabalho ${r.trabalho.id} na fila de ${a.titulo}`); recarregar?.();
    } }],
    aoAbrir: (corpo) => $$("[data-abrir]", corpo).forEach((l) => l.addEventListener("click", (e) => { e.preventDefault(); abrirTrabalho(+l.dataset.abrir, recarregar); })),
  });
}

// ── Tráfego: análise diária do Meta Ads, otimizações com a sua aprovação ────
const TRAF_TIPOS = { pausar: "Pausar", reativar: "Reativar", orcamento: "Orçamento", publico: "Público", estrutura: "Estrutura", subir_criativo: "Subir criativos", criativo: "Criativo novo", manual: "Recomendação" };
const TRAF_CRIAM = ["estrutura", "subir_criativo"];
const TRAF_VEREDITO = { escalar: "Escalar", manter: "Manter", cansado: "Cansado", pausar: "Pausar" };

function detalhesAcao(a) {
  const d = a.detalhes || {};
  if (a.tipo === "subir_criativo") {
    return `<div class="traf-pecas">${(d.pecas || []).map((p, i) => `<div class="traf-peca">
      <span class="traf-peca-img" data-peca="${a.id}:${i}"></span>
      <div><p class="traf-peca-texto">${esc(p.texto_principal || "")}</p>
        <p class="sub"><strong>${esc(p.titulo || "")}</strong>${p.descricao ? ` · ${esc(p.descricao)}` : ""} · CTA ${esc(p.cta || d.cta || "")}</p></div></div>`).join("")}</div>
      <p class="sub">Campanha: ${esc(d.campanha || "—")} · destino: ${esc(d.destino || "o mesmo dos outros anúncios")}</p>`;
  }
  const criativos = Array.isArray(d.criativos) ? d.criativos : [];
  const listaCriativos = criativos.length ? `<div class="traf-criativos"><strong>Criativos que vão entrar (${criativos.length})</strong><ul>${criativos.map((c) => `<li><span>${esc(c.nome || c.id)}</span>
      <span class="sub">${esc(c.formato || "")}${c.custo_resultado_30d ? ` · R$ ${numBR(c.custo_resultado_30d, 2)}/resultado` : ""}${c.resultados_30d ? ` · ${numBR(c.resultados_30d)} result.` : ""}${c.roas_30d ? ` · ROAS ${numBR(c.roas_30d, 2)}` : ""}${c.ctr_30d ? ` · CTR ${numBR(c.ctr_30d, 2)}%` : ""}</span>
      ${c.porque ? `<span class="sub">${esc(c.porque)}</span>` : ""}</li>`).join("")}</ul></div>` : "";
  const chaves = Object.keys(d).filter((k) => k !== "criativos");
  if (!chaves.length) return listaCriativos;
  const valor = (v) => (typeof v === "object" ? JSON.stringify(v, null, 1) : String(v));
  return `${listaCriativos}<details class="traf-detalhes"><summary>O que muda exatamente</summary><ul>${chaves.map((k) => `<li><strong>${esc(k.replace(/_/g, " "))}:</strong> ${esc(valor(d[k]))}</li>`).join("")}</ul></details>`;
}

async function hidratarPecas(caixa) {
  for (const el of $$("[data-peca]:not([data-pronto])", caixa)) {
    el.dataset.pronto = "1";
    const [id, i] = el.dataset.peca.split(":");
    try {
      const r = await fetch(`/api/trafego/acoes/${id}/arquivo?i=${i}`, { headers: { "X-Central": "1" } });
      if (!r.ok) throw new Error();
      const b = await r.blob();
      const url = URL.createObjectURL(b);
      el.innerHTML = b.type.startsWith("video/") ? `<video src="${url}" muted playsinline controls></video>` : `<img src="${url}" alt="">`;
    } catch (_) { el.textContent = "sem prévia"; }
  }
}
const TRAF_SIT = { bem: "Bem", atencao: "Atenção", critico: "Crítico", erro: "Erro" };
const TRAF_NIVEL = { campanha: "campanha", conjunto: "conjunto", anuncio: "anúncio", conta: "conta" };
const numBR = (v, casas = 0) => (v === null || v === undefined || v === "" || Number.isNaN(+v) ? "—" : (+v).toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas }));

function cartaoAcao(a) {
  const mud = a.de || a.para ? `<span class="traf-mudanca">${esc(a.tipo === "orcamento" ? `R$ ${a.de}` : a.de)} → <strong>${esc(a.tipo === "orcamento" ? `R$ ${a.para}` : a.para)}</strong></span>` : "";
  if (a.status === "produzindo") {
    const pid = a.detalhes?.projeto_id;
    return `<article class="traf-acao traf-na-equipe">
    <div class="traf-acao-topo"><span class="traf-tipo tipo-${esc(a.tipo)}">${esc(TRAF_TIPOS[a.tipo] || a.tipo)}</span>
      <span class="sub">${esc(a.conta_nome || a.conta_id)}${a.nivel ? ` · ${esc(TRAF_NIVEL[a.nivel] || a.nivel)}` : ""}</span></div>
    <p class="traf-alvo">${esc(a.alvo_nome || "—")}</p>
    <p class="traf-estado">Na equipe de criação${pid ? ` (projeto ${pid})` : ""}. Quando você aprovar as peças no Escritório, elas voltam aqui como "Subir criativos", com conjunto e textos prontos.</p>
    <div class="traf-botoes"><button class="botao" data-rejeitar="${a.id}">Não subir mais</button>
      <a class="botao" href="#/escritorio">Ver no Escritório</a></div></article>`;
  }
  const estado = a.status === "aplicando" ? `<span class="traf-estado">${a.tipo === "criativo" ? esc(a.resultado || "Montando a subida…") : "Aplicando no Meta…"}</span>`
    : a.status === "falhou" ? `<details class="traf-falha" open><summary>Não terminou: o gestor explica e pergunta</summary><p>${esc(a.resultado)}</p></details>
      <label class="traf-nota">Responda ao gestor antes de tentar de novo (opcional)<textarea data-nota="${a.id}" rows="2" placeholder="Ex.: mexi no Gerenciador, confira o estado atual; no lugar do criativo arquivado use o vídeo Depoimento Ana"></textarea></label>` : "";
  const botoes = a.status === "aplicando" ? "" : `<div class="traf-botoes">
      <button class="botao" data-rejeitar="${a.id}">Rejeitar</button>
      ${TRAF_CRIAM.includes(a.tipo) ? `<button class="botao" data-aprovar="${a.id}">Criar pausado</button><button class="botao primario" data-aprovar="${a.id}" data-ativar="1">Criar e ativar</button>`
        : `<button class="botao primario" data-aprovar="${a.id}">${a.tipo === "criativo" ? "Pedir à equipe" : a.tipo === "manual" ? "Anotar" : a.status === "falhou" ? "Tentar de novo" : "Aprovar e aplicar"}</button>`}</div>`;
  return `<article class="traf-acao prioridade-${esc(a.prioridade)}">
    <div class="traf-acao-topo"><span class="traf-tipo tipo-${esc(a.tipo)}">${esc(TRAF_TIPOS[a.tipo] || a.tipo)}</span>
      <span class="sub">${esc(a.conta_nome || a.conta_id)}${a.nivel ? ` · ${esc(TRAF_NIVEL[a.nivel] || a.nivel)}` : ""}</span></div>
    <p class="traf-alvo">${esc(a.alvo_nome || "—")} ${mud}</p>
    <p class="traf-motivo">${esc(a.motivo)}</p>
    ${a.impacto ? `<p class="sub traf-impacto">Esperado: ${esc(a.impacto)}</p>` : ""}
    ${detalhesAcao(a)}
    ${estado}${botoes}</article>`;
}

// Contas do Meta agrupadas pelo Gerenciador de Negócios (BM) a que pertencem.
function porBM(lista) {
  const grupos = new Map();
  lista.forEach((c) => { const k = c.negocio || "Sem gerenciador de negócios"; if (!grupos.has(k)) grupos.set(k, []); grupos.get(k).push(c); });
  return [...grupos.entries()].sort((a, b) => (b[1].some((c) => c.ativo) - a[1].some((c) => c.ativo)) || a[0].localeCompare(b[0]));
}

function cartaoConta(c, an) {
  const m = an?.metricas || {};
  const sit = an ? an.situacao : "";
  const kpi = (rot, val) => `<div class="traf-kpi"><span>${rot}</span><strong>${val}</strong></div>`;
  return `<article class="traf-conta${c.ativo ? "" : " inativa"}">
    <div class="traf-conta-topo">
      <div><h3>${sit ? `<span class="traf-sit sit-${esc(sit)}" title="${esc(TRAF_SIT[sit] || sit)}"></span>` : ""}<a class="ind-link" href="#/trafego/${encodeURIComponent(c.id)}">${esc(c.cliente_nome || c.nome)}</a></h3>
        <p class="sub">${esc(c.nome)} · ${esc(c.id)}${an ? ` · análise de ${esc(an.dia.split("-").reverse().join("/"))}` : ""}</p></div>
      <label class="caixa traf-ativo"><input type="checkbox" data-ativo="${esc(c.id)}"${c.ativo ? " checked" : ""}> Análise diária</label>
    </div>
    ${an && !an.erro ? `<div class="traf-kpis">
      ${kpi("Gasto 7 dias", `R$ ${numBR(m.gasto_7d)}`)}
      ${kpi(esc(m.nome_resultado ? `${m.nome_resultado} 7d` : "Resultados 7d"), numBR(m.resultados_7d))}
      ${kpi("Custo por resultado", m.custo_resultado_7d ? `R$ ${numBR(m.custo_resultado_7d, 2)}` : "—")}
      ${m.roas_7d ? kpi("ROAS", numBR(m.roas_7d, 2)) : kpi("CTR", m.ctr_7d ? `${numBR(m.ctr_7d, 2)}%` : "—")}
      ${kpi("Frequência", numBR(m.frequencia_7d, 1))}
      ${m.variacao_custo_resultado_pct ? kpi("Custo vs semana anterior", `${m.variacao_custo_resultado_pct > 0 ? "+" : ""}${numBR(m.variacao_custo_resultado_pct)}%`) : ""}
    </div>
    <p class="traf-resumo">${esc(an.resumo)}</p>
    ${an.alertas?.length ? `<ul class="traf-alertas">${an.alertas.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}` : an?.erro ? `<p class="erro">${esc(an.erro)}</p>` : `<p class="sub">${c.ativo ? "Ainda sem análise." : "Fora da análise diária."}</p>`}
    <div class="traf-botoes">
      <a class="botao primario" href="#/trafego/${encodeURIComponent(c.id)}">Indicadores</a>
      <button class="botao" data-metas="${esc(c.id)}">Metas e cliente</button>
      ${an && !an.erro && an.tem_diagnostico ? `<button class="botao" data-diagnostico="${an.id}">Diagnóstico</button>` : ""}
      ${an && !an.erro ? `<button class="botao" data-relatorio="${an.id}">Relatório</button>` : ""}
      <button class="botao" data-subir="${esc(c.id)}">Subir criativos</button>
      <button class="botao" data-analisar="${esc(c.id)}">Analisar agora</button>
    </div></article>`;
}

function diagnosticoConta(an) {
  const d = an.diagnostico || {};
  const secoes = [["criativos", "Criativos"], ["publicos", "Públicos"], ["estrutura", "Estrutura"], ["funil", "Funil"]]
    .filter(([k]) => d[k]).map(([k, t]) => `<section class="traf-diag"><h3>${t}</h3><div class="md">${mdSimples(d[k])}</div></section>`).join("");
  const rk = d.ranking || [];
  const tabela = rk.length ? `<section class="traf-diag"><h3>Ranking dos anúncios (7 dias)</h3><div class="uso-tabela"><table class="tabela"><thead><tr><th>Anúncio</th><th>Formato</th><th>Gasto</th><th>Result.</th><th>Custo</th><th>CTR</th><th>Freq.</th><th>Gancho</th><th>Veredito</th></tr></thead><tbody>
    ${rk.map((x) => `<tr title="${esc(x.porque || "")}"><td>${esc(x.nome || x.alvo_id)}</td><td>${esc(x.formato || "")}</td><td>R$ ${numBR(x.gasto_7d)}</td><td>${numBR(x.resultados_7d)}</td><td>${x.custo_resultado_7d ? `R$ ${numBR(x.custo_resultado_7d, 2)}` : "—"}</td><td>${x.ctr_7d ? `${numBR(x.ctr_7d, 2)}%` : "—"}</td><td>${numBR(x.frequencia_7d, 1)}</td><td>${x.taxa_gancho ? `${numBR(x.taxa_gancho, 0)}%` : "—"}</td><td><span class="traf-veredito v-${esc(x.veredito || "")}">${esc(TRAF_VEREDITO[x.veredito] || x.veredito || "")}</span></td></tr>`).join("")}</tbody></table></div></section>` : "";
  dialogo({ titulo: `Diagnóstico de ${an.dia.split("-").reverse().join("/")}`, corpo: `<div class="traf-relatorio">${tabela}${secoes || '<p class="vazio">Sem diagnóstico nesta análise.</p>'}</div>`,
    acoes: [{ texto: "Fechar", classe: "primario", acao: () => {} }] });
}

async function subirCriativos(c, recarregar) {
  let sel = null;
  const trabalhos = await api("GET", "trafego/trabalhos").catch(() => []);
  const doCliente = trabalhos.filter((t) => !c.cliente_id || t.cliente_id === c.cliente_id);
  const lista = doCliente.length ? doCliente : trabalhos;
  dialogo({
    titulo: `Subir criativos: ${c.cliente_nome || c.nome}`,
    corpo: `<p class="sub" style="margin-top:0">O gestor escolhe o conjunto (ou o que você indicar), escreve o texto principal, o título e o CTA de cada peça e monta a proposta. Nada sobe antes de você aprovar.</p>
      <div class="campos">
        ${campo({ nome: "trabalho_id", rotulo: "Peças de um trabalho da HAIZEN", tipo: "select", largo: true,
          opcoes: [["", lista.length ? "Escolha um trabalho…" : "Nenhum trabalho com peças prontas"], ...lista.map((t) => [t.id, `${t.titulo} · ${t.cliente || "sem cliente"} (${t.status === "aprovado" ? "aprovado" : "para aprovar"})`])] })}
        <div class="largo"><span class="rotulo-anexos">Ou envie as peças (PNG, JPG, MP4)</span><div id="sc-anexos" class="anexos-caixa"></div></div>
        ${campo({ nome: "pedido", rotulo: "Onde e como subir (opcional)", tipo: "textarea", largo: true, ajuda: "Ex.: no conjunto Remarketing da campanha Black Friday, levando para o WhatsApp" })}
      </div>`,
    aoAbrir: (corpo) => { sel = seletorAnexos($("#sc-anexos", corpo), corpo); },
    acoes: [{ texto: "Cancelar", acao: () => {} },
      { texto: "Preparar proposta", classe: "primario", acao: async (v) => {
        const anexos = exigirAnexosProntos(sel);
        if (!v.trabalho_id && !anexos.length) throw new Error("Escolha um trabalho ou envie as peças.");
        await api("POST", "trafego/criativos", { conta_id: c.id, pedido: v.pedido, trabalho_id: +v.trabalho_id || 0, anexos });
        avisar("O gestor está preparando as legendas e o conjunto"); recarregar();
      } }],
  });
}

function metasConta(c, recarregar) {
  dialogo({
    titulo: `Metas: ${c.nome}`,
    corpo: `<p class="sub" style="margin-top:0">Com metas o gestor sabe o que é bom para esta conta. Sem elas, ele compara com a média dos últimos 30 dias.</p>
      <div class="campos">
        ${campo({ nome: "cliente_id", rotulo: "Cliente", tipo: "select", opcoes: [["", "Sem cliente"], ...OPCOES.clientes.map((x) => [x.id, x.nome])], valor: c.cliente_id ?? "", largo: true })}
        ${campo({ nome: "objetivo", rotulo: "Objetivo principal", valor: c.objetivo || "", largo: true, ajuda: "Ex.: vendas no site, mensagens no WhatsApp, leads, seguidores" })}
        ${campo({ nome: "meta_cpa", rotulo: "Custo por resultado alvo (R$)", tipo: "dinheiro", valor: c.meta_cpa ? String(c.meta_cpa).replace(".", ",") : "" })}
        ${campo({ nome: "meta_roas", rotulo: "ROAS alvo", valor: c.meta_roas ? String(c.meta_roas).replace(".", ",") : "" })}
        ${campo({ nome: "verba_mensal", rotulo: "Verba do mês (R$)", tipo: "dinheiro", valor: c.verba_mensal ? String(c.verba_mensal).replace(".", ",") : "" })}
        ${campo({ nome: "notas", rotulo: "Observações para o gestor", tipo: "textarea", valor: c.notas || "", largo: true })}
      </div>`,
    acoes: [{ texto: "Cancelar", acao: () => {} },
      { texto: "Salvar", classe: "primario", enviar: true, acao: async (v) => { await api("PATCH", `trafego/contas/${encodeURIComponent(c.id)}`, v); avisar("Metas salvas"); recarregar(); } }],
  });
}

function configTrafego(cfg, recarregar, envio) {
  dialogo({
    titulo: "Tráfego: configurações",
    corpo: `<div class="campos">
        ${campo({ nome: "horario", rotulo: "Horário da análise diária", tipo: "time", valor: cfg.horario })}
        <div></div>
        ${campo({ nome: "whatsapp_ativo", rotulo: "Mandar o resumo no meu WhatsApp depois da análise", tipo: "checkbox", valor: cfg.whatsapp_ativo, largo: true })}
        ${campo({ nome: "whatsapp_contato", rotulo: "Para qual conversa (o seu número ou a conversa \"Você\", igual ao WhatsApp)", valor: cfg.whatsapp_contato, largo: true })}
        ${campo({ nome: "meta_token", rotulo: "Token do Meta Ads para subir imagens e vídeos (vazio = manter)", tipo: "password", largo: true,
          ajuda: envio?.pronto ? "Envio de arquivos pronto." : (envio?.aviso || "") })}
      </div>
      <details class="traf-detalhes"><summary>Como gerar o token (uma vez, não vence, serve também para a aba Social)</summary>${META_PASSOS_TOKEN}</details>
      <p class="sub">O resumo vai só para essa conversa. O Atlas nunca manda nada para clientes sem você confirmar.</p>`,
    acoes: [{ texto: "Cancelar", acao: () => {} },
      { texto: "Salvar", classe: "primario", enviar: true, acao: async (v) => {
        if (v.whatsapp_ativo && !v.whatsapp_contato.trim()) throw new Error("Diga para qual conversa mandar o resumo.");
        await api("POST", "trafego/config", v); avisar("Configurações salvas"); recarregar();
      } }],
  });
}

ROTAS.trafego = async (param) => {
  if (param) return paginaIndicadores("meta", decodeURIComponent(param));
  main.innerHTML = `
    <div class="topo"><div><h1>Tráfego</h1><p class="sub" id="traf-sub">Meta Ads: análise diária e otimizações com a sua aprovação.</p></div>
      <div class="traf-topo-botoes"><button class="botao" id="traf-config">Configurar</button><button class="botao primario" id="traf-analisar">Analisar agora</button></div></div>
    <div id="traf-corpo"><p class="vazio">Carregando…</p></div>`;
  let dados = null;
  let timer = null;
  const corpo = $("#traf-corpo");
  const desenhar = async () => {
    if (!document.body.contains(corpo)) { clearInterval(timer); return; }
    dados = await api("GET", "trafego");
    const { config: cfg, estado, contas, analises, acoes, historico } = dados;
    $("#traf-sub").textContent = `Meta Ads: análise todo dia às ${cfg.horario}${cfg.whatsapp_ativo ? ", resumo no seu WhatsApp" : ""}. Nada muda nas campanhas sem a sua aprovação.`;
    const fazendo = estado.fazendo ? `<div class="traf-faixa"><span class="traf-girando" aria-hidden="true"></span>${esc({ analisando: "Analisando as contas", conectando: "Conectando ao Meta Ads", "preparando os criativos": "Preparando os criativos (conjunto e legendas)" }[estado.fazendo] || estado.fazendo)}${estado.progresso ? ` (${esc(estado.progresso)})` : ""}… pode levar alguns minutos por conta.</div>` : "";
    const erro = !estado.fazendo && estado.erro ? `<div class="traf-faixa erro">${esc(estado.erro)}</div>` : "";
    const aviso = cfg.aviso_conexao ? `<div class="traf-faixa erro">${esc(cfg.aviso_conexao)} <button class="botao" data-traf-token>Configurar o token</button> <button class="botao" data-conectar>Conferir de novo</button></div>` : "";
    if (!dados.conectado) {
      corpo.innerHTML = `${fazendo}${erro}<section class="bloco traf-conectar"><h2>Conectar ao Meta Ads</h2>
        <p>O Atlas fala com o Meta Ads pelo token do usuário do sistema do seu Gerenciador de Negócios, que não vence. Uma vez só:</p>
        <ol><li>Clique em <strong>Configurar o token</strong> e siga o guia (usuário do sistema → Gerar token com validade Nunca).</li>
          <li>Volte aqui e clique em <strong>Buscar minhas contas</strong>.</li></ol>
        <div class="traf-botoes"><button class="botao" data-traf-token>Configurar o token</button>
        <button class="botao primario" data-conectar ${estado.fazendo ? "disabled" : ""}>Buscar minhas contas</button></div></section>`;
    } else {
      const ordem = { critico: 0, atencao: 1, erro: 2, bem: 3 };
      const lista = [...contas].sort((a, b) => (b.ativo - a.ativo) || ((ordem[analises[a.id]?.situacao] ?? 4) - (ordem[analises[b.id]?.situacao] ?? 4)));
      const precisaEnvio = !dados.envio?.pronto && acoes.some((a) => a.tipo === "subir_criativo" || (a.detalhes?.pecas || []).length);
      const avisoEnvio = precisaEnvio ? `<div class="traf-faixa erro">Para o Atlas subir as imagens e vídeos no Meta, cadastre o token do Meta Ads. ${esc(dados.envio?.aviso || "")} <button class="botao" data-traf-token>Configurar</button></div>` : "";
      corpo.innerHTML = `${fazendo}${erro}${aviso}${avisoEnvio}
        <section class="traf-secao"><h2>Esperando sua aprovação ${acoes.length ? `<span class="selo">${acoes.length}</span>` : ""}</h2>
          ${acoes.length ? `<div class="traf-acoes">${acoes.map(cartaoAcao).join("")}</div>` : '<p class="vazio">Nenhuma otimização pendente.</p>'}</section>
        <section class="traf-secao"><div class="bloco-topo"><h2>Contas</h2><button class="botao" data-conectar ${estado.fazendo ? "disabled" : ""}>Atualizar lista de contas</button></div>
          ${lista.length ? porBM(lista).map(([bm, cs], _, todos) => `${todos.length > 1 ? `<h3 class="ind-bm">${esc(bm)} <span class="sub">${cs.length} ${cs.length === 1 ? "conta" : "contas"}</span></h3>` : ""}<div class="traf-contas">${cs.map((c) => cartaoConta(c, analises[c.id])).join("")}</div>`).join("") : '<p class="vazio">Nenhuma conta encontrada. Confira se marcou as contas no login do Facebook.</p>'}</section>
        ${historico.length ? `<section class="traf-secao"><h2>Decidido recentemente</h2><ul class="lista bloco">${historico.map((a) => `<li><span>${esc(TRAF_TIPOS[a.tipo] || a.tipo)}: ${esc(a.alvo_nome || "—")} <span class="sub">(${esc(a.conta_nome || a.conta_id)})</span></span><span class="meta">${esc({ aplicada: "aplicada", rejeitada: "rejeitada", anotada: "anotada" }[a.status] || a.status)}</span></li>`).join("")}</ul></section>` : ""}`;
    }
    $$("[data-conectar]", corpo).forEach((b) => b.addEventListener("click", async () => {
      try { await api("POST", "trafego/conectar", {}); avisar("Conferindo a conexão com o Meta…"); desenhar(); } catch (e) { avisar(e.message); }
    }));
    $$("[data-aprovar]", corpo).forEach((b) => b.addEventListener("click", async () => {
      const ativar = !!b.dataset.ativar;
      if (ativar && !(await confirmarAcao("Criar e já ativar? Os anúncios começam a gastar verba assim que a Meta aprovar.", "Criar e ativar"))) return;
      b.disabled = true;
      const nota = $(`[data-nota="${b.dataset.aprovar}"]`, corpo)?.value || "";
      try { const r = await api("POST", `trafego/acoes/${b.dataset.aprovar}/aprovar`, { ativar, nota }); avisar(r.status === "aplicando" ? "Aprovada: aplicando no Meta" : r.resultado || "Feito"); desenhar(); } catch (e) { avisar(e.message); b.disabled = false; }
    }));
    $$("[data-diagnostico]", corpo).forEach((b) => b.addEventListener("click", async () => diagnosticoConta(await api("GET", `trafego/analises/${b.dataset.diagnostico}`))));
    $$("[data-subir]", corpo).forEach((b) => b.addEventListener("click", () => subirCriativos(dados.contas.find((c) => c.id === b.dataset.subir), desenhar)));
    hidratarPecas(corpo);
    $$("[data-rejeitar]", corpo).forEach((b) => b.addEventListener("click", async () => {
      try { await api("POST", `trafego/acoes/${b.dataset.rejeitar}/rejeitar`, {}); avisar("Rejeitada"); desenhar(); } catch (e) { avisar(e.message); }
    }));
    $$("[data-ativo]", corpo).forEach((cx) => cx.addEventListener("change", async () => {
      try { await api("PATCH", `trafego/contas/${encodeURIComponent(cx.dataset.ativo)}`, { ativo: cx.checked }); desenhar(); } catch (e) { avisar(e.message); }
    }));
    $$("[data-metas]", corpo).forEach((b) => b.addEventListener("click", () => metasConta(dados.contas.find((c) => c.id === b.dataset.metas), desenhar)));
    $$("[data-analisar]", corpo).forEach((b) => b.addEventListener("click", async () => {
      try { await api("POST", "trafego/analisar", { contas: [b.dataset.analisar] }); avisar("Análise começou"); desenhar(); } catch (e) { avisar(e.message); }
    }));
    $$("[data-relatorio]", corpo).forEach((b) => b.addEventListener("click", async () => {
      const an = await api("GET", `trafego/analises/${b.dataset.relatorio}`);
      dialogo({ titulo: `Relatório de ${an.dia.split("-").reverse().join("/")}`, corpo: `<div class="md traf-relatorio">${mdSimples(an.relatorio || an.resumo)}</div>`, acoes: [{ texto: "Fechar", classe: "primario", acao: () => {} }] });
    }));
    $("#traf-analisar").disabled = !!estado.fazendo || !dados.conectado;
  };
  $("#traf-analisar").addEventListener("click", async () => {
    try { await api("POST", "trafego/analisar", {}); avisar("Análise começou"); desenhar(); } catch (e) { avisar(e.message); }
  });
  $("#traf-config").addEventListener("click", () => dados && configTrafego(dados.config, desenhar, dados.envio));
  corpo.addEventListener("click", (e) => { if (e.target.closest("[data-traf-token]") && dados) configTrafego(dados.config, desenhar, dados.envio); });
  await desenhar();
  timer = setInterval(() => {
    if (document.hidden || $("#dialogo").open) return;
    if ($$("[data-nota]").some((t) => t.value.trim() || t === document.activeElement)) return;   // não apaga o que você digita
    if (dados?.estado?.fazendo || dados?.acoes?.some((a) => a.status === "aplicando")) desenhar().catch(() => {});
  }, 8000);
};

// ── E-commerce: lojas Shopify/Tray dos clientes ────────────────────────────
const EC_PLAT = { shopify: "Shopify", tray: "Tray" };

function ecDetalhes(a) {
  const d = a.detalhes || {};
  const prod = d.produto_id ? `<span class="sub">${d.produto_nome ? esc(d.produto_nome) : `produto ${esc(String(d.produto_id).split("/").pop())}`}</span>` : "";
  const val = d.tipo === "valor" ? moeda(d.valor) : d.valor ? `${numBR(d.valor, 1).replace(",0", "")}%` : "";
  const periodo = d.inicio || d.fim ? ` · ${d.inicio ? dataBr(d.inicio) : "hoje"} até ${d.fim ? dataBr(d.fim) : "sem fim"}` : "";
  switch (a.tipo) {
    case "cupom": return `<p class="ec-mudanca"><strong>${esc(d.codigo)}</strong> · ${val} de desconto${periodo}${d.minimo ? ` · mínimo ${moeda(d.minimo)}` : ""}${d.produtos?.length ? ` · ${d.produtos.length} produto(s)` : " · loja toda"}${d.frete_gratis ? " · frete grátis" : ""}${d.uma_vez_por_cliente ? " · 1 uso por cliente" : ""}</p>`;
    case "desconto_automatico": return `<p class="ec-mudanca">${val} automático${periodo}${d.minimo ? ` · acima de ${moeda(d.minimo)}` : ""}</p>`;
    case "preco_promocional": return `<p class="ec-mudanca">Por <strong>${moeda(d.preco_promocional)}</strong>${periodo} ${prod}</p>`;
    case "preco": return `<p class="ec-mudanca">Novo preço <strong>${moeda(d.preco_novo)}</strong> ${prod}</p>`;
    case "descricao_seo": return `<details class="traf-detalhes"><summary>Ver o texto novo</summary>${d.seo_titulo ? `<p><strong>Título SEO:</strong> ${esc(d.seo_titulo)}</p>` : ""}${d.seo_descricao ? `<p><strong>Meta descrição:</strong> ${esc(d.seo_descricao)}</p>` : ""}${d.descricao_html ? `<div class="ec-html">${esc(d.descricao_html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim())}</div>` : ""}</details>`;
    case "pausar_produto": case "ativar_produto": return `<p class="ec-mudanca">${prod}</p>`;
    case "desativar_cupom": return `<p class="ec-mudanca">Cupom ${esc(String(d.cupom_id).split("/").pop())}</p>`;
    default: return "";
  }
}

function ecCartaoAcao(a) {
  const st = { proposta: "", erro: `<p class="traf-estado erro">Não aplicou: ${esc(a.resultado)}</p>` }[a.status] ?? "";
  const editavel = ["cupom", "desconto_automatico", "preco_promocional", "preco", "descricao_seo"].includes(a.tipo);
  return `<article class="traf-acao">
    <div class="traf-acao-topo"><span class="traf-tipo">${esc(a.tipo_nome)}</span><span class="sub">${esc(a.loja_nome)} · ${esc(EC_PLAT[a.plataforma] || "")}${a.origem !== "analise" ? " · pedido seu" : ""}</span></div>
    <p class="traf-alvo">${esc(a.titulo)}</p>
    ${ecDetalhes(a)}
    ${a.motivo ? `<p class="traf-motivo">${esc(a.motivo)}</p>` : ""}
    ${a.impacto ? `<p class="sub traf-impacto">Esperado: ${esc(a.impacto)}</p>` : ""}
    ${st}
    <div class="traf-botoes"><button class="botao" data-ec-rejeitar="${a.id}">${a.tipo === "alerta" ? "Dispensar" : "Rejeitar"}</button>
      ${editavel ? `<button class="botao" data-ec-ajustar="${a.id}">Ajustar</button>` : ""}
      <button class="botao primario" data-ec-aprovar="${a.id}">${a.tipo === "alerta" ? "Ciente" : a.status === "erro" ? "Tentar de novo" : "Aprovar e aplicar"}</button></div></article>`;
}

function ecVar(v) {
  if (v === null || v === undefined) return "";
  return `<em class="ec-var ${v >= 0 ? "sobe" : "desce"}">${v > 0 ? "+" : ""}${numBR(v)}%</em>`;
}

function ecCartaoLoja(l) {
  const m = l.metricas;
  const kpi = (rot, val, extra = "") => `<div class="traf-kpi"><span>${rot}</span><strong>${val}</strong>${extra}</div>`;
  const maxDia = m ? Math.max(1, ...m.por_dia.map((d) => d.faturamento)) : 1;
  const barras = m ? `<div class="ec-barras" title="Faturamento por dia, últimos 30 dias">${m.por_dia.map((d) => `<span style="height:${Math.max(2, Math.round(d.faturamento / maxDia * 100))}%" title="${dataBr(d.dia)}: ${moeda(d.faturamento)} (${d.pedidos} pedidos)"></span>`).join("")}</div>` : "";
  const an = l.analise;
  return `<article class="traf-conta${l.ativo ? "" : " inativa"}">
    <div class="traf-conta-topo"><div><h3>${esc(l.nome)}</h3>
      <p class="sub">${esc(EC_PLAT[l.plataforma])} · ${esc(l.cliente_nome || "sem cliente")}${an ? ` · análise de ${new Date(an.criado_em * 1000).toLocaleDateString("pt-BR")}` : ""}${an && an.saude != null ? ` · saúde ${an.saude}/100` : ""}</p></div>
      <label class="caixa traf-ativo"><input type="checkbox" data-ec-ativo="${esc(l.id)}"${l.ativo ? " checked" : ""}> Análise diária</label></div>
    ${l.erro ? `<p class="traf-estado erro">${esc(l.erro)}</p>` : ""}
    ${!l.conectado_em ? '<p class="sub">Não conectada: clique em Reconectar.</p>' : ""}
    ${m ? `<div class="traf-kpis">
      ${kpi("Ontem", moeda(m.ontem.faturamento), `<small>${m.ontem.pedidos} pedido(s)</small>`)}
      ${kpi("7 dias", moeda(m.ult7.faturamento), ecVar(m.var7.faturamento))}
      ${kpi("30 dias", moeda(m.ult30.faturamento), ecVar(m.var30.faturamento))}
      ${kpi("Pedidos 30d", numBR(m.ult30.pedidos), ecVar(m.var30.pedidos))}
      ${kpi("Ticket médio", moeda(m.ult30.ticket), ecVar(m.var30.ticket))}
      ${m.visitas?.conversao != null ? kpi("Conversão", `${numBR(m.visitas.conversao, 2)}%`, `<small>${numBR(m.visitas.sessoes)} sessões</small>`) : kpi("Parados", numBR(m.parados_total), "<small>sem venda 30d</small>")}
    </div>${barras}` : ""}
    ${an?.resumo ? `<p class="traf-resumo">${esc(an.resumo)}</p>` : ""}
    ${an?.alertas?.length ? `<ul class="traf-alertas">${an.alertas.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
    ${m?.top?.length ? `<details class="traf-detalhes"><summary>Mais vendidos e estoque</summary>
      <table class="ec-tabela"><tr><th>Produto</th><th>Vendidos 30d</th><th>Receita</th><th>Estoque</th></tr>
      ${m.top.slice(0, 8).map((p) => `<tr><td>${esc(p.nome)}</td><td>${numBR(p.qtd30)}</td><td>${moeda(p.receita30)}</td><td>${p.estoque ?? "—"}</td></tr>`).join("")}</table>
      ${m.estoque_baixo?.length ? `<p class="sub">Acabando: ${m.estoque_baixo.map((e) => `${esc(e.nome)} (~${numBR(e.dias_de_estoque)} dias)`).join(", ")}</p>` : ""}</details>` : ""}
    ${l.historico?.length ? `<details class="traf-detalhes"><summary>Aplicado recentemente</summary><ul class="ec-hist">${l.historico.map((a) => `<li><span class="traf-tipo">${esc(a.tipo_nome)}</span> ${esc(a.titulo)} <span class="sub">${esc(a.resultado)}</span></li>`).join("")}</ul></details>` : ""}
    <div class="traf-botoes"><button class="botao" data-ec-remover="${esc(l.id)}">Remover</button><button class="botao" data-ec-editar="${esc(l.id)}">Cliente e objetivo</button>
      <button class="botao" data-ec-reconectar="${esc(l.id)}">Reconectar</button><button class="botao" data-ec-pedir="${esc(l.id)}">Pedir mudança</button>
      <button class="botao primario" data-ec-analisar="${esc(l.id)}">Analisar agora</button></div></article>`;
}

async function ecConectar(dados, recarregar, existente) {
  const clientes = await api("GET", "clientes").catch(() => []);
  const opcoesCli = [["", "—"], ...clientes.map((c) => [c.id, c.nome])];
  const plat = existente?.plataforma || "shopify";
  dialogo({
    titulo: existente ? `Reconectar ${existente.nome}` : "Conectar loja",
    corpo: `<div class="campos">
      ${campo({ nome: "plataforma", rotulo: "Plataforma", tipo: "select", valor: plat, opcoes: [["shopify", "Shopify"], ["tray", "Tray"]] })}
      ${campo({ nome: "nome", rotulo: "Nome da loja", valor: existente?.nome || "" })}
      ${campo({ nome: "cliente_id", rotulo: "Cliente", tipo: "select", valor: existente?.cliente_id || "", opcoes: opcoesCli })}
      <div class="largo ec-so shopify">
        ${campo({ nome: "dominio_shopify", rotulo: "Endereço .myshopify.com", valor: existente?.plataforma === "shopify" ? existente.dominio : "", largo: true, ajuda: "Ex.: minhaloja.myshopify.com (em Configurações → Domínios)" })}
        ${campo({ nome: "token", rotulo: "Token do app (shpat_…)", largo: true, ajuda: "Ou preencha Client ID e Client secret abaixo (app do Dev Dashboard)" })}
        ${campo({ nome: "client_id", rotulo: "Client ID" })}${campo({ nome: "client_secret", rotulo: "Client secret" })}
        <p class="sub">Na Shopify do cliente: Configurações → Apps → Desenvolver apps (ou Dev Dashboard) → criar app com as permissões
          read/write_products, read_orders, read/write_discounts, read_reports e read_inventory → instalar e copiar o token.</p></div>
      <div class="largo ec-so tray">
        ${campo({ nome: "dominio_tray", rotulo: "Endereço da API da loja", valor: existente?.plataforma === "tray" ? existente.dominio : "", largo: true, ajuda: "Aparece em Meus aplicativos junto do code (ex.: https://www.loja.com.br/web_api)" })}
        ${campo({ nome: "code", rotulo: "Code (Meus aplicativos → app HAIZEN)", largo: true })}
        ${dados.tray_app ? "" : '<p class="traf-estado erro">Antes, cadastre as chaves do app da HAIZEN na Tray em Configurar.</p>'}</div>
      ${campo({ nome: "objetivo", rotulo: "Objetivo e observações (vai para a análise)", tipo: "textarea", valor: existente?.objetivo || "", largo: true })}
    </div><p class="sub">Os acessos ficam criptografados só neste computador.</p>`,
    aoAbrir: () => {
      const sel = $("#dialogo [name=plataforma]");
      const trocar = () => $$("#dialogo .ec-so").forEach((el) => { el.hidden = !el.classList.contains(sel.value); });
      sel.addEventListener("change", trocar); trocar();
      if (existente) sel.disabled = true;
    },
    acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Conectar e testar", classe: "primario", enviar: true, acao: async (v) => {
      v.plataforma = existente?.plataforma || v.plataforma;
      v.dominio = v.plataforma === "shopify" ? v.dominio_shopify : v.dominio_tray;
      if (existente) v.id = existente.id;
      const l = await api("POST", "ecommerce/lojas", v);
      avisar(`${l.nome} conectada`); recarregar();
    } }],
  });
}

function ecAjustar(a, recarregar) {
  const d = a.detalhes || {};
  const camposPor = {
    cupom: [["codigo", "Código", "text"], ["valor", "Valor", "number"], ["tipo", "Tipo", "select", [["percentual", "%"], ["valor", "R$"]]], ["inicio", "Início", "date"], ["fim", "Fim", "date"], ["minimo", "Pedido mínimo (R$)", "number"], ["limite_usos", "Limite de usos (0 = sem)", "number"]],
    desconto_automatico: [["titulo", "Título", "text"], ["valor", "Valor", "number"], ["tipo", "Tipo", "select", [["percentual", "%"], ["valor", "R$"]]], ["inicio", "Início", "date"], ["fim", "Fim", "date"], ["minimo", "Pedido mínimo (R$)", "number"]],
    preco_promocional: [["preco_promocional", "Preço promocional (R$)", "number"], ["inicio", "Início", "date"], ["fim", "Fim", "date"]],
    preco: [["preco_novo", "Preço novo (R$)", "number"]],
    descricao_seo: [["seo_titulo", "Título SEO", "text"], ["seo_descricao", "Meta descrição", "textarea"], ["descricao_html", "Descrição (HTML)", "textarea"]],
  }[a.tipo] || [];
  dialogo({
    titulo: `Ajustar · ${a.titulo}`,
    corpo: `<div class="campos">${camposPor.map(([n, r, t, ops]) => campo({ nome: n, rotulo: r, tipo: t, valor: d[n] ?? "", opcoes: ops, largo: t === "textarea" || a.tipo === "descricao_seo" })).join("")}</div>
      <p class="sub">Salvar e aplicar já muda a loja.</p>`,
    acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Salvar e aplicar", classe: "primario", enviar: true, acao: async (v) => {
      const novo = { ...d };
      for (const [n, , t] of camposPor) novo[n] = t === "number" ? (v[n] === "" ? 0 : +v[n]) : v[n];
      delete novo._aplicado;
      const r = await api("POST", `ecommerce/acoes/${a.id}/aprovar`, { detalhes: novo });
      if (r.status === "erro") throw new Error(`Não aplicou: ${r.resultado}`);
      avisar(r.resultado || "Aplicado"); recarregar();
    } }],
  });
}

function ecPedir(l, recarregar) {
  dialogo({
    titulo: `Pedir mudança · ${l.nome}`,
    corpo: `<p>Escreva o que quer (ex.: "cupom BLACK15 de 15% na loja toda de 20 a 30/11", "promoção do Tênis X por R$ 199 até domingo").
      O Atlas monta a proposta e ela aparece aqui para você aprovar.</p>
      <div class="campos">${campo({ nome: "pedido", rotulo: "Pedido", tipo: "textarea", largo: true, obrig: true })}</div>`,
    acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Mandar para o Atlas", classe: "primario", enviar: true, acao: async (v) => {
      avisar("O Atlas está montando a proposta…");
      await api("POST", "jarvis/mensagem", { texto: `Na loja "${l.nome}" (id ${l.id}): ${v.pedido}. Monte a proposta com ecommerce_propor e NÃO aplique: ela fica na tela E-commerce para eu aprovar.` });
      avisar("Proposta pronta: confira em Esperando sua aprovação"); recarregar();
    } }],
  });
}

ROTAS.ecommerce = async () => {
  main.innerHTML = `
    <div class="topo"><div><h1>E-commerce</h1><p class="sub" id="ec-sub">Lojas dos clientes: análise diária e mudanças com a sua aprovação.</p></div>
      <div class="traf-topo-botoes"><button class="botao" id="ec-config">Configurar</button><button class="botao" id="ec-conectar">Conectar loja</button><button class="botao primario" id="ec-analisar">Analisar todas</button></div></div>
    <div id="ec-corpo"><p class="vazio">Carregando…</p></div>`;
  let dados = null;
  let timer = null;
  const corpo = $("#ec-corpo");
  const desenhar = async () => {
    if (!document.body.contains(corpo)) { clearInterval(timer); return; }
    dados = await api("GET", "ecommerce");
    const { lojas, estado, config: cfg } = dados;
    $("#ec-sub").textContent = `Shopify e Tray: análise todo dia às ${cfg.horario}. Nada muda nas lojas sem a sua aprovação.`;
    const propostas = lojas.flatMap((l) => l.propostas);
    const fazendo = estado.fazendo ? `<div class="traf-faixa"><span class="traf-girando" aria-hidden="true"></span>Analisando ${esc(estado.fazendo)}… leva 1 a 3 minutos por loja.</div>` : "";
    const erro = !estado.fazendo && estado.erro ? `<div class="traf-faixa erro">${esc(estado.erro)}</div>` : "";
    corpo.innerHTML = lojas.length ? `${fazendo}${erro}
      <section class="traf-secao"><h2>Esperando sua aprovação ${propostas.length ? `<span class="selo">${propostas.length}</span>` : ""}</h2>
        ${propostas.length ? `<div class="traf-acoes">${propostas.map(ecCartaoAcao).join("")}</div>` : '<p class="vazio">Nenhuma mudança pendente.</p>'}</section>
      <section class="traf-secao"><h2>Lojas</h2><div class="traf-contas">${lojas.map(ecCartaoLoja).join("")}</div></section>`
      : `${erro}<section class="bloco traf-conectar"><h2>Conectar a primeira loja</h2>
        <p><strong>Shopify:</strong> na loja do cliente, crie um app próprio com as permissões de produtos, pedidos, descontos e relatórios, instale e copie o token. Funciona na hora.</p>
        <p><strong>Tray:</strong> a HAIZEN precisa ser parceira Tray (cadastro gratuito em partners.tray.com.br) para ter as chaves do app. Depois, cada cliente instala o app da HAIZEN em Meus aplicativos e você cola o code aqui.</p>
        <button class="botao primario" id="ec-primeira">Conectar loja</button></section>`;
    $("#ec-primeira")?.addEventListener("click", () => ecConectar(dados, desenhar));
    $$("[data-ec-aprovar]", corpo).forEach((b) => b.addEventListener("click", async () => {
      const a = propostas.find((x) => String(x.id) === b.dataset.ecAprovar);
      if (a.tipo !== "alerta" && !(await confirmarAcao(`Aplicar na loja ${a.loja_nome}: ${a.titulo}?`, "Aplicar"))) return;
      b.disabled = true;
      try { const r = await api("POST", `ecommerce/acoes/${a.id}/aprovar`, {}); avisar(r.status === "erro" ? `Não aplicou: ${r.resultado}` : r.resultado || "Aplicado"); } catch (e) { avisar(e.message); } desenhar();
    }));
    $$("[data-ec-rejeitar]", corpo).forEach((b) => b.addEventListener("click", async () => {
      try { await api("POST", `ecommerce/acoes/${b.dataset.ecRejeitar}/rejeitar`, {}); } catch (e) { avisar(e.message); } desenhar();
    }));
    $$("[data-ec-ajustar]", corpo).forEach((b) => b.addEventListener("click", () => ecAjustar(propostas.find((x) => String(x.id) === b.dataset.ecAjustar), desenhar)));
    $$("[data-ec-analisar]", corpo).forEach((b) => b.addEventListener("click", async () => {
      try { const r = await api("POST", `ecommerce/lojas/${encodeURIComponent(b.dataset.ecAnalisar)}/analisar`, {}); avisar(r.ok ? "Análise começou" : "Já tem uma análise rodando: espere terminar"); setTimeout(desenhar, 800); } catch (e) { avisar(e.message); }
    }));
    $$("[data-ec-reconectar]", corpo).forEach((b) => b.addEventListener("click", () => ecConectar(dados, desenhar, lojas.find((l) => l.id === b.dataset.ecReconectar))));
    $$("[data-ec-pedir]", corpo).forEach((b) => b.addEventListener("click", () => ecPedir(lojas.find((l) => l.id === b.dataset.ecPedir), desenhar)));
    $$("[data-ec-ativo]", corpo).forEach((cx) => cx.addEventListener("change", async () => {
      try { await api("POST", `ecommerce/lojas/${encodeURIComponent(cx.dataset.ecAtivo)}`, { ativo: cx.checked }); desenhar(); } catch (e) { avisar(e.message); }
    }));
    $$("[data-ec-remover]", corpo).forEach((b) => b.addEventListener("click", async () => {
      if (!(await confirmarAcao("Remover esta loja do Atlas? O acesso guardado é apagado (a loja em si não muda).", "Remover"))) return;
      try { await api("DELETE", `ecommerce/lojas/${encodeURIComponent(b.dataset.ecRemover)}`); desenhar(); } catch (e) { avisar(e.message); }
    }));
    $$("[data-ec-editar]", corpo).forEach((b) => b.addEventListener("click", async () => {
      const l = lojas.find((x) => x.id === b.dataset.ecEditar);
      const clientes = await api("GET", "clientes").catch(() => []);
      dialogo({ titulo: l.nome, corpo: `<div class="campos">${campo({ nome: "nome", rotulo: "Nome", valor: l.nome })}
          ${campo({ nome: "cliente_id", rotulo: "Cliente", tipo: "select", valor: l.cliente_id || "", opcoes: [["", "—"], ...clientes.map((c) => [c.id, c.nome])] })}
          ${campo({ nome: "objetivo", rotulo: "Objetivo e observações (margem mínima, produtos que não podem ter desconto, datas)", tipo: "textarea", valor: l.objetivo, largo: true })}</div>`,
        acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Salvar", classe: "primario", enviar: true, acao: async (v) => { await api("POST", `ecommerce/lojas/${encodeURIComponent(l.id)}`, v); desenhar(); } }] });
    }));
    $("#ec-analisar").disabled = !!estado.fazendo || !lojas.length;
  };
  $("#ec-analisar").addEventListener("click", async () => {
    try { const r = await api("POST", "ecommerce/analisar", {}); avisar(r.ok ? "Análise começou" : "Já tem uma análise rodando: espere terminar"); setTimeout(desenhar, 800); } catch (e) { avisar(e.message); }
  });
  $("#ec-conectar").addEventListener("click", () => dados && ecConectar(dados, desenhar));
  $("#ec-config").addEventListener("click", () => dados && dialogo({
    titulo: "E-commerce",
    corpo: `<div class="campos">${campo({ nome: "agenda_ativa", rotulo: "Análise diária", tipo: "checkbox", valor: dados.config.agenda_ativa })}
      ${campo({ nome: "horario", rotulo: "Horário", tipo: "time", valor: dados.config.horario })}
      <p class="largo sub">App da HAIZEN na Tray (Tray Partners → seu aplicativo). ${dados.tray_app ? "Já cadastrado: preencha só para trocar." : "Ainda não cadastrado."}</p>
      ${campo({ nome: "tray_consumer_key", rotulo: "Consumer key" })}${campo({ nome: "tray_consumer_secret", rotulo: "Consumer secret" })}</div>`,
    acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Salvar", classe: "primario", enviar: true, acao: async (v) => { await api("POST", "ecommerce/config", v); avisar("Salvo"); desenhar(); } }],
  }));
  await desenhar();
  timer = setInterval(() => {
    if (document.hidden || $("#dialogo").open) return;
    if (dados?.estado?.fazendo) desenhar().catch(() => {});
  }, 8000);
};

// ── Pedir ao Atlas em cada ferramenta ─────────────────────────────────────
const CHAT_TELAS = {
  googleads: { nome: "Google Ads", dica: "Ex.: “Cria uma campanha de pesquisa para a Loja X em São Paulo, R$ 50/dia, para a página…”",
    contexto: "Google Ads dos clientes. Veja contas e campanhas com googleads_painel. Ajuste em proposta existente: googleads_editar (não crie outra). Para criar campanha (pesquisa, YouTube/Demand Gen com vídeo ou imagem, Display) ou mudar algo, monte a proposta com googleads_propor; confira vídeos/imagens anexados com midia_info; pergunte o que faltar (conta, link da página, verba, cidades, oferta, logo). NÃO aprove: eu aprovo na tela Google Ads." },
  trafego: { nome: "Tráfego (Meta Ads)", dica: "Ex.: “Monta uma campanha de mensagens para a Clínica X com os criativos aprovados”",
    contexto: "Meta Ads dos clientes. Use trafego_painel, trafego_relatorio, trafego_analisar, trafego_propor (inclusive estrutura de campanha nova) e trafego_subir_criativos. Se eu pedir ajuste numa proposta que já existe, use trafego_editar nela (não crie outra). Peças anexadas: passe o id do [anexo:ID]; o Atlas envia as imagens/vídeos para a conta na hora de aplicar. NÃO aprove: eu aprovo na tela Tráfego." },
  ecommerce: { nome: "E-commerce", dica: "Ex.: “Cupom BLACK15 de 15% na loja X até domingo”",
    contexto: "Lojas Shopify/Tray dos clientes. Use ecommerce_painel, ecommerce_produtos e ecommerce_propor. NÃO aprove: eu aprovo na tela E-commerce." },
  social: { nome: "Social", dica: "Ex.: “Cria um carrossel sobre os 3 erros de marca para quinta”",
    contexto: "Instagram da HAIZEN. Use social_painel, social_novo_post, social_analisar, social_raio_x. Não publique sem eu pedir." },
  financeiro: { nome: "Financeiro", dica: "Ex.: “Quanto falta receber este mês?”", contexto: "Financeiro da HAIZEN (receitas, despesas). Use painel, listar e registrar." },
  clientes: { nome: "Clientes", dica: "Ex.: “Resume a ficha do cliente X”", contexto: "Clientes da HAIZEN. Use ficha_cliente, listar, registrar." },
};

function chatDaTela(tela) {
  const def = CHAT_TELAS[tela];
  let doca = $("#doca-chat");
  if (!def || PONTE) { doca?.remove(); return; }
  if (doca?.dataset.tela === tela) return;
  doca?.remove();
  const chave = `central.chat.${tela}`;
  let msgs = [];
  try { msgs = JSON.parse(sessionStorage.getItem(chave) || "[]"); } catch (_) { msgs = []; }
  const guardar = () => { try { sessionStorage.setItem(chave, JSON.stringify(msgs.slice(-30))); } catch (_) { /* sem armazenamento */ } };
  document.body.insertAdjacentHTML("beforeend", `<div id="doca-chat" data-tela="${tela}">
    <button class="doca-botao" type="button" aria-expanded="false"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h16v11H9l-5 4z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg><span>Pedir ao Atlas</span></button>
    <section class="doca-painel" hidden aria-label="Conversa com o Atlas sobre ${esc(def.nome)}">
      <header><div><strong>Atlas · ${esc(def.nome)}</strong><span class="sub">Mudanças viram propostas para você aprovar aqui.</span></div>
        <button type="button" class="doca-fechar" aria-label="Fechar">×</button></header>
      <div class="doca-msgs"></div>
      <div class="doca-anexos"></div>
      <form class="doca-form"><button type="button" class="doca-clipe" aria-label="Anexar arquivo">📎</button>
        <textarea rows="2" placeholder="Escreva o pedido… (Enter envia)"></textarea><button class="botao primario" type="submit">Enviar</button></form>
    </section></div>`);
  doca = $("#doca-chat");
  const painel = $(".doca-painel", doca), lista = $(".doca-msgs", doca), campoTexto = $("textarea", doca);
  const anexos = seletorAnexos($(".doca-anexos", doca), painel, { compacto: true });
  const desenhar = () => {
    lista.innerHTML = msgs.length ? msgs.map((m) => balao(m)).join("") : `<p class="sub doca-vazio">${esc(def.dica)}</p>`;
    hidratarAnexos(lista);
    lista.scrollTop = lista.scrollHeight;
  };
  // A conversa desta tela vem do servidor: sair da página (ou fechar a aba) não perde a resposta,
  // o Atlas continua trabalhando e a resposta aparece aqui quando você voltar.
  const prefixo = `[Pedido feito na tela ${def.nome}.`;
  let esperando = null;
  const doServidor = async () => {
    const hist = await api("GET", "jarvis/historico?limite=80").catch(() => null);
    if (!Array.isArray(hist)) return false;
    const daTela = [];
    hist.forEach((m, i) => {
      if (m.papel !== "usuario" || !String(m.texto || "").startsWith(prefixo)) return;
      daTela.push({ papel: "usuario", texto: String(m.texto).split("\n").slice(1).join("\n") });
      const prox = hist[i + 1];
      if (prox && prox.papel !== "usuario") daTela.push({ papel: "jarvis", texto: prox.texto, acoes: prox.acoes });
    });
    if (!daTela.length) return false;
    msgs = daTela.slice(-30); guardar();
    return daTela[daTela.length - 1].papel === "usuario";
  };
  const acompanhar = async () => {
    const semResposta = await doServidor();
    const est = semResposta ? await api("GET", "jarvis/estado").catch(() => ({})) : {};
    if (doca.isConnected && !JARVIS.ocupado) {
      desenhar();
      if (semResposta && est.pensando) {
        lista.insertAdjacentHTML("beforeend", '<div class="msg ele pensando"><p>Ainda trabalhando no seu pedido…</p></div>');
        lista.scrollTop = lista.scrollHeight;
        clearTimeout(esperando); esperando = setTimeout(acompanhar, 5000);
      }
    }
  };
  const abrir = (sim) => { painel.hidden = !sim; $(".doca-botao", doca).setAttribute("aria-expanded", String(sim)); if (sim) { desenhar(); acompanhar(); campoTexto.focus(); } };
  $(".doca-botao", doca).addEventListener("click", () => abrir(painel.hidden));
  $(".doca-fechar", doca).addEventListener("click", () => abrir(false));
  $(".doca-clipe", doca).addEventListener("click", () => anexos.abrir());
  campoTexto.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $(".doca-form", doca).requestSubmit(); } });
  $(".doca-form", doca).addEventListener("submit", async (e) => {
    e.preventDefault();
    const texto = campoTexto.value.trim();
    let ids = [];
    try { ids = exigirAnexosProntos(anexos); } catch (err) { avisar(err.message); return; }
    if ((!texto && !ids.length) || JARVIS.ocupado) return;
    JARVIS.ocupado = true;
    const marcas = ids.map((id) => `\n[anexo:${id}]`).join("");
    msgs.push({ papel: "usuario", texto: texto + marcas });
    campoTexto.value = ""; anexos.limpar(); desenhar();
    lista.insertAdjacentHTML("beforeend", '<div class="msg ele pensando"><p>Pensando…</p></div>');
    lista.scrollTop = lista.scrollHeight;
    try {
      const r = await api("POST", "jarvis/mensagem", { texto: `[Pedido feito na tela ${def.nome}. ${def.contexto}]\n${texto}`, anexos: ids });
      msgs.push({ papel: "jarvis", texto: r.resposta, acoes: r.acoes });
      if (r.confirmacao) msgs.push({ papel: "jarvis", texto: `Preciso da sua confirmação: ${r.confirmacao.titulo}. Abra a tela do Atlas para confirmar.` });
      if (location.hash.replace(/^#\/?/, "").split("/")[0] === tela && !$("#dialogo").open) ROTAS[tela]().catch(() => {});
    } catch (err) {
      msgs.push({ papel: "jarvis", texto: `Não consegui: ${err.message}` });
    } finally {
      JARVIS.ocupado = false; guardar();
      if (doca.isConnected) desenhar();
    }
  });
}

// ── Indicadores por conta (Meta e Google): período, gráfico, campanhas e quebras ─
const PERIODOS = [["7", "7 dias"], ["14", "14 dias"], ["30", "30 dias"], ["90", "90 dias"], ["mes", "Este mês"],
  ["mes_passado", "Mês passado"], ["180", "6 meses"], ["365", "12 meses"], ["livre", "Escolher datas"]];
const isoLocal = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

function periodoAtual() {
  let p = { id: "30" };
  try { p = JSON.parse(localStorage.getItem("central.periodo.anuncios") || "null") || p; } catch (_) { /* sem armazenamento */ }
  return p;
}

function datasDoPeriodo(p) {
  const hoje = new Date(); hoje.setHours(0, 0, 0, 0);
  const ontem = new Date(hoje); ontem.setDate(hoje.getDate() - 1);
  if (p.id === "livre" && p.ini && p.fim) return { ini: p.ini, fim: p.fim };
  if (p.id === "mes") {
    const ini = new Date(hoje.getFullYear(), hoje.getMonth(), 1);
    return hoje.getDate() === 1 ? datasDoPeriodo({ id: "mes_passado" }) : { ini: isoLocal(ini), fim: isoLocal(ontem) };
  }
  if (p.id === "mes_passado") {
    const ini = new Date(hoje.getFullYear(), hoje.getMonth() - 1, 1);
    const fim = new Date(hoje.getFullYear(), hoje.getMonth(), 0);
    return { ini: isoLocal(ini), fim: isoLocal(fim) };
  }
  const n = +p.id || 30;
  const ini = new Date(ontem); ini.setDate(ontem.getDate() - n + 1);
  return { ini: isoLocal(ini), fim: isoLocal(ontem) };
}

function seletorPeriodoInd(alvo, aoMudar) {
  const p = periodoAtual();
  const d = datasDoPeriodo(p);
  alvo.innerHTML = `<div class="ind-periodos" role="group" aria-label="Período">
      ${PERIODOS.map(([id, rot]) => `<button type="button" class="ind-chip" data-periodo="${id}" aria-pressed="${p.id === id}">${rot}</button>`).join("")}</div>
    <form class="ind-livre"${p.id === "livre" ? "" : " hidden"}>
      <label>De <input type="date" id="ind-ini" name="ini" value="${d.ini}" max="${isoLocal(new Date())}"></label>
      <label>Até <input type="date" id="ind-fim" name="fim" value="${d.fim}" max="${isoLocal(new Date())}"></label>
      <button class="botao pequeno primario" type="submit">Ver</button></form>`;
  const guardar = (x) => { try { localStorage.setItem("central.periodo.anuncios", JSON.stringify(x)); } catch (_) { /* sem armazenamento */ } };
  $$("[data-periodo]", alvo).forEach((b) => b.addEventListener("click", () => {
    const id = b.dataset.periodo;
    $$("[data-periodo]", alvo).forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    if (id === "livre") { $(".ind-livre", alvo).hidden = false; $("#ind-ini", alvo).focus(); return; }
    $(".ind-livre", alvo).hidden = true;
    guardar({ id }); aoMudar(datasDoPeriodo({ id }));
  }));
  $(".ind-livre", alvo).addEventListener("submit", (e) => {
    e.preventDefault();
    const ini = $("#ind-ini", alvo).value, fim = $("#ind-fim", alvo).value;
    if (!ini || !fim) { avisar("Escolha as duas datas"); return; }
    const x = ini <= fim ? { id: "livre", ini, fim } : { id: "livre", ini: fim, fim: ini };
    guardar(x); aoMudar(datasDoPeriodo(x));
  });
  return d;
}

const tetoBonito = (v) => {
  if (!(v > 0)) return 1;
  const p = 10 ** Math.floor(Math.log10(v)); const n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
};
const rotuloData = (iso, grupo) => {
  const [a, m, d] = iso.split("-");
  return grupo === "mes" ? `${MESES[+m - 1]}/${a.slice(2)}` : `${d}/${m}`;
};

// Barras (investimento) + linha (a métrica escolhida), com dica ao passar o mouse.
function grafico(serie, o) {
  const W = 760, H = 250, L = 64, R = 64, T = 14, B = 30;
  const n = serie.length || 1, larg = (W - L - R) / n;
  const vb = serie.map((x) => +x[o.barra] || 0), vl = serie.map((x) => (x[o.linha] == null ? null : +x[o.linha]));
  const mb = tetoBonito(Math.max(...vb, 0)), ml = tetoBonito(Math.max(...vl.filter((v) => v != null), 0));
  const yb = (v) => T + (H - T - B) * (1 - v / mb), yl = (v) => T + (H - T - B) * (1 - v / ml);
  const ticks = [0, 0.25, 0.5, 0.75, 1];
  const passo = Math.max(1, Math.ceil(n / 8));
  const pts = vl.map((v, i) => (v == null ? null : [L + larg * (i + 0.5), yl(v)]));
  let caminho = "", area = "";
  let aberto = false;
  pts.forEach((p) => {
    if (!p) { aberto = false; return; }
    caminho += `${aberto ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`; aberto = true;
  });
  const validos = pts.filter(Boolean);
  if (validos.length > 1) area = `M${validos[0][0].toFixed(1)},${H - B}` + validos.map((p) => `L${p[0].toFixed(1)},${p[1].toFixed(1)}`).join("") + `L${validos[validos.length - 1][0].toFixed(1)},${H - B}Z`;
  const ultimo = validos[validos.length - 1];
  return `<div class="ind-grafico-caixa"><svg class="ind-grafico" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(o.rotBarra)} e ${esc(o.rotLinha)} no período">
    ${ticks.map((t) => `<line class="g-grade" x1="${L}" x2="${W - R}" y1="${yb(mb * t)}" y2="${yb(mb * t)}"/>
      <text class="g-eixo" x="${L - 8}" y="${yb(mb * t) + 4}" text-anchor="end">${esc(o.fmtBarraCurto(mb * t))}</text>
      <text class="g-eixo g-eixo-linha" x="${W - R + 8}" y="${yl(ml * t) + 4}">${esc(o.fmtLinhaCurto(ml * t))}</text>`).join("")}
    ${vb.map((v, i) => `<rect class="g-barra" x="${(L + larg * i + larg * 0.14).toFixed(1)}" y="${yb(v).toFixed(1)}" width="${Math.max(1, larg * 0.72).toFixed(1)}" height="${Math.max(0, H - B - yb(v)).toFixed(1)}" rx="2"/>`).join("")}
    ${area ? `<path class="g-area" d="${area}"/>` : ""}
    <path class="g-linha" d="${caminho}"/>
    ${ultimo ? `<circle class="g-ponto" cx="${ultimo[0].toFixed(1)}" cy="${ultimo[1].toFixed(1)}" r="4"/>` : ""}
    ${serie.map((x, i) => (i % passo === 0 || i === n - 1) && !(i !== n - 1 && n - 1 - i < passo / 2) ? `<text class="g-eixo" x="${(L + larg * (i + 0.5)).toFixed(1)}" y="${H - 9}" text-anchor="middle">${rotuloData(x.dia, o.grupo)}</text>` : "").join("")}
    <line class="g-mira" x1="0" x2="0" y1="${T}" y2="${H - B}" visibility="hidden"/>
    <rect class="g-captura" x="${L}" y="${T}" width="${W - L - R}" height="${H - T - B}"/>
  </svg><div class="g-dica" hidden></div>
  <div class="g-legenda"><span><i class="g-leg-barra"></i>${esc(o.rotBarra)}</span><span><i class="g-leg-linha"></i>${esc(o.rotLinha)}</span></div></div>`;
}

function ligarGrafico(caixa, serie, o) {
  const svg = $("svg", caixa), dica = $(".g-dica", caixa), mira = $(".g-mira", caixa), cap = $(".g-captura", caixa);
  if (!svg || !serie.length) return;
  const W = 760, L = 64, R = 64, larg = (W - L - R) / serie.length;
  const mostrar = (ev) => {
    const r = svg.getBoundingClientRect();
    const x = (ev.clientX - r.left) / r.width * W;
    const i = Math.min(serie.length - 1, Math.max(0, Math.floor((x - L) / larg)));
    const s = serie[i], cx = L + larg * (i + 0.5);
    mira.setAttribute("x1", cx); mira.setAttribute("x2", cx); mira.setAttribute("visibility", "visible");
    const fim = o.grupo === "semana" ? " (semana)" : "";
    dica.innerHTML = `<strong>${o.grupo === "mes" ? rotuloData(s.dia, "mes") : dataBr(s.dia)}${fim}</strong>
      <span>${esc(o.rotBarra)}: ${esc(o.fmtBarra(s[o.barra]))}</span><span>${esc(o.rotLinha)}: ${esc(o.fmtLinha(s[o.linha]))}</span>`;
    dica.hidden = false;
    const px = cx / W * r.width;
    dica.style.left = `${Math.min(Math.max(px, 70), r.width - 70)}px`;
  };
  cap.addEventListener("pointermove", mostrar);
  cap.addEventListener("pointerleave", () => { dica.hidden = true; mira.setAttribute("visibility", "hidden"); });
}

const fmtPct = (v) => (v == null ? "—" : `${numBR(v, 2)}%`);
const fmtX = (v) => (v == null ? "—" : `${numBR(v, 2)}x`);
const fmtNum = (v) => (v == null ? "—" : numBR(v, +v % 1 ? 1 : 0));
const fmtCurto = (v) => (v >= 1e6 ? `${numBR(v / 1e6, 1)} mi` : v >= 1e3 ? `${numBR(v / 1e3, v >= 1e4 ? 0 : 1)} mil` : numBR(v, v % 1 ? 1 : 0));
const fmtMoedaCurta = (v) => `R$ ${fmtCurto(v)}`;

const IND_DEF = {
  meta: {
    tela: "trafego", nome: "Tráfego",
    barra: ["gasto", "Investimento", moeda, fmtMoedaCurta],
    kpis: (t) => [["gasto", "Investimento", moeda, 0], ["resultados", t.resultado_nome || "Resultados", fmtNum, 1],
      ["custo_resultado", "Custo por resultado", (v) => (v == null ? "—" : moeda(v)), -1],
      ...(t.total.valor ? [["roas", "ROAS", fmtX, 1], ["valor", "Valor das compras", moeda, 1]] : []),
      ["ctr", "CTR (link)", fmtPct, 1], ["cpc", "CPC (link)", (v) => (v == null ? "—" : moeda(v)), -1],
      ["cpm", "CPM", (v) => (v == null ? "—" : moeda(v)), -1], ["impressoes", "Impressões", fmtNum, 0],
      ["alcance", "Alcance", fmtNum, 0], ["frequencia", "Frequência", (v) => (v == null ? "—" : numBR(v, 2)), 0]],
    linhas: (t) => [["resultados", t.resultado_nome || "Resultados", fmtNum, fmtCurto], ["custo_resultado", "Custo por resultado", (v) => (v == null ? "—" : moeda(v)), fmtMoedaCurta],
      ["ctr", "CTR", fmtPct, (v) => `${numBR(v, 1)}%`], ["cpc", "CPC", (v) => (v == null ? "—" : moeda(v)), fmtMoedaCurta],
      ["cpm", "CPM", (v) => (v == null ? "—" : moeda(v)), fmtMoedaCurta], ...(t.total.valor ? [["roas", "ROAS", fmtX, (v) => `${numBR(v, 1)}x`]] : [])],
    colunas: (t) => [["gasto", "Investimento", moeda], ["resultados", t.resultado_nome || "Resultados", fmtNum], ["custo_resultado", "Custo/result.", (v) => (v == null ? "—" : moeda(v))],
      ["var_custo_resultado", "vs. antes", null], ["ctr", "CTR", fmtPct], ["cpc", "CPC", (v) => (v == null ? "—" : moeda(v))], ["cpm", "CPM", (v) => (v == null ? "—" : moeda(v))],
      ...(t.total.valor ? [["roas", "ROAS", fmtX]] : [])],
    custo: "gasto", resultado: "resultados", cpr: "custo_resultado",
    ativa: (s) => s === "ACTIVE",
  },
  google: {
    tela: "googleads", nome: "Google Ads",
    barra: ["custo", "Investimento", moeda, fmtMoedaCurta],
    kpis: (t) => [["custo", "Investimento", moeda, 0], ["conversoes", "Conversões", fmtNum, 1], ["cpa", "Custo por conversão", (v) => (v == null ? "—" : moeda(v)), -1],
      ...(t.total.valor ? [["roas", "ROAS", fmtX, 1], ["valor", "Valor das conversões", moeda, 1]] : []),
      ["cliques", "Cliques", fmtNum, 1], ["ctr", "CTR", fmtPct, 1], ["cpc", "CPC", (v) => (v == null ? "—" : moeda(v)), -1], ["impressoes", "Impressões", fmtNum, 0]],
    linhas: (t) => [["conversoes", "Conversões", fmtNum, fmtCurto], ["cpa", "Custo por conversão", (v) => (v == null ? "—" : moeda(v)), fmtMoedaCurta],
      ["cliques", "Cliques", fmtNum, fmtCurto], ["ctr", "CTR", fmtPct, (v) => `${numBR(v, 1)}%`], ["cpc", "CPC", (v) => (v == null ? "—" : moeda(v)), fmtMoedaCurta],
      ...(t.total.valor ? [["roas", "ROAS", fmtX, (v) => `${numBR(v, 1)}x`]] : [])],
    colunas: () => [["tipo", "Tipo", (v) => esc(v || "")], ["custo", "Investimento", moeda], ["conversoes", "Conversões", fmtNum], ["cpa", "CPA", (v) => (v == null ? "—" : moeda(v))],
      ["var_cpa", "vs. antes", null], ["cliques", "Cliques", fmtNum], ["ctr", "CTR", fmtPct], ["cpc", "CPC", (v) => (v == null ? "—" : moeda(v))],
      ["orcamento_diario", "Orç./dia", moeda], ["parcela_impressoes", "Parcela impr.", fmtPct]],
    custo: "custo", resultado: "conversoes", cpr: "cpa",
    ativa: (s) => s === "ENABLED",
  },
};

// Variação colorida: verde quando é bom (sobe o que é bom subir, cai o que é bom cair).
function chipVar(v, sentido) {
  if (v == null || !Number.isFinite(+v)) return '<em class="ind-var neutro">—</em>';
  const bom = sentido === 0 ? null : (v > 0) === (sentido > 0);
  return `<em class="ind-var ${bom == null || v === 0 ? "neutro" : bom ? "bom" : "ruim"}">${v > 0 ? "▲" : v < 0 ? "▼" : ""} ${numBR(Math.abs(v), 1)}%</em>`;
}

function barrasQuebra(titulo, linhas, def, plataforma) {
  if (!linhas?.length) return "";
  const custo = plataforma === "meta" ? "gasto" : "custo";
  const res = plataforma === "meta" ? "resultados" : "conversoes";
  const cpr = plataforma === "meta" ? "custo_resultado" : "cpa";
  const total = linhas.reduce((s, x) => s + (x[custo] || 0), 0) || 1;
  return `<section class="bloco ind-quebra"><h2>${esc(titulo)}</h2><ul>
    ${linhas.map((x) => `<li><div class="ind-quebra-topo"><span>${esc(x.nome)}</span><span class="sub">${moeda(x[custo])} · ${fmtNum(x[res])} · ${x[cpr] ? moeda(x[cpr]) : "—"}/result.</span></div>
      <div class="ind-quebra-barra"><span style="width:${Math.max(1, Math.round((x[custo] || 0) / total * 100))}%"></span></div></li>`).join("")}
  </ul><p class="sub">Investimento · resultados · custo por resultado</p></section>`;
}

async function paginaIndicadores(plataforma, contaId) {
  const def = IND_DEF[plataforma];
  const base = plataforma === "meta" ? `trafego/contas/${encodeURIComponent(contaId)}/indicadores` : `googleads/contas/${encodeURIComponent(contaId)}/indicadores`;
  main.innerHTML = `
    <div class="topo"><div><a class="voltar" href="#/${def.tela}">← ${esc(def.nome)}</a>
        <p class="ind-relatorio-marca">HAIZEN · Relatório de indicadores ${plataforma === "meta" ? "Meta Ads" : "Google Ads"}</p>
        <h1 id="ind-titulo">Carregando…</h1><p class="sub" id="ind-sub"></p></div>
      <div class="traf-topo-botoes"><button class="botao" id="ind-atualizar">Atualizar dados</button>
        <button class="botao" data-exportar="pdf">Exportar PDF</button><button class="botao" data-exportar="jpg">Exportar JPG</button>
        <button class="botao primario" id="ind-analisar">Pedir análise do gestor</button></div></div>
    <div id="ind-periodo" class="ind-periodo"></div>
    <div id="ind-corpo"><p class="vazio">Buscando os números…</p></div>`;
  const corpo = $("#ind-corpo");
  let linhaAtual = null, ordem = { col: def.custo, desc: true };
  const carregar = async (datas, novo = false) => {
    corpo.innerHTML = '<p class="vazio">Buscando os números…</p>';
    let r;
    try { r = await api("GET", `${base}?ini=${datas.ini}&fim=${datas.fim}${novo ? "&novo=1" : ""}`); } catch (e) {
      corpo.innerHTML = `<div class="traf-faixa erro">${esc(e.message)}</div>`; window.__indicadoresErro = e.message; return;
    }
    if (!document.body.contains(corpo)) return;
    const c = r.conta_info || {};
    $("#ind-titulo").textContent = c.cliente_nome || c.nome || contaId;
    $("#ind-sub").textContent = [c.nome, plataforma === "meta" ? c.id : c.id_formatado, c.negocio ? (/^bm\b/i.test(c.negocio) ? c.negocio : `BM ${c.negocio}`) : ""].filter(Boolean).join(" · ");
    const t = r;
    const kpis = def.kpis(t);
    const linhas = def.linhas(t);
    if (!linhaAtual || !linhas.some((l) => l[0] === linhaAtual)) linhaAtual = linhas[0][0];
    const P = r.periodo, A = r.anterior;
    const semGasto = !(t.total[def.custo] > 0);
    const desenharGrafico = () => {
      const l = linhas.find((x) => x[0] === linhaAtual);
      const o = { barra: def.barra[0], rotBarra: def.barra[1], fmtBarra: def.barra[2], fmtBarraCurto: def.barra[3],
        linha: l[0], rotLinha: l[1], fmtLinha: l[2], fmtLinhaCurto: l[3], grupo: P.agrupamento };
      const caixa = $("#ind-grafico", corpo);
      caixa.innerHTML = grafico(r.serie, o);
      ligarGrafico(caixa, r.serie, o);
      $$("[data-linha]", corpo).forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.linha === linhaAtual)));
    };
    const colunas = def.colunas(t);
    const desenharTabela = () => {
      const lista = [...r.campanhas].sort((a, b) => {
        const va = a[ordem.col], vb = b[ordem.col];
        if (va == null) return 1; if (vb == null) return -1;
        return (typeof va === "string" ? va.localeCompare(vb) : va - vb) * (ordem.desc ? -1 : 1);
      });
      const sentidoVar = { var_custo_resultado: -1, var_cpa: -1 };
      $("#ind-campanhas", corpo).innerHTML = lista.length ? `<div class="ind-tabela-caixa"><table class="ind-tabela">
        <thead><tr><th>Campanha</th>${colunas.map(([k, rot]) => `<th><button type="button" data-ordem="${k}" class="${ordem.col === k ? (ordem.desc ? "desc" : "asc") : ""}">${esc(rot)}</button></th>`).join("")}</tr></thead>
        <tbody>${lista.map((x) => `<tr class="${def.ativa(x.status) ? "" : "pausada"}"><td><span class="ind-status ${def.ativa(x.status) ? "on" : ""}" title="${esc(x.status || "")}"></span>${esc(x.nome || "—")}</td>
          ${colunas.map(([k, , f]) => `<td>${f ? f(x[k]) : chipVar(x[k], sentidoVar[k] ?? 1)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`
        : '<p class="vazio">Nenhuma campanha com entrega neste período.</p>';
      $$("[data-ordem]", corpo).forEach((b) => b.addEventListener("click", () => {
        ordem = { col: b.dataset.ordem, desc: ordem.col === b.dataset.ordem ? !ordem.desc : true }; desenharTabela();
      }));
    };
    const an = r.analise;
    const acoes = r.acoes || [];
    const quebras = plataforma === "meta"
      ? barrasQuebra("Por plataforma", r.quebras.plataforma, def, plataforma) + barrasQuebra("Por gênero", r.quebras.genero, def, plataforma) + barrasQuebra("Por idade", r.quebras.idade, def, plataforma)
      : barrasQuebra("Por dispositivo", r.quebras.dispositivo, def, plataforma);
    corpo.innerHTML = `
      <div class="ind-comparando"><p class="sub">${dataBr(P.ini)} a ${dataBr(P.fim)} (${P.dias} ${P.dias === 1 ? "dia" : "dias"}) · comparado com ${dataBr(A.ini)} a ${dataBr(A.fim)}${plataforma === "meta" ? `<span class="ind-so-exportar"> · resultado principal: ${esc(t.resultado_nome)}</span>` : ""}</p>
        ${plataforma === "meta" ? `<label class="ind-resultado">Resultado principal
          <select id="ind-resultado"><option value=""${t.resultado_fixo ? "" : " selected"}>Automático (${esc(t.resultado_fixo ? "pelo objetivo" : t.resultado_nome)})</option>
            ${t.resultados_opcoes.map((o) => `<option value="${o.id}"${t.resultado_fixo && o.id === t.resultado ? " selected" : ""}>${esc(o.nome)}${o.total ? ` · ${fmtNum(o.total)} no período` : ""}</option>`).join("")}</select></label>` : ""}</div>
      ${acoes.length ? `<div class="traf-faixa">${acoes.length} ${acoes.length === 1 ? "proposta espera" : "propostas esperam"} a sua aprovação nesta conta. <a href="#/${def.tela}">Ver propostas</a></div>` : ""}
      ${semGasto ? '<div class="traf-faixa">Sem investimento neste período.</div>' : ""}
      <section class="ind-kpis">${kpis.map(([k, rot, f, sentido]) => `<div class="ind-kpi"><span>${esc(rot)}</span><strong>${f(t.total[k])}</strong>
        <small>${chipVar(t.variacao[k], sentido)} <span>antes ${f(t.total_anterior[k])}</span></small></div>`).join("")}</section>
      <section class="bloco ind-bloco-grafico"><div class="bloco-topo"><h2>Evolução ${P.agrupamento === "dia" ? "por dia" : P.agrupamento === "semana" ? "por semana" : "por mês"}</h2>
        <div class="ind-periodos" role="group" aria-label="Métrica da linha">${linhas.map(([k, rot]) => `<button type="button" class="ind-chip" data-linha="${k}">${esc(rot)}</button>`).join("")}</div></div>
        <div id="ind-grafico"></div></section>
      ${an ? `<section class="bloco ind-analise"><h2>Última análise do gestor</h2><p>${esc(an.resumo || "")}</p>${an.alertas?.length ? `<ul class="traf-alertas">${an.alertas.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}</section>` : ""}
      <section class="traf-secao"><h2>Campanhas</h2><div id="ind-campanhas"></div></section>
      ${quebras ? `<div class="ind-quebras">${quebras}</div>` : ""}
      ${plataforma === "google" && r.termos?.length ? `<section class="traf-secao"><h2>Termos de pesquisa que mais gastaram</h2><div class="ind-tabela-caixa"><table class="ind-tabela"><thead><tr><th>Termo</th><th>Investimento</th><th>Cliques</th><th>Conversões</th><th>CPA</th></tr></thead>
        <tbody>${r.termos.slice(0, 25).map((x) => `<tr class="${x.conversoes ? "" : "sem-conv"}"><td>${esc(x.termo)}</td><td>${moeda(x.custo)}</td><td>${fmtNum(x.cliques)}</td><td>${fmtNum(x.conversoes)}</td><td>${x.cpa ? moeda(x.cpa) : "—"}</td></tr>`).join("")}</tbody></table></div></section>` : ""}
      <p class="sub">Números direto da API ${plataforma === "meta" ? "da Meta" : "do Google Ads"}, atualizados ${new Date(r.gerado_em * 1000).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}. Os dos últimos 2 a 3 dias ainda podem mudar um pouco.</p>`;
    $$("[data-linha]", corpo).forEach((b) => b.addEventListener("click", () => { linhaAtual = b.dataset.linha; desenharGrafico(); }));
    $("#ind-resultado", corpo)?.addEventListener("change", async (ev) => {
      try {
        await api("PATCH", `trafego/contas/${encodeURIComponent(contaId)}`, { resultado: ev.target.value });
        avisar(ev.target.value ? "Resultado principal salvo para esta conta" : "Resultado volta a ser automático");
        linhaAtual = null; carregar(datas);
      } catch (e) { avisar(e.message); }
    });
    desenharGrafico();
    desenharTabela();
    window.__indicadoresProntos = true;
  };
  let datas = seletorPeriodoInd($("#ind-periodo"), (d) => { datas = d; carregar(d); });
  $("#ind-atualizar").addEventListener("click", () => carregar(datas, true));
  $$("[data-exportar]").forEach((b) => b.addEventListener("click", async () => {
    const formato = b.dataset.exportar, rotulo = b.textContent;
    b.disabled = true; b.textContent = "Gerando…";
    try {
      const resp = await fetch(`/api/${base}/exportar?formato=${formato}&ini=${datas.ini}&fim=${datas.fim}`, { headers: { "X-Central": "1" } });
      if (!resp.ok) { const j = await resp.json().catch(() => ({})); throw new Error(j.erro || `erro ${resp.status}`); }
      const nome = decodeURIComponent((resp.headers.get("Content-Disposition") || "").split("''")[1] || `indicadores.${formato}`);
      const url = URL.createObjectURL(await resp.blob());
      const a = Object.assign(document.createElement("a"), { href: url, download: nome });
      document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
      avisar(`${formato.toUpperCase()} salvo em Downloads: ${nome}`);
    } catch (e) { avisar(`Não consegui exportar: ${e.message}`); }
    finally { b.disabled = false; b.textContent = rotulo; }
  }));
  $("#ind-analisar").addEventListener("click", async () => {
    try {
      if (plataforma === "meta") await api("POST", "trafego/analisar", { contas: [contaId] });
      else { const r = await api("POST", `googleads/contas/${encodeURIComponent(contaId)}/analisar`, {}); if (!r.ok) throw new Error("Já tem uma análise rodando: espere terminar"); }
      avisar("O gestor começou a análise desta conta. As propostas aparecem na tela principal.");
    } catch (e) { avisar(e.message); }
  });
  await carregar(datas);
}

// ── Google Ads dos clientes ─────────────────────────────────────────────────
function gaDetalhes(a) {
  const d = a.detalhes || {};
  const camp = d.campanha_nome ? `<span class="sub">${esc(d.campanha_nome)}</span>` : "";
  switch (a.tipo) {
    case "orcamento": return `<p class="ec-mudanca">${d.orcamento_anterior ? `${moeda(d.orcamento_anterior)} → ` : ""}<strong>${moeda(d.orcamento_diario)}/dia</strong> ${camp}</p>`;
    case "negativar_termos": return `<p class="ec-mudanca">${camp}</p><p class="ga-termos">${(d.termos || []).map((t) => `<span class="tag">${esc(t)}</span>`).join(" ")}</p>`;
    case "pausar_campanha": case "ativar_campanha": return `<p class="ec-mudanca">${camp}</p>`;
    case "mudar_publico": {
      const r = d.resumo || {}, li = (cl, rot, xs) => (xs || []).map((t) => `<li class="${cl}"><b>${rot}</b> ${esc(t)}</li>`).join("");
      return `<p class="ec-mudanca">${camp}${d.grupo ? ` <span class="sub">· ${esc(d.grupo)}</span>` : ""}</p>
        <ul class="ga-troca">${li("sai", "Sai", r.sai)}${li("entra", "Entra", r.entra)}${li("sai", "Não mostrar para", r.exclui)}</ul>
        ${r.idades ? `<p class="sub">Idades: <strong>${esc(r.idades.join(", "))}</strong></p>` : ""}${r.generos ? `<p class="sub">Gênero: <strong>${esc(r.generos.join(" e "))}</strong></p>` : ""}`;
    }
    case "editar_anuncio": {
      const an = d.antes || {}, novos = (k) => (d[k] || []).filter((t) => !(an[k] || []).includes(t)), saem = (k) => (an[k] || []).filter((t) => !(d[k] || []).includes(t));
      const bloco = (rot, k) => { const n = novos(k), s = saem(k), ficam = (d[k] || []).length - n.length; if (!n.length && !s.length) return "";
        return `<p class="ga-rotulo">${rot}${ficam ? ` <span class="sub">${ficam} continua${ficam > 1 ? "m" : ""} igual</span>` : ""}</p><ul class="ga-troca">${s.map((t) => `<li class="sai"><b>Sai</b> ${esc(t)}</li>`).join("")}${n.map((t) => `<li class="entra"><b>Entra</b> ${esc(t)} <span class="sub">${t.length}</span></li>`).join("")}</ul>`; };
      const linha = (rot, k) => (an[k] || "") !== (d[k] || "") ? `<p class="sub">${rot}: ${esc(an[k] || "vazio")} → <strong>${esc(d[k] || "vazio")}</strong></p>` : "";
      return `<p class="ec-mudanca">${camp}${d.grupo ? ` <span class="sub">· ${esc(d.grupo)}</span>` : ""}</p>${d.recriar ? '<p class="ga-aviso">O Google não deixa editar este anúncio. Ao aprovar, entra um <strong>anúncio novo</strong> igual, com os textos novos, e o <strong>antigo é pausado</strong>. O histórico continua no antigo e o novo recomeça o aprendizado.</p>' : ""}${bloco("Títulos", "titulos")}${bloco("Títulos longos", "titulos_longos")}${bloco("Descrições", "descricoes")}${linha("Caminho 1", "caminho1")}${linha("Caminho 2", "caminho2")}${linha("Link", "url_final")}
        <p class="sub">O Google revisa o anúncio de novo depois da troca.</p>`;
    }
    case "criar_campanha_pesquisa": {
      const lance = { conversoes: "maximizar conversões", cliques: "maximizar cliques", cpa: `CPA alvo ${moeda(d.cpa_alvo)}` }[d.lance] || d.lance;
      const dominio = (() => { try { return new URL(d.url_final).hostname.replace(/^www\./, ""); } catch (_) { return d.url_final; } })();
      return `<p class="ec-mudanca"><strong>${esc(d.nome)}</strong> · ${moeda(d.orcamento_diario)}/dia · ${esc(lance)} · ${esc((d.locais || []).join(", ") || "Brasil")}</p>
        ${(d.grupos || []).map((g) => `<div class="ga-anuncio"><span class="ga-patrocinado">Patrocinado · ${esc(dominio)}${g.caminho1 ? ` › ${esc(g.caminho1)}` : ""}${g.caminho2 ? ` › ${esc(g.caminho2)}` : ""}</span>
          <p class="ga-titulo">${esc(g.titulos.slice(0, 3).join(" | "))}</p><p class="ga-desc">${esc(g.descricoes[0] || "")}</p>
          <details class="traf-detalhes"><summary>${esc(g.nome)}: ${g.palavras.length} palavras, ${g.titulos.length} títulos, ${g.descricoes.length} descrições</summary>
            <p class="ga-termos">${g.palavras.map((k) => `<span class="tag">${esc(k.correspondencia === "EXACT" ? `[${k.texto}]` : k.correspondencia === "PHRASE" ? `"${k.texto}"` : k.texto)}</span>`).join(" ")}</p>
            <ol class="ga-lista">${g.titulos.map((t) => `<li>${esc(t)} <span class="sub">${t.length}</span></li>`).join("")}</ol>
            <ul class="ga-lista">${g.descricoes.map((t) => `<li>${esc(t)} <span class="sub">${t.length}</span></li>`).join("")}</ul></details></div>`).join("")}
        ${d.negativas?.length ? `<p class="sub">Negativas: ${esc(d.negativas.join(", "))}</p>` : ""}`;
    }
    case "criar_campanha_demand_gen": case "criar_campanha_display": {
      const lance = { conversoes: "maximizar conversões", cliques: "maximizar cliques", cpa: `CPA alvo ${moeda(d.cpa_alvo)}` }[d.lance] || d.lance;
      const nomeArq = (r) => esc(String(r).split(/[\\/]/).pop().replace(/^anexo:/, ""));
      const v = d.anuncio_video, im = d.anuncio_imagem;
      const lista = (t, xs) => xs?.length ? `<p class="sub">${t}: ${xs.map(esc).join(" · ")}</p>` : "";
      return `<p class="ec-mudanca"><strong>${esc(d.nome)}</strong> · ${moeda(d.orcamento_diario)}/dia · ${esc(lance)} · ${esc((d.locais || []).join(", ") || "Brasil")}</p>
        <p class="sub">${esc(d.nome_empresa)} · logo ${nomeArq(d.logo)}</p>
        ${v ? `<div class="ga-anuncio"><span class="ga-patrocinado">Vídeo · ${v.videos.map((x) => x.youtube ? `youtu.be/${esc(x.youtube)}` : `${nomeArq(x.arquivo)} (vai para o YouTube, não listado)`).join(", ")} · botão ${esc(v.cta)}</span>
          <p class="ga-titulo">${esc(v.titulos[0] || "")}</p><p class="ga-desc">${esc(v.descricoes[0] || "")}</p>
          ${lista("Títulos", v.titulos)}${lista("Títulos longos", v.titulos_longos)}${lista("Descrições", v.descricoes)}</div>` : ""}
        ${im ? `<div class="ga-anuncio"><span class="ga-patrocinado">Imagem · ${im.imagens.map(nomeArq).join(", ")} (cortes 1,91:1, 1:1 e 4:5)</span>
          <p class="ga-titulo">${esc(im.titulos[0] || "")}</p><p class="ga-desc">${esc(im.descricoes[0] || "")}</p>
          ${lista("Títulos", im.titulos)}${lista("Descrições", im.descricoes)}</div>` : ""}
        ${a.tipo === "criar_campanha_display" ? `<div class="ga-anuncio"><span class="ga-patrocinado">Display responsivo · ${(d.imagens || []).map(nomeArq).join(", ")}</span>
          <p class="ga-titulo">${esc(d.titulos?.[0] || "")}</p><p class="ga-desc">${esc(d.titulo_longo || "")}</p>${lista("Títulos", d.titulos)}${lista("Descrições", d.descricoes)}</div>` : ""}`;
    }
    default: return "";
  }
}

function gaCartaoAcao(a) {
  return `<article class="traf-acao">
    <div class="traf-acao-topo"><span class="traf-tipo">${esc(a.tipo_nome)}</span><span class="sub">${esc(a.conta_nome)}${a.origem !== "analise" ? " · pedido seu" : ""}</span></div>
    <p class="traf-alvo">${esc(a.titulo)}</p>${gaDetalhes(a)}
    ${a.motivo ? `<p class="traf-motivo">${esc(a.motivo)}</p>` : ""}${a.impacto ? `<p class="sub traf-impacto">Esperado: ${esc(a.impacto)}</p>` : ""}
    ${a.status === "erro" ? `<p class="traf-estado erro">Não aplicou: ${esc(a.resultado)}</p>` : ""}
    <div class="traf-botoes"><button class="botao" data-ga-rejeitar="${a.id}">${a.tipo === "alerta" ? "Dispensar" : "Rejeitar"}</button>
      ${a.tipo === "orcamento" || a.tipo.startsWith("criar_campanha") ? `<button class="botao" data-ga-ajustar="${a.id}">Ajustar verba</button>` : ""}
      <button class="botao primario" data-ga-aprovar="${a.id}">${a.tipo === "alerta" ? "Ciente" : a.status === "erro" ? "Tentar de novo" : "Aprovar e aplicar"}</button></div></article>`;
}

function gaCartaoConta(c) {
  const m = c.metricas;
  const kpi = (rot, val, extra = "") => `<div class="traf-kpi"><span>${rot}</span><strong>${val}</strong>${extra}</div>`;
  const maxDia = m ? Math.max(1, ...m.por_dia.map((d) => d.custo)) : 1;
  const an = c.analise;
  return `<article class="traf-conta">
    <div class="traf-conta-topo"><div><h3><a class="ind-link" href="#/googleads/${c.id}">${esc(c.nome)}</a></h3>
      <p class="sub">${esc(c.id_formatado)} · ${esc(c.cliente_nome || "sem cliente")}${an ? ` · análise de ${new Date(an.criado_em * 1000).toLocaleDateString("pt-BR")}` : " · ainda sem análise"}${an && an.saude != null ? ` · saúde ${an.saude}/100` : ""}</p></div>
      <label class="caixa traf-ativo"><input type="checkbox" data-ga-ativo="${esc(c.id)}" checked> Análise diária</label></div>
    ${c.erro ? `<p class="traf-estado erro">${esc(c.erro)}</p>` : ""}
    ${m ? `<div class="traf-kpis">
      ${kpi("Ontem", moeda(m.ontem.custo), `<small>${numBR(m.ontem.conversoes, 1).replace(",0", "")} conversões</small>`)}
      ${kpi("Gasto 30d", moeda(m.ult30.custo), ecVar(m.var30.custo))}
      ${kpi("Conversões 30d", numBR(m.ult30.conversoes, 1).replace(",0", ""), ecVar(m.var30.conversoes))}
      ${kpi("CPA", m.ult30.cpa ? moeda(m.ult30.cpa) : "—", m.var30.cpa != null ? `<em class="ec-var ${m.var30.cpa <= 0 ? "sobe" : "desce"}">${m.var30.cpa > 0 ? "+" : ""}${numBR(m.var30.cpa)}%</em>` : "")}
      ${kpi("ROAS", m.ult30.roas ? `${numBR(m.ult30.roas, 2)}x` : "—")}
      ${kpi("Desperdício em termos", moeda(m.desperdicio_termos), "<small>sem conversão, 30d</small>")}
    </div>
    <div class="ec-barras" title="Gasto por dia, últimos 30 dias">${m.por_dia.map((d) => `<span style="height:${Math.max(2, Math.round(d.custo / maxDia * 100))}%" title="${dataBr(d.dia)}: ${moeda(d.custo)} · ${d.conversoes} conv."></span>`).join("")}</div>` : ""}
    ${m?.rastreamento_suspeito ? '<p class="traf-estado erro">Cliques sem nenhuma conversão em 30 dias: confira se a conversão está sendo registrada.</p>' : ""}
    ${an?.resumo ? `<p class="traf-resumo">${esc(an.resumo)}</p>` : ""}
    ${an?.alertas?.length ? `<ul class="traf-alertas">${an.alertas.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
    ${m?.campanhas?.length ? `<details class="traf-detalhes"><summary>Campanhas (30 dias)</summary>
      <table class="ec-tabela"><tr><th>Campanha</th><th>Gasto</th><th>Conv.</th><th>CPA</th><th>Orç./dia</th><th>Perde por orç.</th></tr>
      ${m.campanhas.slice(0, 12).map((x) => `<tr><td>${esc(x.nome)}${x.status !== "ENABLED" ? ' <span class="sub">(pausada)</span>' : ""}</td><td>${moeda(x.custo)}</td><td>${numBR(x.conversoes, 1).replace(",0", "")}</td><td>${x.cpa ? moeda(x.cpa) : "—"}</td><td>${moeda(x.orcamento_diario)}</td><td>${x.perda_orcamento != null ? `${numBR(x.perda_orcamento, 1)}%` : "—"}</td></tr>`).join("")}</table></details>` : ""}
    ${m?.termos_sem_conversao?.length ? `<details class="traf-detalhes"><summary>Termos que gastaram sem converter</summary><table class="ec-tabela"><tr><th>Termo</th><th>Campanha</th><th>Gasto</th><th>Cliques</th></tr>
      ${m.termos_sem_conversao.slice(0, 15).map((t) => `<tr><td>${esc(t.termo)}</td><td>${esc(t.campanha)}</td><td>${moeda(t.custo)}</td><td>${t.cliques}</td></tr>`).join("")}</table></details>` : ""}
    ${c.historico?.length ? `<details class="traf-detalhes"><summary>Aplicado recentemente</summary><ul class="ec-hist">${c.historico.map((a) => `<li><span class="traf-tipo">${esc(a.tipo_nome)}</span> ${esc(a.titulo)} <span class="sub">${esc(a.resultado)}</span></li>`).join("")}</ul></details>` : ""}
    <div class="traf-botoes"><a class="botao primario" href="#/googleads/${c.id}">Indicadores</a><button class="botao" data-ga-editar="${esc(c.id)}">Cliente e objetivo</button><button class="botao" data-ga-analisar="${esc(c.id)}">Analisar agora</button></div></article>`;
}

ROTAS.googleads = async (param) => {
  if (param) return paginaIndicadores("google", decodeURIComponent(param));
  main.innerHTML = `
    <div class="topo"><div><h1>Google Ads</h1><p class="sub" id="ga-sub">Contas dos clientes: análise diária e mudanças com a sua aprovação.</p></div>
      <div class="traf-topo-botoes"><button class="botao" id="ga-config">Configurar</button><button class="botao" id="ga-sync">Atualizar contas</button><button class="botao primario" id="ga-analisar">Analisar ativas</button></div></div>
    <div id="ga-corpo"><p class="vazio">Carregando…</p></div>`;
  const corpo = $("#ga-corpo");
  let dados = null; let timer = null;
  const desenhar = async () => {
    if (!document.body.contains(corpo)) { clearInterval(timer); return; }
    dados = await api("GET", "googleads");
    const { contas, estado, config: cfg } = dados;
    $("#ga-sub").textContent = dados.conectado ? `Análise todo dia às ${cfg.horario} das contas marcadas. Nada muda sem a sua aprovação.` : "Conecte a sua conta Google que acessa as contas dos clientes.";
    ["#ga-sync", "#ga-analisar"].forEach((s) => { $(s).hidden = !dados.conectado; });
    const fazendo = estado.fazendo ? `<div class="traf-faixa"><span class="traf-girando" aria-hidden="true"></span>Analisando ${esc(estado.fazendo)}… leva 1 a 3 minutos por conta.</div>` : "";
    const erro = !estado.fazendo && estado.erro ? `<div class="traf-faixa erro">${esc(estado.erro)}</div>` : "";
    if (!dados.conectado) {
      corpo.innerHTML = `${erro}<section class="bloco traf-conectar"><h2>Conectar o Google Ads</h2>
        <p>Pela API oficial do Google. Desde setembro de 2026 não precisa mais de developer token: o acesso é pelo projeto do Google Cloud. Uma vez só:</p>
        <ol><li>No <a href="https://console.cloud.google.com/" target="_blank" rel="noopener">Google Cloud Console</a>, use o mesmo projeto do Google Agenda do Atlas (ou crie um). Em <strong>APIs e serviços → Biblioteca</strong>, ative a <strong>Google Ads API</strong>.</li>
          <li>Na página da Google Ads API, em <strong>Visão geral → Upgrade access level</strong>, peça o acesso <strong>Explorer</strong> (aprovação automática na maioria dos casos). Sem ele, o projeto só enxerga contas de teste.</li>
          <li>Em <strong>APIs e serviços → Credenciais</strong>, use (ou crie) um <strong>ID do cliente OAuth</strong> do tipo <strong>App para computador</strong> e copie o Client ID e o Client secret (ou cole o JSON baixado). Se a tela de consentimento estiver em "Teste", adicione o seu e-mail como usuário de teste.</li>
          <li>Cole abaixo, salve e clique em <strong>Conectar com o Google</strong>, neste computador, com a conta Google que acessa as contas dos clientes (ou a conta de administrador/MCC da agência).</li></ol>
        <div class="campos">${campo({ nome: "client_id", rotulo: "Client ID (ou o JSON inteiro)", largo: true })}${campo({ nome: "client_secret", rotulo: "Client secret", tipo: "password", largo: true })}</div>
        <div class="traf-botoes"><button class="botao" id="ga-salvar-cliente">Salvar</button><button class="botao" id="ga-conectar-sem"${dados.tem_cliente ? "" : " disabled"}>Conectar sem o YouTube</button><button class="botao primario" id="ga-conectar"${dados.tem_cliente ? "" : " disabled"}>Conectar com o Google</button></div>
        <p class="sub">"Sem o YouTube" pede só o acesso ao Google Ads: tudo funciona, mas vídeo para anúncio precisa ser um link do YouTube (o Atlas não envia o arquivo).</p></section>`;
      $("#ga-salvar-cliente").addEventListener("click", async () => {
        try { await api("POST", "googleads/config", { client_id: $("[name=client_id]", corpo).value, client_secret: $("[name=client_secret]", corpo).value }); avisar("Salvo"); desenhar(); } catch (e) { avisar(e.message); }
      });
      $("#ga-conectar").addEventListener("click", async () => {
        try { const r = await api("POST", "googleads/autorizar", {}); window.open(r.url, "_blank"); avisar("Autorize na janela do Google; esta tela atualiza sozinha"); } catch (e) { avisar(e.message); }
      });
      $("#ga-conectar-sem").addEventListener("click", async () => {
        try { const r = await api("POST", "googleads/autorizar", { youtube: false }); window.open(r.url, "_blank"); avisar("Autorize na janela do Google; esta tela atualiza sozinha"); } catch (e) { avisar(e.message); }
      });
      return;
    }
    const ativas = contas.filter((c) => c.ativo);
    const outras = contas.filter((c) => !c.ativo);
    const propostas = ativas.flatMap((c) => c.propostas);
    const aplicando = contas.flatMap((c) => (c.historico || []).filter((a) => a.status === "aplicando"));
    dados.aplicando = aplicando.length;
    const faixaAplicando = aplicando.map((a) => `<div class="traf-faixa"><span class="traf-girando" aria-hidden="true"></span>Criando "${esc(a.detalhes?.nome || a.titulo)}": ${esc(a.resultado)} Pode levar alguns minutos (vídeo indo para o YouTube).</div>`).join("");
    corpo.innerHTML = `${fazendo}${erro}${faixaAplicando}
      <section class="traf-secao"><h2>Esperando sua aprovação ${propostas.length ? `<span class="selo">${propostas.length}</span>` : ""}</h2>
        ${propostas.length ? `<div class="traf-acoes">${propostas.map(gaCartaoAcao).join("")}</div>` : '<p class="vazio">Nenhuma mudança pendente.</p>'}</section>
      <section class="traf-secao"><h2>Contas analisadas</h2>${ativas.length ? `<div class="traf-contas">${ativas.map(gaCartaoConta).join("")}</div>` : '<p class="vazio">Marque abaixo as contas que o Atlas deve analisar.</p>'}</section>
      ${outras.length ? `<section class="traf-secao"><h2>Outras contas que o seu login acessa</h2><ul class="lista">${outras.map((c) => `<li><span>${esc(c.nome)} <span class="sub">${esc(c.id_formatado)}${c.cliente_nome ? ` · ${esc(c.cliente_nome)}` : ""}</span></span>
        <span class="hoje-botoes"><button class="botao pequeno" data-ga-editar="${esc(c.id)}">Cliente</button><button class="botao pequeno primario" data-ga-ligar="${esc(c.id)}">Analisar esta conta</button></span></li>`).join("")}</ul></section>` : ""}`;
    const todas = contas;
    $$("[data-ga-aprovar]", corpo).forEach((b) => b.addEventListener("click", async () => {
      const a = propostas.find((x) => String(x.id) === b.dataset.gaAprovar);
      const aplicar = async (corpoReq) => {
        b.disabled = true;
        try { const r = await api("POST", `googleads/acoes/${a.id}/aprovar`, corpoReq); avisar(r.status === "erro" ? `Não aplicou: ${r.resultado}` : r.resultado || "Aplicado"); } catch (e) { avisar(e.message); }
        desenhar();
      };
      if (a.tipo.startsWith("criar_campanha")) {
        dialogo({ titulo: `Criar "${a.detalhes.nome}"`, corpo: `<p>A campanha vai ser criada na conta ${esc(a.conta_nome)} com ${moeda(a.detalhes.orcamento_diario)}/dia.</p>
            <div class="campos">${campo({ nome: "ativar", rotulo: "Criar já ativa (começa a gastar hoje)", tipo: "checkbox", valor: false, largo: true })}</div>
            <p class="sub">Sem marcar, ela nasce pausada: confira no Google Ads e ative quando quiser.</p>`,
          acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Criar campanha", classe: "primario", enviar: true, acao: async (v) => { await aplicar({ ativar: !!v.ativar }); } }] });
        return;
      }
      if (a.tipo !== "alerta" && !(await confirmarAcao(`Aplicar no Google Ads (${a.conta_nome}): ${a.titulo}?`, "Aplicar"))) return;
      await aplicar({});
    }));
    $$("[data-ga-rejeitar]", corpo).forEach((b) => b.addEventListener("click", async () => { try { await api("POST", `googleads/acoes/${b.dataset.gaRejeitar}/rejeitar`, {}); } catch (e) { avisar(e.message); } desenhar(); }));
    $$("[data-ga-ajustar]", corpo).forEach((b) => b.addEventListener("click", () => {
      const a = propostas.find((x) => String(x.id) === b.dataset.gaAjustar);
      if (a.tipo.startsWith("criar_campanha")) {
        dialogo({ titulo: `Verba · ${a.detalhes.nome}`, corpo: `<div class="campos">${campo({ nome: "orcamento_diario", rotulo: "Orçamento diário (R$)", tipo: "number", valor: a.detalhes.orcamento_diario })}</div><p class="sub">Só muda a proposta; a campanha é criada quando você clicar em Aprovar.</p>`,
          acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Salvar", classe: "primario", enviar: true, acao: async (v) => {
            await api("POST", `googleads/acoes/${a.id}/editar`, { detalhes: { ...a.detalhes, orcamento_diario: +v.orcamento_diario } }); avisar("Verba ajustada"); desenhar();
          } }] });
        return;
      }
      dialogo({ titulo: `Ajustar · ${a.titulo}`, corpo: `<div class="campos">${campo({ nome: "orcamento_diario", rotulo: "Orçamento diário (R$)", tipo: "number", valor: a.detalhes.orcamento_diario })}</div><p class="sub">Salvar e aplicar já muda a campanha.</p>`,
        acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Salvar e aplicar", classe: "primario", enviar: true, acao: async (v) => {
          const r = await api("POST", `googleads/acoes/${a.id}/aprovar`, { detalhes: { ...a.detalhes, orcamento_diario: +v.orcamento_diario } });
          if (r.status === "erro") throw new Error(`Não aplicou: ${r.resultado}`);
          avisar(r.resultado); desenhar();
        } }] });
    }));
    $$("[data-ga-analisar]", corpo).forEach((b) => b.addEventListener("click", async () => { try { const r = await api("POST", `googleads/contas/${b.dataset.gaAnalisar}/analisar`, {}); avisar(r.ok ? "Análise começou" : "Já tem uma análise rodando: espere terminar"); setTimeout(desenhar, 800); } catch (e) { avisar(e.message); } }));
    $$("[data-ga-ativo]", corpo).forEach((cx) => cx.addEventListener("change", async () => { await api("POST", `googleads/contas/${cx.dataset.gaAtivo}`, { ativo: cx.checked }); desenhar(); }));
    $$("[data-ga-ligar]", corpo).forEach((b) => b.addEventListener("click", async () => { await api("POST", `googleads/contas/${b.dataset.gaLigar}`, { ativo: true }); avisar("Conta marcada: clique em Analisar agora no cartão dela"); desenhar(); }));
    $$("[data-ga-editar]", corpo).forEach((b) => b.addEventListener("click", async () => {
      const c = todas.find((x) => x.id === b.dataset.gaEditar);
      const clientes = await api("GET", "clientes").catch(() => []);
      dialogo({ titulo: c.nome, corpo: `<div class="campos">${campo({ nome: "cliente_id", rotulo: "Cliente", tipo: "select", valor: c.cliente_id || "", opcoes: [["", "—"], ...clientes.map((x) => [x.id, x.nome])] })}
          ${campo({ nome: "meta_cpa", rotulo: "CPA alvo (R$)", tipo: "number", valor: c.meta_cpa ?? "" })}
          ${campo({ nome: "objetivo", rotulo: "Objetivo e observações (o que conta como conversão, campanhas que não pode mexer, sazonalidade)", tipo: "textarea", valor: c.objetivo, largo: true })}</div>`,
        acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Salvar", classe: "primario", enviar: true, acao: async (v) => { await api("POST", `googleads/contas/${c.id}`, v); desenhar(); } }] });
    }));
    $("#ga-analisar").disabled = !!estado.fazendo || !ativas.length;
  };
  $("#ga-analisar").addEventListener("click", async () => { try { const r = await api("POST", "googleads/analisar", {}); avisar(r.ok ? "Análise começou" : "Já tem uma análise rodando: espere terminar"); setTimeout(desenhar, 800); } catch (e) { avisar(e.message); } });
  $("#ga-sync").addEventListener("click", async () => { try { await api("POST", "googleads/sincronizar", {}); avisar("Contas atualizadas"); desenhar(); } catch (e) { avisar(e.message); } });
  $("#ga-config").addEventListener("click", () => dados && dialogo({
    titulo: "Google Ads",
    corpo: `<div class="campos">${campo({ nome: "agenda_ativa", rotulo: "Análise diária", tipo: "checkbox", valor: dados.config.agenda_ativa })}
      ${campo({ nome: "horario", rotulo: "Horário", tipo: "time", valor: dados.config.horario })}
      ${campo({ nome: "client_id", rotulo: "Trocar Client ID (vazio = manter)", largo: true })}${campo({ nome: "client_secret", rotulo: "Client secret", tipo: "password", largo: true })}</div>`,
    acoes: [
      ...(dados.conectado ? [{ texto: "Desconectar", classe: "esquerda", acao: async () => { await api("POST", "googleads/desconectar", {}); desenhar(); } }] : []),
      { texto: "Cancelar", acao: () => {} },
      { texto: "Salvar", classe: "primario", enviar: true, acao: async (v) => { await api("POST", "googleads/config", v); avisar("Salvo"); desenhar(); } }],
  }));
  await desenhar();
  timer = setInterval(() => {
    if (document.hidden || $("#dialogo").open) return;
    if (dados?.estado?.fazendo || dados?.aplicando || !dados?.conectado || Date.now() - (window.__gaVisto || 0) > 60000) { window.__gaVisto = Date.now(); desenhar().catch(() => {}); }
  }, 6000);
};

// ── Social: o Instagram da HAIZEN ───────────────────────────────────────────
const SOC_FORMATO = { reels: "Reels", carrossel: "Carrossel", estatico: "Estático", stories: "Stories" };
const SOC_STATUS = { ideia: "Ideia", aprovado: "Aprovado", produzindo: "Equipe produzindo", pronto: "Pronto para publicar", agendado: "Agendado", publicando: "Publicando…", publicado: "Publicado", erro: "Falhou" };
const SOC_DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"];

function cartaoPost(it) {
  const data = it.data ? new Date(`${it.data}T12:00`).toLocaleDateString("pt-BR", { weekday: "short", day: "2-digit", month: "2-digit" }) : "sem data";
  const acoes = {
    ideia: `<button class="botao" data-soc-descartar="${it.id}">Descartar</button><button class="botao" data-soc-editar="${it.id}">Editar</button><button class="botao primario" data-soc-aprovar="${it.id}">Aprovar e produzir</button>`,
    produzindo: it.trabalho_id ? `<a class="botao" href="#/agentes/${it.trabalho_id}">Ver na equipe</a>` : "",
    pronto: `<button class="botao" data-soc-editar="${it.id}">Editar</button><button class="botao" data-soc-agendar="${it.id}">Agendar</button><button class="botao primario" data-soc-publicar="${it.id}">Publicar agora</button>`,
    agendado: `<span class="sub soc-quando">Vai ao ar em ${it.publicar_em ? new Date(it.publicar_em * 1000).toLocaleString("pt-BR", { weekday: "short", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "—"}</span><button class="botao" data-soc-editar="${it.id}">Editar</button><button class="botao" data-soc-desagendar="${it.id}">Cancelar agendamento</button><button class="botao" data-soc-publicar="${it.id}">Publicar agora</button>`,
    publicado: it.permalink ? `<a class="botao" href="${esc(it.permalink)}" target="_blank" rel="noopener">Ver no Instagram</a>` : "",
    erro: `<button class="botao" data-soc-editar="${it.id}">Editar</button><button class="botao primario" data-soc-${it.arquivos.length ? "publicar" : "aprovar"}="${it.id}">Tentar de novo</button>`,
  }[it.status] || "";
  return `<article class="soc-post st-${esc(it.status)}">
    <div class="soc-post-topo"><span class="traf-tipo">${esc(SOC_FORMATO[it.formato] || it.formato)}</span><span class="sub">${esc(data)}${it.pilar ? ` · ${esc(it.pilar)}` : ""}</span><span class="soc-status">${esc(SOC_STATUS[it.status] || it.status)}</span></div>
    <h3>${esc(it.tema)}</h3>
    ${it.gancho ? `<p class="soc-gancho">“${esc(it.gancho)}”</p>` : ""}
    ${it.arquivos.length ? `<div class="soc-pecas">${it.arquivos.map((_, i) => `<span class="traf-peca-img" data-soc-peca="${it.id}:${i}"></span>`).join("")}</div>` : ""}
    <details class="traf-detalhes"><summary>Roteiro e legenda</summary><div class="md">${mdSimples(it.roteiro)}</div><p class="soc-legenda">${esc(it.legenda)}</p></details>
    ${it.status === "erro" && it.resultado ? `<p class="traf-estado erro">${esc(it.resultado)}</p>` : ""}
    <div class="traf-botoes">${acoes}</div></article>`;
}

async function hidratarSocial(caixa) {
  for (const el of $$("[data-soc-peca]:not([data-pronto])", caixa)) {
    el.dataset.pronto = "1";
    const [id, i] = el.dataset.socPeca.split(":");
    try {
      const r = await fetch(`/api/social/itens/${id}/arquivo?i=${i}`, { headers: { "X-Central": "1" } });
      if (!r.ok) throw new Error();
      const b = await r.blob(); const url = URL.createObjectURL(b);
      el.innerHTML = b.type.startsWith("video/") ? `<video src="${url}" muted playsinline controls></video>` : `<img src="${url}" alt="">`;
    } catch (_) { el.textContent = "sem prévia"; }
  }
}

const paraDataHoraLocal = (ts) => { if (!ts) return ""; const d = new Date(ts * 1000);
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`; };

function editarPost(it, recarregar) {
  const comPecas = it.id && ["pronto", "agendado", "erro"].includes(it.status) && (it.arquivos || []).length;
  // peças: {ref, nome, url?, i?} — ref é o caminho atual ou o id do arquivo enviado agora
  let pecas = comPecas ? it.arquivos.map((f, i) => ({ ref: f, nome: f.split(/[\\/]/).pop(), i })) : [];
  let mexeuPecas = false, enviando = 0;
  const desenharPecas = (caixa) => {
    caixa.innerHTML = pecas.map((p, k) => `<div class="soc-ed-peca" data-k="${k}">
        <span class="soc-ed-mini">${p.url ? (p.video ? `<video src="${p.url}" muted></video>` : `<img src="${p.url}" alt="">`) : ""}</span>
        <span class="soc-ed-nome">${k + 1}. ${esc(p.nome)}${p.enviando ? ` <small>enviando ${p.enviando}</small>` : ""}</span>
        <span class="soc-ed-botoes"><button type="button" class="botao pequeno" data-sobe="${k}" ${k ? "" : "disabled"} aria-label="Subir">↑</button>
        <button type="button" class="botao pequeno" data-desce="${k}" ${k < pecas.length - 1 ? "" : "disabled"} aria-label="Descer">↓</button>
        <button type="button" class="botao pequeno" data-tira="${k}" aria-label="Remover">Remover</button></span></div>`).join("")
      || '<p class="sub">Nenhuma peça: adicione pelo menos uma.</p>';
    const mover = (k, d) => { const [x] = pecas.splice(k, 1); pecas.splice(k + d, 0, x); mexeuPecas = true; desenharPecas(caixa); };
    $$("[data-sobe]", caixa).forEach((b) => b.addEventListener("click", () => mover(+b.dataset.sobe, -1)));
    $$("[data-desce]", caixa).forEach((b) => b.addEventListener("click", () => mover(+b.dataset.desce, 1)));
    $$("[data-tira]", caixa).forEach((b) => b.addEventListener("click", () => { pecas.splice(+b.dataset.tira, 1); mexeuPecas = true; desenharPecas(caixa); }));
  };
  const blocoPecas = comPecas ? `<div class="largo soc-ed-pecas-caixa"><span class="rotulo">Peças (na ordem do post)</span>
      <div id="soc-ed-pecas"></div>
      <label class="botao pequeno soc-ed-add">Adicionar ou trocar peça<input type="file" accept="image/png,image/jpeg,video/mp4,video/quicktime" multiple hidden id="soc-ed-arq"></label></div>` : "";
  const blocoQuando = comPecas ? campo({ nome: "quando", rotulo: it.status === "agendado" ? "Dia e hora da publicação" : "Agendar para (opcional)",
    tipo: "datetime-local", valor: it.status === "agendado" ? paraDataHoraLocal(it.publicar_em) : "", largo: true }) : "";
  dialogo({
    titulo: it.id ? (it.status === "agendado" ? "Editar post agendado" : "Editar post") : "Novo post",
    aoAbrir: (corpoDlg) => {
      const caixa = $("#soc-ed-pecas", corpoDlg);
      if (!caixa) return;
      desenharPecas(caixa);
      pecas.forEach(async (p) => {            // miniaturas das peças atuais
        try { const r = await fetch(`/api/social/itens/${it.id}/arquivo?i=${p.i}`, { headers: { "X-Central": "1" } });
          if (!r.ok) return; const b = await r.blob(); p.url = URL.createObjectURL(b); p.video = b.type.startsWith("video/"); desenharPecas(caixa); } catch (_) {}
      });
      $("#soc-ed-arq", corpoDlg).addEventListener("change", async (e) => {
        for (const arq of [...e.target.files]) {
          const p = { ref: "", nome: arq.name, url: URL.createObjectURL(arq), video: arq.type.startsWith("video/"), enviando: "0%" };
          pecas.push(p); mexeuPecas = true; enviando++; desenharPecas(caixa);
          try { const r = await enviarAnexo(arq, (x) => { p.enviando = `${x.pct}%`; desenharPecas(caixa); }); p.ref = r.id; p.enviando = ""; }
          catch (err) { pecas.splice(pecas.indexOf(p), 1); avisar(`${arq.name}: ${err.message}`); }
          enviando--; desenharPecas(caixa);
        }
        e.target.value = "";
      });
    },
    corpo: `<div class="campos">
      ${blocoQuando}
      ${blocoPecas}
      ${campo({ nome: "tema", rotulo: "Tema", valor: it.tema || "", largo: true, obrig: true })}
      ${campo({ nome: "formato", rotulo: "Formato", tipo: "select", opcoes: Object.entries(SOC_FORMATO), valor: it.formato || "carrossel" })}
      ${campo({ nome: "data", rotulo: "Data", tipo: "date", valor: it.data || "" })}
      ${campo({ nome: "gancho", rotulo: "Gancho (primeira frase/tela)", valor: it.gancho || "", largo: true })}
      ${campo({ nome: "roteiro", rotulo: "Roteiro (reels) ou texto das lâminas (carrossel)", tipo: "textarea", valor: it.roteiro || "", largo: true })}
      ${campo({ nome: "legenda", rotulo: "Legenda", tipo: "textarea", valor: it.legenda || "", largo: true })}
    </div>`,
    acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Salvar", classe: "primario", enviar: true, acao: async (v) => {
      if (enviando) throw new Error("espere as peças terminarem de enviar");
      if (comPecas && mexeuPecas) {
        if (!pecas.length) throw new Error("o post precisa de pelo menos uma peça");
        v.arquivos = pecas.map((p) => p.ref);
      }
      if (comPecas && it.status === "agendado" && !v.quando) throw new Error("escolha o dia e a hora (ou use Cancelar agendamento no cartão)");
      if (comPecas && it.status === "agendado" && v.quando === paraDataHoraLocal(it.publicar_em)) delete v.quando;
      if (it.id) await api("PATCH", `social/itens/${it.id}`, v); else await api("POST", "social/itens", v);
      avisar(v.quando ? "Salvo e agendado" : "Salvo"); recarregar();
    } }],
  });
}

function configSocial(dados, recarregar) {
  const c = dados.config;
  dialogo({
    titulo: "Social: configurações",
    corpo: `<div class="campos">
      ${campo({ nome: "dia", rotulo: "Dia da análise semanal", tipo: "select", opcoes: SOC_DIAS.map((d, i) => [i, d]), valor: c.dia })}
      ${campo({ nome: "horario", rotulo: "Horário", tipo: "time", valor: c.horario })}
      ${campo({ nome: "posts_semana", rotulo: "Posts por semana no calendário", tipo: "number", valor: c.posts_semana })}
      <div></div>
      ${campo({ nome: "whatsapp_ativo", rotulo: "Mandar o resumo semanal no meu WhatsApp (mesma conversa do Tráfego)", tipo: "checkbox", valor: c.whatsapp_ativo, largo: true })}
      ${campo({ nome: "token", rotulo: "Trocar o token do Instagram (deixe vazio para manter)", tipo: "password", largo: true })}
    </div>`,
    acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Salvar", classe: "primario", enviar: true, acao: async (v) => {
      if (v.token.trim()) await api("POST", "social/conectar", { token: v.token.trim() });
      await api("POST", "social/config", { dia: +v.dia, horario: v.horario, posts_semana: +v.posts_semana, whatsapp_ativo: v.whatsapp_ativo });
      avisar("Configurações salvas"); recarregar();
    } }],
  });
}

const META_PERMS = `<code>ads_management</code>, <code>ads_read</code>, <code>business_management</code>, <code>pages_show_list</code>, <code>pages_read_engagement</code>, <code>pages_manage_posts</code>, <code>instagram_basic</code>, <code>instagram_manage_insights</code>, <code>instagram_content_publish</code>`;
const META_PASSOS_TOKEN = `<ol><li>Primeiro, no <a href="https://developers.facebook.com/apps/" target="_blank" rel="noopener">painel do app</a> → <strong>Casos de uso</strong>, confira que estão adicionados "Gerenciar tudo na sua Página", "Gerenciar mensagens e conteúdo no Instagram" e "Criar e gerenciar anúncios". Em cada um, clique em <strong>Personalizar</strong> e adicione as permissões que faltarem (é isso que causa o erro "permission(s) … are not available").</li>
  <li>No <a href="https://business.facebook.com/settings/system-users" target="_blank" rel="noopener">Gerenciador de Negócios → Usuários do sistema</a>, crie um usuário do sistema <strong>Administrador</strong> (ou use o que já existe).</li>
  <li>Em <strong>Atribuir ativos</strong>, dê a ele a Página e o Instagram da HAIZEN e as contas de anúncios dos clientes, todos com <strong>controle total</strong>.</li>
  <li>Clique em <strong>Gerar novo token</strong>, escolha o app do Atlas, validade <strong>Nunca</strong> e marque: ${META_PERMS}.</li>
  <li>Cole aqui. O mesmo token passa a valer para a aba Social e para o Tráfego, criptografado só neste computador. Ele não vence: só para de valer se você apagar o usuário do sistema ou tirar o acesso dele.</li>
  <li>O token certo começa com <code>EAA</code> e é bem comprido. Não use o "Token do cliente" nem a "Chave secreta" das configurações do app.</li></ol>`;
const SOC_PASSOS_TOKEN = `<p class="sub">O Instagram da HAIZEN precisa ser conta profissional ligada à Página do Facebook da HAIZEN.</p>${META_PASSOS_TOKEN}`;

function trocarTokenSocial(recarregar) {
  dialogo({
    titulo: "Trocar o token do Instagram",
    corpo: `${SOC_PASSOS_TOKEN}<div class="campos"><label class="largo">Token novo<input type="password" name="token" autocomplete="off" required></label></div>
      <p class="sub">O Atlas confere com a Meta antes de trocar: se o token novo não funcionar, o atual continua guardado.</p>`,
    acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Conferir e trocar", classe: "primario", enviar: true, acao: async (v) => {
      const r = await api("POST", "social/conectar", { token: v.token.trim() });
      avisar(`Conectado: @${r.escolhida.username}`); recarregar();
    } }],
  });
}

ROTAS.social = async () => {
  main.innerHTML = `
    <div class="topo"><div><h1>Social</h1><p class="sub" id="soc-sub">O Instagram da HAIZEN: análise, ideias, produção e publicação.</p></div>
      <div class="traf-topo-botoes"><button class="botao" id="soc-token-topo">Trocar token</button><button class="botao" id="soc-config">Configurar</button><button class="botao" id="soc-novo">Novo post</button><button class="botao primario" id="soc-analisar">Analisar agora</button></div></div>
    <div id="soc-corpo"><p class="vazio">Carregando…</p></div>`;
  const corpo = $("#soc-corpo");
  let dados = null; let timer = null;
  const desenhar = async () => {
    if (!document.body.contains(corpo)) { clearInterval(timer); return; }
    dados = await api("GET", "social");
    const { config: c, estado, analise: an, itens, raiox } = dados;
    $("#soc-sub").textContent = dados.conectado ? `@${c.username} · análise toda ${SOC_DIAS[c.dia]} às ${c.horario}${c.token_vence ? ` · token vale até ${new Date(c.token_vence * 1000).toLocaleDateString("pt-BR")}` : " · token não vence"}. Nada é publicado sem o seu clique.` : "O Instagram da HAIZEN: análise, ideias, produção e publicação.";
    const fazendo = estado.fazendo ? `<div class="traf-faixa"><span class="traf-girando" aria-hidden="true"></span>${esc(estado.fazendo[0].toUpperCase() + estado.fazendo.slice(1))}… leva alguns minutos.</div>` : "";
    const erro = !estado.fazendo && estado.erro ? `<div class="traf-faixa erro">${esc(estado.erro)}</div>` : "";
    const vence = c.token_vence ? new Date(c.token_vence * 1000) : null;
    const diasVence = vence ? Math.ceil((vence - Date.now()) / 86400000) : null;
    const tokenRuim = /token|OAuth|venceu|revogad|permiss/i.test(estado.erro || "");
    const faltando = c.token_faltando || [];
    const faixaToken = dados.conectado && (tokenRuim || faltando.length || (diasVence !== null && diasVence <= 7))
      ? `<div class="traf-faixa erro">${faltando.length ? `O token não tem a(s) permissão(ões) <strong>${faltando.map(esc).join(", ")}</strong>: sem elas ${faltando.includes("instagram_content_publish") || faltando.includes("pages_manage_posts") ? "o Atlas não consegue publicar" : "parte da análise fica de fora"}.` : tokenRuim ? esc(estado.erro) : diasVence <= 0 ? "O token do Instagram venceu." : `O token do Instagram vence em ${diasVence} dia(s).`} <button class="botao" data-soc-token>Trocar token</button></div>` : "";
    if (!dados.conectado) {
      corpo.innerHTML = `${fazendo}${erro}<section class="bloco traf-conectar"><h2>Conectar o Instagram da HAIZEN</h2>
        <p>Pela API oficial da Meta, com o mesmo app que você criou para o Meta Ads. Uma vez só:</p>
        ${SOC_PASSOS_TOKEN}
        <div class="campos"><label class="largo">Token de acesso<input type="password" id="soc-token" autocomplete="off"></label></div>
        <div class="traf-botoes"><button class="botao primario" id="soc-conectar">Conectar</button></div></section>`;
      $("#soc-conectar").addEventListener("click", async () => {
        try { const r = await api("POST", "social/conectar", { token: $("#soc-token").value }); avisar(`Conectado: @${r.escolhida.username}`); desenhar(); } catch (e) { avisar(e.message); }
      });
      return;
    }
    const kpi = (rot, val) => `<div class="traf-kpi"><span>${rot}</span><strong>${val}</strong></div>`;
    const k = an?.kpis || {};
    const perfilHtml = an ? `<section class="bloco soc-perfil">
        <div class="soc-nota" style="--nota:${Math.max(0, Math.min(100, an.nota || 0))}"><strong>${an.nota ?? "—"}</strong><span>/100</span></div>
        <div class="soc-perfil-texto"><p class="sub">Análise de ${new Date(an.criado_em * 1000).toLocaleDateString("pt-BR")}</p><p>${esc(an.resumo)}</p>
          <div class="traf-kpis">${kpi("Seguidores", numBR(k.seguidores))}${kpi("Alcance médio/post", numBR(k.alcance_medio_post))}${kpi("Engajamento", k.taxa_engajamento_pct ? `${numBR(k.taxa_engajamento_pct, 1)}%` : "—")}${kpi("Salvamentos/post", numBR(k.salvamentos_medios, 1))}${kpi("Compartilh./post", numBR(k.compartilhamentos_medios, 1))}${kpi("Posts/semana", numBR(k.posts_por_semana, 1))}</div>
        </div>
        <div class="soc-criterios">${(an.criterios || []).map((x) => `<div class="uso-barra" title="${esc(x.comentario || "")}"><span>${esc(x.nome)}</span><div class="uso-trilho"><i style="width:${(x.nota || 0) * 10}%"></i></div><small>${x.nota}/10</small></div>`).join("")}</div>
        <div class="soc-melhorias"><h3>O que melhorar</h3><ul>${(an.melhorias || []).map((m) => `<li class="pri-${esc(m.prioridade)}"><strong>${esc(m.o_que)}</strong><span class="sub">${esc(m.como || "")}</span></li>`).join("")}</ul>
          ${an.bio_sugerida ? `<h3>Bio sugerida</h3><p class="soc-bio">${esc(an.bio_sugerida)}</p><button class="botao" id="soc-copiar-bio">Copiar bio</button>` : ""}
          <button class="botao" id="soc-relatorio">Relatório completo</button></div>
      </section>` : `<section class="bloco"><p class="vazio">Ainda sem análise. Clique em "Analisar agora".</p></section>`;
    const ativos = itens.filter((i) => i.status !== "publicado");
    const publicados = itens.filter((i) => i.status === "publicado").slice(-6);
    corpo.innerHTML = `${fazendo}${tokenRuim ? "" : erro}${faixaToken}${perfilHtml}
      <section class="traf-secao" style="margin-top:22px"><h2>Calendário</h2>
        ${ativos.length ? `<div class="soc-posts">${ativos.map(cartaoPost).join("")}</div>` : '<p class="vazio">Nenhum post planejado.</p>'}</section>
      ${publicados.length ? `<section class="traf-secao"><h2>Publicados</h2><div class="soc-posts">${publicados.map(cartaoPost).join("")}</div></section>` : ""}
      <section class="traf-secao"><h2>Raio-x de referências</h2>
        <div class="bloco soc-raiox-form"><label>Perfil e, se quiser, o link do post ou reels<input id="soc-alvo" placeholder="@perfil https://www.instagram.com/reel/..."></label><button class="botao primario" id="soc-raiox">Fazer raio-x</button></div>
        <div class="soc-raiox">${raiox.map((r) => { const d = r.dados || {}; return `<article class="bloco"><h3>${esc(d.titulo || r.alvo)} ${d.nota ? `<span class="selo">${d.nota}/10</span>` : ""}</h3>
          <p class="sub">@${esc(d.usuario || "")}${d.seguidores ? ` · ${numBR(d.seguidores)} seguidores` : ""}${d.link ? ` · <a href="${esc(d.link)}" target="_blank" rel="noopener">ver post</a>` : ""}</p>
          <dl class="soc-dl">${[["Gancho", d.gancho], ["Ritmo", d.ritmo], ["Estrutura", d.estrutura], ["Legenda", d.legenda], ["CTA", d.cta], ["Por que funcionou", d.por_que_funcionou]].filter(([, v]) => v).map(([t, v]) => `<dt>${t}</dt><dd>${esc(typeof v === "string" ? v : JSON.stringify(v))}</dd>`).join("")}</dl>
          ${(d.adaptacoes || []).length ? `<h4>Como adaptar para a HAIZEN</h4><ul class="soc-adapt">${d.adaptacoes.map((a, i) => `<li><span><strong>${esc(SOC_FORMATO[a.formato] || a.formato || "")}</strong> ${esc(a.tema || "")}</span><button class="botao" data-soc-adaptar="${r.id}:${i}">Pôr no calendário</button></li>`).join("")}</ul>` : ""}</article>`; }).join("")}</div>
      </section>`;
    const on = (sel, fn) => $$(sel, corpo).forEach((b) => b.addEventListener("click", () => fn(b)));
    const chamar = async (fn, msg) => { try { await fn(); if (msg) avisar(msg); desenhar(); } catch (e) { avisar(e.message); } };
    on("[data-soc-aprovar]", (b) => chamar(() => api("POST", `social/itens/${b.dataset.socAprovar}/aprovar`, {}), "Aprovado: a equipe vai produzir"));
    on("[data-soc-descartar]", (b) => chamar(() => api("POST", `social/itens/${b.dataset.socDescartar}/descartar`, {}), "Descartado"));
    on("[data-soc-desagendar]", async (b) => {
      if (!(await confirmarAcao("Cancelar o agendamento? O post volta para Pronto e não sai sozinho.", "Cancelar agendamento"))) return;
      chamar(() => api("POST", `social/itens/${b.dataset.socDesagendar}/desagendar`, {}), "Agendamento cancelado");
    });
    on("[data-soc-editar]", (b) => editarPost(dados.itens.find((i) => i.id === +b.dataset.socEditar), desenhar));
    on("[data-soc-publicar]", async (b) => {
      if (!(await confirmarAcao("Publicar agora no Instagram da HAIZEN?", "Publicar"))) return;
      chamar(() => api("POST", `social/itens/${b.dataset.socPublicar}/publicar`, {}), "Publicando…");
    });
    on("[data-soc-agendar]", (b) => dialogo({ titulo: "Agendar publicação", corpo: `<div class="campos">${campo({ nome: "quando", rotulo: "Dia e hora", tipo: "datetime-local", largo: true, obrig: true })}</div>`,
      acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Agendar", classe: "primario", enviar: true, acao: async (v) => { await api("POST", `social/itens/${b.dataset.socAgendar}/publicar`, { quando: v.quando }); avisar("Agendado"); desenhar(); } }] }));
    on("[data-soc-adaptar]", (b) => { const [r, i] = b.dataset.socAdaptar.split(":"); chamar(() => api("POST", `social/raiox/${r}/adaptar/${i}`, {}), "No calendário como ideia"); });
    $$("[data-soc-token]", corpo).forEach((b) => b.addEventListener("click", () => trocarTokenSocial(desenhar)));
    $("#soc-raiox", corpo)?.addEventListener("click", () => chamar(() => api("POST", "social/raiox", { alvo: $("#soc-alvo").value }), "Raio-x começou"));
    $("#soc-copiar-bio", corpo)?.addEventListener("click", async () => { try { await navigator.clipboard.writeText(an.bio_sugerida); avisar("Bio copiada"); } catch (_) { avisar("Não consegui copiar"); } });
    $("#soc-relatorio", corpo)?.addEventListener("click", () => dialogo({ titulo: "Relatório do Instagram", corpo: `<div class="md traf-relatorio">${mdSimples(an.relatorio || an.resumo)}</div>`, acoes: [{ texto: "Fechar", classe: "primario", acao: () => {} }] }));
    hidratarSocial(corpo);
    $("#soc-analisar").disabled = !!estado.fazendo;
  };
  $("#soc-analisar").addEventListener("click", async () => { try { await api("POST", "social/analisar", {}); avisar("Análise começou"); desenhar(); } catch (e) { avisar(e.message); } });
  $("#soc-novo").addEventListener("click", () => editarPost({}, desenhar));
  $("#soc-config").addEventListener("click", () => dados && configSocial(dados, desenhar));
  $("#soc-token-topo").addEventListener("click", () => trocarTokenSocial(desenhar));
  await desenhar();
  timer = setInterval(() => {
    if (document.hidden || $("#dialogo").open || document.activeElement?.id === "soc-alvo") return;
    if (dados?.estado?.fazendo || dados?.itens?.some((i) => ["produzindo", "publicando", "agendado"].includes(i.status))) desenhar().catch(() => {});
  }, 10000);
};

// ── Social: abas da social media operando (comentários, engajamento, referências, TikTok) ─────
const socialPosts = ROTAS.social;
const SOC_ABAS = [["posts", "Posts e calendário"], ["comentarios", "Comentários"], ["engajamento", "Engajamento do dia"],
  ["referencias", "Referências"], ["tiktok", "TikTok"]];
const SOC_TIPO = { elogio: "Elogio", duvida: "Dúvida", lead: "Pediu orçamento", reclamacao: "Reclamação", spam: "Spam", outro: "Outro" };
const socCopiar = async (texto) => { try { await navigator.clipboard.writeText(texto); return true; } catch (_) { return false; } };

function socAbas(ativa, op) {
  const pend = (op?.comentarios || []).filter((c) => c.status === "sugerido" || c.status === "novo").length;
  const lista = (op?.lista || []).filter((x) => x.status === "sugerido").length;
  return `<nav class="abas-seg" aria-label="Social">${SOC_ABAS.map(([k, n]) => `<button type="button" data-soc-aba="${k}" class="${k === ativa ? "ativa" : ""}">${n}${k === "comentarios" && pend ? ` <span class="selo-mini">${pend}</span>` : ""}${k === "engajamento" && lista ? ` <span class="selo-mini">${lista}</span>` : ""}</button>`).join("")}</nav>`;
}

ROTAS.social = async () => {
  let aba = "posts";
  try { aba = localStorage.getItem("soc-aba") || "posts"; } catch (e) {}
  if (!SOC_ABAS.some(([k]) => k === aba)) aba = "posts";
  const ligarAbas = () => $$("[data-soc-aba]").forEach((b) => b.addEventListener("click", () => {
    try { localStorage.setItem("soc-aba", b.dataset.socAba); } catch (e) {}
    ROTAS.social();
  }));
  if (aba === "posts") {
    await socialPosts();
    main.insertAdjacentHTML("afterbegin", socAbas("posts", null));
    ligarAbas();
    api("GET", "social").then((d) => { const n = $(".abas-seg"); if (n && d.operando) { n.outerHTML = socAbas("posts", d.operando); ligarAbas(); } }).catch(() => {});
    return;
  }
  main.innerHTML = `${socAbas(aba, null)}<div id="soc-op"><p class="vazio">Carregando…</p></div>`;
  ligarAbas();
  const corpo = $("#soc-op");
  let timer = null;
  const desenhar = async () => {
    if (!document.body.contains(corpo)) { clearTimeout(timer); return; }
    let d;
    try { d = await api("GET", "social"); } catch (e) { corpo.innerHTML = `<div class="traf-faixa erro">${esc(e.message)}</div>`; return; }
    const op = d.operando || {};
    const nav = $(".abas-seg"); if (nav) { nav.outerHTML = socAbas(aba, op); ligarAbas(); }
    const est = op.estado || {};
    const faixa = est.fazendo ? `<div class="traf-faixa"><span class="traf-girando" aria-hidden="true"></span>${esc(est.fazendo[0].toUpperCase() + est.fazendo.slice(1))}… leva alguns minutos.</div>`
      : est.erro ? `<div class="traf-faixa erro">${esc(est.erro)}${/manage_comments|permiss/i.test(est.erro) ? " Para ler e responder comentários, gere um token novo marcando também <strong>instagram_manage_comments</strong> (Posts e calendário → Trocar token)." : ""}</div>` : "";
    const semIg = !d.conectado && aba !== "tiktok" ? '<div class="traf-faixa">Conecte o Instagram da HAIZEN na aba Posts e calendário primeiro.</div>' : "";
    corpo.innerHTML = faixa + semIg + ({ comentarios: socComentarios, engajamento: socEngajamento, referencias: socReferencias, tiktok: socTikTok }[aba])(d, op);
    ligarSocial(corpo, aba, d, op, desenhar);
    clearTimeout(timer);
    timer = setTimeout(desenhar, est.fazendo ? 4000 : 30000);
  };
  desenhar();
};

function socComentarios(d, op) {
  const c = op.config || {};
  const fila = (op.comentarios || []);
  const cartao = (x) => `<article class="soc-com ${x.delicado ? "delicado" : ""}" data-com="${esc(x.id)}">
    <header><strong>@${esc(x.usuario)}</strong>${x.tipo ? ` <span class="tag">${esc(SOC_TIPO[x.tipo] || x.tipo)}</span>` : ""}${x.delicado ? ' <span class="tag tag-alerta">Delicado: responda você</span>' : ""}
      <span class="sub">${new Date(x.criado * 1000).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}</span></header>
    <p class="soc-com-texto">${esc(x.texto)}</p>
    <p class="sub">No post: ${esc((x.post || "").slice(0, 90))}${x.permalink ? ` · <a href="${esc(x.permalink)}" target="_blank" rel="noopener">abrir</a>` : ""}</p>
    ${x.status === "novo" ? '<p class="sub">Esperando o agente escrever a resposta.</p>' : ""}
    ${x.acao === "ocultar" ? '<p class="soc-spam">O agente acha que é spam. Ocultar esconde o comentário de todos (você ainda vê).</p>' : `<textarea rows="2" data-resposta>${esc(x.sugestao || "")}</textarea>`}
    ${x.erro ? `<p class="soc-erro">${esc(x.erro)}</p>` : ""}
    <div class="traf-botoes"><button class="botao" data-com-acao="ignorar">Ignorar</button>
      ${x.acao === "ocultar" ? '<button class="botao" data-com-acao="ocultar">Ocultar spam</button>' : '<button class="botao" data-com-acao="curtir">Só curtir</button><button class="botao primario" data-com-acao="responder">Curtir e responder</button>'}</div></article>`;
  const feitos = (op.respondidos || []).slice(0, 8).map((x) => `<li><span><strong>@${esc(x.usuario)}</strong>: ${esc(x.texto.slice(0, 70))}${x.resposta ? `<br><span class="sub">↳ ${esc(x.resposta.slice(0, 90))}</span>` : ""}</span><span class="meta">${esc({ respondido: "respondido", curtido: "curtido", oculto: "oculto" }[x.status] || x.status)}</span></li>`).join("");
  return `<div class="topo"><div><h1>Comentários</h1><p class="sub">Dos posts da HAIZEN. O agente classifica e escreve a resposta; você aprova. Responder também curte o comentário.</p></div>
      <div class="traf-topo-botoes"><button class="botao" data-soc="sincronizar">Buscar agora</button><button class="botao primario" data-soc="sugerir">Escrever respostas</button></div></div>
    <label class="soc-chave"><input type="checkbox" data-soc-sozinho ${c.responder_sozinho ? "checked" : ""}> Responder sozinho os simples (elogio e dúvida comum). Delicados, pedidos de orçamento e spam sempre esperam você.</label>
    ${fila.length ? `<div class="soc-coms">${fila.map(cartao).join("")}</div>` : '<p class="vazio">Nenhum comentário esperando. O Atlas confere a cada 15 minutos.</p>'}
    ${feitos ? `<section class="bloco"><h2>Feitos recentemente</h2><ul class="lista">${feitos}</ul></section>` : ""}`;
}

function socEngajamento(d, op) {
  const c = op.config || {};
  const lista = op.lista || [];
  const ig = lista.filter((x) => x.rede === "instagram"), tt = lista.filter((x) => x.rede === "tiktok");
  const usados = ig.filter((x) => x.status === "curtido" || x.status === "feito").length;
  const st = (x) => ({ sugerido: "", curtido: '<span class="tag tag-ok">Curtido</span>', feito: '<span class="tag tag-ok">Feito</span>', pulado: '<span class="tag">Pulado</span>', erro: '<span class="tag tag-alerta">Erro</span>' }[x.status] || "");
  const cartao = (x) => `<article class="soc-eng ${x.status !== "sugerido" && x.status !== "erro" ? "feito" : ""}" data-eng="${x.id}">
    <header><strong>${x.rede === "instagram" ? `@${esc(x.conta.replace(/^@/, ""))}` : `Buscar: ${esc(x.busca)}`}</strong> ${st(x)}</header>
    ${x.resumo ? `<p class="sub">${esc(x.resumo)}</p>` : ""}
    <p class="soc-eng-com">“${esc(x.comentario)}”</p>
    <p class="sub">Por quê: ${esc(x.motivo)}</p>${x.erro ? `<p class="soc-erro">${esc(x.erro)}</p>` : ""}
    <div class="traf-botoes">${x.status === "sugerido" || x.status === "erro" ? `<button class="botao" data-eng-acao="pular">Pular</button>
      ${x.rede === "instagram" ? '<button class="botao" data-eng-acao="curtir">Curtir</button>' : ""}
      <button class="botao primario" data-eng-abrir="${esc(x.link)}" data-eng-texto="${esc(x.comentario)}">${x.rede === "instagram" ? "Copiar comentário e abrir" : "Copiar e abrir no TikTok"}</button>
      <button class="botao" data-eng-acao="feito">Feito</button>` : ""}</div></article>`;
  return `<div class="topo"><div><h1>Engajamento do dia</h1><p class="sub">Poucos e bons: posts de referências, clientes e parceiros, com um comentário de verdade já escrito. Limite de ${c.engajamento_dia || 12} por dia para a conta ficar segura.</p></div>
      <div class="traf-topo-botoes"><button class="botao" data-soc="eng-config">Contas e hashtags</button><button class="botao primario" data-soc="montar">Montar lista agora</button></div></div>
    ${!(c.referencias || []).length ? '<div class="traf-faixa">Cadastre as contas de referência (clientes, parceiros, perfis do nicho e da região) em <strong>Contas e hashtags</strong>. A lista sai todo dia no horário da Social.</div>' : ""}
    <section class="bloco"><div class="bloco-topo"><h2>Instagram</h2><span class="sub">${usados} de ${c.engajamento_dia || 12} hoje</span></div>
      ${ig.length ? `<div class="soc-engs">${ig.map(cartao).join("")}</div>` : '<p class="vazio">Sem lista hoje ainda.</p>'}
      <p class="sub">Curtir vai pela API oficial. Comentar em post de outra conta não existe na API: o botão copia o comentário e abre o post para você colar.</p></section>
    <section class="bloco"><h2>TikTok</h2>${tt.length ? `<div class="soc-engs">${tt.map(cartao).join("")}</div>` : '<p class="vazio">Sem sugestões hoje ainda.</p>'}
      <p class="sub">O TikTok não tem API para curtir ou comentar: o agente diz o que buscar e como comentar, e você faz no app em poucos minutos.</p></section>`;
}

function socReferencias(d, op) {
  const m = op.mural;
  if (!m) return `<div class="topo"><div><h1>Referências</h1><p class="sub">O que mais engajou nas contas de referência, por que funcionou, tendências e ideias adaptadas para a HAIZEN. Sai toda semana junto com a análise.</p></div>
      <div class="traf-topo-botoes"><button class="botao primario" data-soc="mural">Montar mural agora</button></div></div><p class="vazio">Nenhum mural ainda.${!(op.config?.referencias || []).length ? " Cadastre as contas de referência em Engajamento do dia → Contas e hashtags." : ""}</p>`;
  const top = (m.top || []).map((p) => `<tr><td>@${esc(p.conta)}</td><td>${esc(p.data)}</td><td>${esc((p.produto || p.tipo || "").toLowerCase())}</td><td>${trdNumBR(p.taxa)}%</td><td>${p.link ? `<a href="${esc(p.link)}" target="_blank" rel="noopener">ver</a>` : ""}</td></tr>`).join("");
  return `<div class="topo"><div><h1>Referências</h1><p class="sub">Mural de ${new Date(m.criado_em * 1000).toLocaleDateString("pt-BR")}. Engajamento = (curtidas + comentários) ÷ seguidores.</p></div>
      <div class="traf-topo-botoes"><button class="botao primario" data-soc="mural">Montar de novo</button></div></div>
    ${(m.avisos || []).length ? `<div class="traf-faixa">${m.avisos.map(esc).join("<br>")}</div>` : ""}
    <div class="trd-duas">
      <section class="bloco"><h2>O que os melhores têm em comum</h2><ul>${(m.padroes || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></section>
      <section class="bloco"><h2>Tendências da semana</h2><ul>${(m.tendencias || []).map((t) => `<li><strong>${esc(t.rede)}:</strong> ${esc(t.o_que)}<br><span class="sub">Como usar: ${esc(t.como_usar)}</span></li>`).join("")}</ul></section>
    </div>
    <section class="bloco"><h2>Ideias para a HAIZEN</h2><div class="soc-ideias">${(m.ideias || []).map((i, k) => `<article class="soc-ideia"><span class="tag">${esc(i.formato || "")}</span> <strong>${esc(i.tema || "")}</strong><p>${esc(i.gancho || "")}</p><button class="botao pequeno" data-ideia="${k}">Levar para o calendário</button></article>`).join("")}</div></section>
    ${(m.destaques || []).length ? `<section class="bloco"><h2>Destaques</h2><ul class="lista">${m.destaques.map((x) => `<li><span>${esc(x.por_que)}</span>${x.link ? `<a class="meta" href="${esc(x.link)}" target="_blank" rel="noopener">ver post</a>` : ""}</li>`).join("")}</ul></section>` : ""}
    ${top ? `<section class="bloco"><h2>Posts que mais engajaram</h2><div class="tabela-caixa" style="border:0"><table><thead><tr><th>Conta</th><th>Data</th><th>Formato</th><th>Engajamento</th><th></th></tr></thead><tbody>${top}</tbody></table></div></section>` : ""}`;
}
const trdNumBR = (v) => (v == null ? "—" : (+v).toLocaleString("pt-BR", { maximumFractionDigits: 2 }));

function socTikTok(d, op) {
  const t = op.tiktok || {}, url = op.url_publica || "(endereço público do Atlas)";
  const passos = `<ol class="soc-passos">
      <li>Entre em <a href="https://developers.tiktok.com/" target="_blank" rel="noopener">developers.tiktok.com</a> com a conta da HAIZEN e crie um app (Manage apps → Connect an app).</li>
      <li>Em <strong>Products</strong>, adicione <strong>Login Kit</strong> e <strong>Content Posting API</strong> (pode deixar Direct Post desligado: o Atlas manda rascunhos).</li>
      <li>Em <strong>Login Kit → Redirect URI</strong>, cole: <code>${esc(url)}/tiktok/retorno</code></li>
      <li>Nos dados do app, use estes links: Termos <code>${esc(url)}/termos</code> · Privacidade <code>${esc(url)}/privacidade</code></li>
      <li>Escopos: <code>user.info.basic</code> e <code>video.upload</code>. Envie para revisão (o TikTok pede um vídeo mostrando o fluxo: conectar, mandar um rascunho e publicar no app).</li>
      <li>Copie o <strong>Client key</strong> e o <strong>Client secret</strong> e cole abaixo.</li></ol>`;
  const app = `<div class="campos">${campo({ nome: "client_key", rotulo: `Client key${t.app ? " (salvo; vazio = manter)" : ""}`, tipo: "password" })}
      ${campo({ nome: "client_secret", rotulo: `Client secret${t.app ? " (salvo; vazio = manter)" : ""}`, tipo: "password" })}
      ${campo({ nome: "contato", rotulo: "Contato da HAIZEN para as páginas de termos e privacidade (e-mail ou WhatsApp)", valor: t.contato || "", largo: true })}</div>
      <div class="traf-botoes"><button class="botao" data-tt="salvar">Salvar</button>${t.app ? '<button class="botao primario" data-tt="conectar">Conectar o TikTok</button>' : ""}</div>`;
  const videos = (d.itens || []).filter((i) => (i.arquivos || []).some((a) => /\.(mp4|mov)$/i.test(a)) && ["pronto", "agendado", "publicado"].includes(i.status));
  const cheio = (t.pendentes || 0) >= (t.limite_pendentes || 5);
  const TT_ST = { PROCESSING_UPLOAD: "TikTok processando…", PROCESSING_DOWNLOAD: "TikTok processando…", ENVIANDO: "TikTok processando…",
    SEND_TO_USER_INBOX: "TikTok entregou: esperando você publicar pela notificação", PUBLISH_COMPLETE: "Publicado", FAILED: "Recusado pelo TikTok" };
  const envios = (t.envios || []).map((e) => `<li class="tt-envio ${e.status === "FAILED" ? "falhou" : ""}"><span><strong>${esc(e.referencia || e.arquivo)}</strong> <span class="sub">${new Date(e.quando * 1000).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}</span>
      <br><span class="tt-st">${esc(TT_ST[e.status] || e.status)}${e.motivo ? `: ${esc(e.motivo)}` : ""}</span></span>
      ${["PUBLISH_COMPLETE", "FAILED"].includes(e.status) ? "" : `<button class="botao pequeno" data-tt-status="${esc(e.publish_id)}">Atualizar</button>`}</li>`).join("");
  if (!t.conectado) return `<div class="topo"><div><h1>TikTok</h1><p class="sub">Pela API oficial: os vídeos prontos vão como rascunho para o TikTok da HAIZEN e você publica no app.</p></div></div>
    <section class="bloco"><h2>Conectar o TikTok da HAIZEN</h2>${passos}${app}</section>`;
  return `<div class="topo"><div><h1>TikTok</h1><p class="sub">Conectado como <strong>${esc(t.usuario || "conta da HAIZEN")}</strong>. Os vídeos vão como rascunho para a caixa de entrada do TikTok: abra o app, ajuste som e capa e publique.</p></div>
      <div class="traf-topo-botoes"><button class="botao" data-tt="desconectar">Desconectar</button></div></div>
    <section class="bloco"><h2>Vídeos prontos <span class="selo-mini">${t.pendentes || 0} de ${t.limite_pendentes || 5} esperando no TikTok (24 h)</span></h2>
      ${cheio ? '<p class="tt-onde">O TikTok só guarda 5 vídeos esperando por conta a cada 24 h. Publique ou descarte os que estão na Caixa de entrada do app antes de mandar outro.</p>' : ""}${videos.length ? `<ul class="lista">${videos.map((i) => { const ja = (t.envios || []).find((e) => e.referencia === (i.tema || "").slice(0, 120) && e.status !== "FAILED");
      return `<li><span><strong>${esc(i.tema)}</strong> <span class="sub">${esc(i.formato)} · ${esc(i.status)}${ja ? ` · já enviado ${new Date(ja.quando * 1000).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}` : ""}</span></span><button class="botao pequeno ${ja ? "" : "primario"}" data-tt-enviar="${i.id}" ${cheio ? "disabled" : ""}>${ja ? "Mandar de novo" : "Mandar como rascunho"}</button>${i.legenda ? `<button class="botao pequeno" data-tt-legenda="${i.id}">Copiar legenda</button>` : ""}</li>`; }).join("")}</ul>` : '<p class="vazio">Nenhum vídeo pronto. Os reels aprovados no calendário aparecem aqui.</p>'}
      <p class="sub">O TikTok aceita até 5 rascunhos esperando a cada 24 h.</p></section>
    ${envios ? `<section class="bloco"><h2>Enviados</h2>
      <p class="tt-onde"><strong>Onde aparece no TikTok:</strong> não vai para Rascunhos. Quando o TikTok termina de processar, chega uma <strong>notificação na Caixa de entrada</strong> do app (em Notificações do sistema / atividade da conta). Toque nela: abre a edição com o vídeo para você ajustar e publicar. Use a conta que foi conectada e o app atualizado. <strong>A legenda não vai junto</strong> (o TikTok não aceita legenda nesse tipo de envio): o Atlas copia ela quando você manda, é só colar no campo de descrição.</p>
      <ul class="lista">${envios}</ul></section>` : ""}`;
}

function ligarSocial(corpo, aba, d, op, desenhar) {
  const tenta = async (f, ok) => { try { await f(); if (ok) avisar(ok); } catch (e) { avisar(e.message); } desenhar(); };
  $$("[data-soc]", corpo).forEach((b) => b.addEventListener("click", () => {
    const k = b.dataset.soc;
    if (k === "sincronizar") return tenta(async () => { const r = await api("POST", "social/comentarios/sincronizar", {}); avisar(`${r.novos} comentário(s) novo(s)`); });
    if (k === "sugerir") return tenta(() => api("POST", "social/comentarios/sugerir", {}), "O agente está escrevendo as respostas");
    if (k === "montar") return tenta(() => api("POST", "social/engajamento/montar", {}), "Montando a lista de hoje");
    if (k === "mural") return tenta(() => api("POST", "social/mural/montar", {}), "Montando o mural (leva alguns minutos)");
    if (k === "eng-config") {
      const c = op.config || {};
      dialogo({ titulo: "Contas e hashtags", corpo: `<div class="campos">
        ${campo({ nome: "referencias", rotulo: "Contas de referência, clientes e parceiros (@perfil, separados por vírgula). Precisam ser contas profissionais.", tipo: "textarea", valor: (c.referencias || []).map((x) => `@${x}`).join(", "), largo: true })}
        ${campo({ nome: "hashtags", rotulo: "Hashtags do nicho (a busca por hashtag precisa da revisão do app pela Meta)", valor: (c.hashtags || []).map((x) => `#${x}`).join(", "), largo: true })}
        ${campo({ nome: "nicho", rotulo: "Nicho e região (guia o agente)", valor: c.nicho || "", largo: true })}
        ${campo({ nome: "engajamento_dia", rotulo: "Interações por dia (3 a 25)", tipo: "number", valor: c.engajamento_dia || 12 })}</div>`,
        acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Salvar", classe: "primario", enviar: true, acao: async (v) => { await api("POST", "social/engajamento/config", { ...v, engajamento_dia: +v.engajamento_dia }); desenhar(); } }] });
    }
  }));
  $("[data-soc-sozinho]", corpo)?.addEventListener("change", (e) => tenta(() => api("POST", "social/engajamento/config", { responder_sozinho: e.target.checked }), e.target.checked ? "Ele responde sozinho só os simples" : "Tudo passa por você"));
  $$("[data-com-acao]", corpo).forEach((b) => b.addEventListener("click", () => {
    const art = b.closest("[data-com]"), id = art.dataset.com, acao = b.dataset.comAcao;
    if (acao === "ignorar") return tenta(() => api("POST", `social/comentarios/${encodeURIComponent(id)}/ignorar`, {}));
    const texto = $("[data-resposta]", art)?.value;
    b.disabled = true;
    tenta(() => api("POST", `social/comentarios/${encodeURIComponent(id)}/executar`, { acao, texto }), { responder: "Respondido", curtir: "Curtido", ocultar: "Ocultado" }[acao]);
  }));
  $$("[data-eng-acao]", corpo).forEach((b) => b.addEventListener("click", () => {
    const id = b.closest("[data-eng]").dataset.eng;
    b.disabled = true;
    tenta(() => api("POST", `social/engajamento/${id}/${b.dataset.engAcao}`, {}), { curtir: "Curtido", feito: "Anotado", pular: "" }[b.dataset.engAcao]);
  }));
  $$("[data-eng-abrir]", corpo).forEach((b) => b.addEventListener("click", async () => {
    const ok = await socCopiar(b.dataset.engTexto);
    window.open(b.dataset.engAbrir, "_blank", "noopener");
    avisar(ok ? "Comentário copiado: cole no post e depois toque em Feito" : "Abri o post; copie o comentário da tela");
  }));
  $$("[data-ideia]", corpo).forEach((b) => b.addEventListener("click", () => tenta(() => api("POST", `social/mural/ideias/${b.dataset.ideia}`, {}), "No calendário: aprove na aba Posts e calendário")));
  $$("[data-tt]", corpo).forEach((b) => b.addEventListener("click", async () => {
    const k = b.dataset.tt;
    if (k === "salvar") return tenta(() => api("POST", "social/tiktok/app", { client_key: $("[name=client_key]", corpo).value, client_secret: $("[name=client_secret]", corpo).value, contato: $("[name=contato]", corpo).value }), "Salvo");
    if (k === "conectar") { try { const r = await api("POST", "social/tiktok/conectar", {}); location.href = r.url; } catch (e) { avisar(e.message); } return; }
    if (k === "desconectar") { if (await confirmarAcao("Desconectar o TikTok? As chaves de acesso guardadas são apagadas.", "Desconectar")) tenta(() => api("POST", "social/tiktok/desconectar", {}), "Desconectado"); }
  }));
  const legendaDe = (id) => ((d.itens || []).find((v) => String(v.id) === String(id)) || {}).legenda || "";
  $$("[data-tt-legenda]", corpo).forEach((b) => b.addEventListener("click", async () => avisar(await socCopiar(legendaDe(b.dataset.ttLegenda)) ? "Legenda copiada: cole no TikTok antes de publicar" : "Não consegui copiar")));
  $$("[data-tt-enviar]", corpo).forEach((b) => b.addEventListener("click", async () => {
    const leg = legendaDe(b.dataset.ttEnviar), copiou = leg && await socCopiar(leg);
    b.disabled = true; b.textContent = "Enviando…";
    tenta(() => api("POST", `social/itens/${b.dataset.ttEnviar}/tiktok`, {}),
      `Enviado ao TikTok. Toque na notificação da Caixa de entrada para publicar.${copiou ? " A legenda já está copiada: cole no campo de descrição." : ""}`);
  }));
  $$("[data-tt-status]", corpo).forEach((b) => b.addEventListener("click", () => tenta(() => api("POST", `social/tiktok/status/${encodeURIComponent(b.dataset.ttStatus)}`, {}))));
}


// ── Sede: o prédio é a central; as telas abrem em janelas por cima dele ─────────────────
const NOMES_TELA = { sede: "Prédio", escritorio: "Projetos e equipe" };
function abrirJanela(tela) {
  document.body.classList.toggle("janela-aberta", tela !== "sede");
  const link = $(`.trilho nav a[data-rota="${tela}"] span`);
  $("#janela-titulo").textContent = NOMES_TELA[tela] || link?.textContent.trim() || "Atlas";
  if (tela !== "sede") main.scrollTop = 0;
}
ROTAS.sede = async () => { main.innerHTML = ""; sedeAtualizar().catch(() => {}); };

// Janela das telas: no computador dá para arrastar pela barra, puxar pelo canto e maximizar.
// O tamanho e a posição ficam guardados neste navegador. No celular ela ocupa a tela toda.
function janelaFlexivel() {
  const jan = $("#janela"), topo = $(".janela-topo", jan), bot = $("#janela-max");
  const celular = () => matchMedia("(max-width: 760px)").matches;
  const ler = () => { try { return JSON.parse(localStorage.getItem("janela-geo") || "null"); } catch (e) { return null; } };
  const gravar = (g) => { try { g ? localStorage.setItem("janela-geo", JSON.stringify(g)) : localStorage.removeItem("janela-geo"); } catch (e) {} };
  const limites = (g) => {
    const W = innerWidth, H = innerHeight - 90;               // não cobre a doca
    const w = Math.min(Math.max(g.w, 420), W - 16), h = Math.min(Math.max(g.h, 300), H - 8);
    return { x: Math.min(Math.max(g.x, 8), W - w - 8), y: Math.min(Math.max(g.y, 8), H - h), w, h };
  };
  const aplicar = (g) => {
    if (!g || celular()) { jan.classList.remove("solta"); Object.assign(jan.style, { left: "", top: "", width: "", height: "", bottom: "" }); return; }
    g = limites(g);
    jan.classList.add("solta");
    Object.assign(jan.style, { left: `${g.x}px`, top: `${g.y}px`, width: `${g.w}px`, height: `${g.h}px`, bottom: "auto" });
  };
  const atual = () => { const r = jan.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; };
  const maximizar = (sim) => {
    jan.classList.toggle("maxima", sim);
    bot.textContent = sim ? "❐" : "⤢";
    bot.title = sim ? "Voltar ao tamanho anterior" : "Maximizar (ou dê dois cliques na barra)";
    try { localStorage.setItem("janela-max", sim ? "1" : "0"); } catch (e) {}
  };
  try { if (localStorage.getItem("janela-max") === "1") maximizar(true); } catch (e) {}
  aplicar(ler());
  bot.addEventListener("click", () => maximizar(!jan.classList.contains("maxima")));
  topo.addEventListener("dblclick", (e) => { if (!e.target.closest("button")) maximizar(!jan.classList.contains("maxima")); });
  // arrastar pela barra de título
  topo.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || e.target.closest("button") || celular() || jan.classList.contains("maxima")) return;
    const ini = atual(), px = e.clientX, py = e.clientY;
    topo.setPointerCapture(e.pointerId);
    const mover = (ev) => aplicar({ ...ini, x: ini.x + ev.clientX - px, y: ini.y + ev.clientY - py });
    const soltar = () => { topo.removeEventListener("pointermove", mover); topo.removeEventListener("pointerup", soltar); gravar(atual()); };
    topo.addEventListener("pointermove", mover); topo.addEventListener("pointerup", soltar);
  });
  // puxar pelas bordas e cantos
  for (const lado of ["d", "b", "e", "db", "eb"]) {
    const al = document.createElement("span");
    al.className = `janela-alca alca-${lado}`; al.setAttribute("aria-hidden", "true");
    jan.appendChild(al);
    al.addEventListener("pointerdown", (e) => {
      if (celular() || jan.classList.contains("maxima")) return;
      e.preventDefault();
      const ini = atual(), px = e.clientX, py = e.clientY;
      al.setPointerCapture(e.pointerId);
      document.body.classList.add("redimensionando");
      const mover = (ev) => {
        const dx = ev.clientX - px, dy = ev.clientY - py, g = { ...ini };
        if (lado.includes("d")) g.w = ini.w + dx;
        if (lado.includes("e")) { g.w = ini.w - dx; g.x = ini.x + dx; }
        if (lado.includes("b")) g.h = ini.h + dy;
        aplicar(g);
      };
      const soltar = () => { al.removeEventListener("pointermove", mover); al.removeEventListener("pointerup", soltar);
        document.body.classList.remove("redimensionando"); gravar(atual()); };
      al.addEventListener("pointermove", mover); al.addEventListener("pointerup", soltar);
    });
  }
  // duplo clique numa alça: volta ao tamanho padrão
  jan.addEventListener("dblclick", (e) => { if (e.target.closest(".janela-alca")) { gravar(null); aplicar(null); } });
  addEventListener("resize", () => aplicar(ler()));
}

// Equipe e atividade: usados no prédio (sede) e na tela Escritório em pixel art.
function novoFeed() {
  const itens = [];
  const nomeDe = (a) => a.titulo || a.nome;
  const evento = (ts, cor, texto, id) => {
    if (itens.some((e) => e.texto === texto)) return;
    itens.push({ ts: ts || Date.now() / 1000, cor, texto, id });
    itens.sort((a, b) => b.ts - a.ts); itens.length = Math.min(itens.length, 30);
  };
  const titulo = (t) => t.titulo || (t.pedido || "").slice(0, 60);
  return {
    semear(d) {                               // o que já está acontecendo quando a tela abre
      for (const a of d.agentes) {
        if (a.atual) evento(a.atual.criado_em || a.atual.atualizado_em, "#9BC53D", `${nomeDe(a)} começou: ${titulo(a.atual)}`, a.atual.id);
        for (const t of a.aprovar || []) evento(t.atualizado_em, "#E8B23A", `${nomeDe(a)} entregou: ${titulo(t)} — aguardando você`, t.id);
        if (a.erro) evento(a.erro.atualizado_em, "#C2483B", `${nomeDe(a)} teve um erro em ${a.erro.titulo || "um trabalho"}`, a.erro.id);
        if (a.ultimo && !(a.aprovar || []).some((t) => t.id === a.ultimo.id)) evento(a.ultimo.atualizado_em, "#2F7F94", `${nomeDe(a)} concluiu: ${titulo(a.ultimo)}`, a.ultimo.id);
      }
    },
    comparar(velho, novo) {                   // o que mudou desde a última olhada
      const v = Object.fromEntries(velho.agentes.map((a) => [a.nome, a]));
      for (const a of novo.agentes) {
        const o = v[a.nome];
        if (!o) continue;
        if (a.atual && a.atual.id !== o.atual?.id) evento(null, "#9BC53D", `${nomeDe(a)} começou: ${titulo(a.atual)}`, a.atual.id);
        if (a.atual && o.atual && a.atual.id === o.atual.id && a.atual.atividade !== o.atual.atividade && a.atual.atividade !== "trabalhando")
          evento(null, "#9AA6A4", `${nomeDe(a)} está ${a.atual.atividade}`, a.atual.id);
        for (const t of a.aprovar || []) if (!(o.aprovar || []).some((x) => x.id === t.id)) evento(null, "#E8B23A", `${nomeDe(a)} entregou: ${titulo(t)} — aguardando você`, t.id);
        if (a.erro && a.erro.id !== o.erro?.id) evento(null, "#C2483B", `${nomeDe(a)} teve um erro em ${a.erro.titulo || "um trabalho"}`, a.erro.id);
        if (a.estado === "livre" && o.estado !== "livre") evento(null, "#9AA6A4", `${nomeDe(a)} terminou e foi para a copa`);
      }
    },
    html() {
      const quando = (ts) => {
        const m = Math.max(0, Math.round((Date.now() / 1000 - ts) / 60));
        return m < 1 ? "agora" : m < 60 ? `há ${m} min` : m < 1440 ? `há ${Math.round(m / 60)} h` : `há ${Math.round(m / 1440)} d`;
      };
      return itens.length ? itens.map((e) => `<li>${e.id ? `<a href="#" data-trab="${e.id}">` : "<span>"}
        <span class="esc-ponto" style="background:${e.cor}"></span><span>${esc(e.texto)}<small>${quando(e.ts)}</small></span>${e.id ? "</a>" : "</span>"}</li>`).join("")
        : '<li class="vazio">Sem novidades ainda.</li>';
    },
  };
}
function htmlEquipe(d) {
  const ordem = { trabalhando: 0, esperando_voce: 1, erro: 2, na_fila: 3, livre: 4 };
  const nomeDe = (a) => a.titulo || a.nome;
  return [...d.agentes].sort((x, y) => ordem[x.estado] - ordem[y.estado] || nomeDe(x).localeCompare(nomeDe(y))).map((a) => `<li><button type="button" data-agente="${esc(a.nome)}">
      <span class="esc-ponto" style="background:${EscritorioIso.COR_ESTADO[a.estado] || "#9AA6A4"}"></span>
      <span class="esc-nome">${esc(nomeDe(a))}</span>
      <span class="esc-estado">${esc(a.estado === "trabalhando" && a.atual?.atividade ? a.atual.atividade : EscritorioIso.ROTULO[a.estado] || a.estado)}${a.fila ? ` · ${a.fila} na fila` : ""}</span></button></li>`).join("");
}
function resumoEscritorio(d) {
  const n = (e) => d.agentes.filter((a) => a.estado === e).length;
  const aprovar = d.agentes.reduce((s, a) => s + a.aprovar.length, 0);
  const fila = d.agentes.reduce((s, a) => s + a.fila, 0);
  return [n("trabalhando") ? `${n("trabalhando")} trabalhando` : "Ninguém trabalhando agora",
    aprovar ? `${aprovar} ${aprovar === 1 ? "entrega esperando" : "entregas esperando"} você` : "", fila ? `${fila} na fila` : ""].filter(Boolean).join(" · ");
}
function suaMesa(d, recarregar) {
  const pend = (d?.agentes || []).flatMap((a) => (a.aprovar || []).map((t) => ({ ...t, quem: a.titulo || a.nome })));
  if (pend.length === 1) return abrirTrabalho(pend[0].id, recarregar);
  dialogo({
    titulo: "Sua mesa",
    corpo: pend.length ? `<p class="sub" style="margin-top:0">Entregas esperando a sua aprovação:</p>
      <ul class="lista">${pend.map((t) => `<li><a href="#" data-abrir="${t.id}">${esc(t.titulo || t.pedido.slice(0, 70))}</a><span class="meta">${esc(t.quem)}</span></li>`).join("")}</ul>`
      : '<p class="vazio">Nada esperando você agora. Bom trabalho!</p>',
    acoes: [{ texto: "Fechar", classe: "primario", acao: () => {} }],
    aoAbrir: (corpo) => $$("[data-abrir]", corpo).forEach((l) => l.addEventListener("click", (e) => { e.preventDefault(); abrirTrabalho(+l.dataset.abrir, recarregar); })),
  });
}

const SEDE = { esc: null, dados: null, feed: null, timer: null };
function iniciarSede() {
  if (!SEDE_ATIVA || SEDE.esc) return;
  SEDE.feed = novoFeed();
  SEDE.esc = EscritorioIso.criar($("#sede-canvas"), {
    aoAgente: (nome) => { const a = SEDE.dados?.agentes.find((x) => x.nome === nome); if (a) fichaAgente(a, sedeAtualizar); },
    aoVoce: () => suaMesa(SEDE.dados, sedeAtualizar),
    aoAtlas: () => { location.hash = "#/jarvis"; },
    aoArea: (rota) => { location.hash = `#/${rota}`; },
    fonte: '"Nunito", system-ui, sans-serif',
    temas: () => { try { return localStorage.getItem("temas") !== "off"; } catch (e) { return true; } },
    margem: () => {                       // o prédio se enquadra no espaço que os painéis e a doca deixam
      const celular = matchMedia("(max-width: 760px)").matches;
      const aberto = (id) => !$(`#${id}`).classList.contains("min");
      if (celular) return { topo: 44, baixo: 80 + (aberto("sede-equipe") || aberto("sede-atividade") ? 120 : 40) };
      return { esq: aberto("sede-equipe") ? 276 : 0, dir: aberto("sede-atividade") ? 306 : 0, topo: 52, baixo: 96 };
    },
  });
  $$("#sede [data-zoom]").forEach((b) => b.addEventListener("click", () => (+b.dataset.zoom ? SEDE.esc.zoom(+b.dataset.zoom) : SEDE.esc.centralizar())));
  const botTemas = $("#sede-temas");
  const marcarTemas = () => { let on = true; try { on = localStorage.getItem("temas") !== "off"; } catch (e) {} botTemas.setAttribute("aria-pressed", String(on)); botTemas.classList.toggle("desligado", !on); };
  marcarTemas();
  botTemas.addEventListener("click", () => {
    try { localStorage.setItem("temas", localStorage.getItem("temas") === "off" ? "on" : "off"); } catch (e) {}
    marcarTemas(); SEDE.esc.redesenharFundo();
  });
  $$("#sede [data-min]").forEach((b) => b.addEventListener("click", () => {
    const painel = b.closest(".sede-painel"); painel.classList.toggle("min");
    b.textContent = painel.classList.contains("min") ? "□" : "_";
    try { localStorage.setItem(`min-${painel.id}`, painel.classList.contains("min") ? "1" : ""); } catch (e) {}
    SEDE.esc.centralizar();
  }));
  $$("#sede .sede-painel").forEach((painel) => {
    let min = matchMedia("(max-width: 760px)").matches;
    try { const v = localStorage.getItem(`min-${painel.id}`); if (v !== null) min = v === "1"; } catch (e) {}
    if (min) { painel.classList.add("min"); $("[data-min]", painel).textContent = "□"; }
  });
  SEDE.esc.centralizar();
  $("#sede-equipe-lista").addEventListener("click", (e) => {
    const b = e.target.closest("[data-agente]"); if (!b) return;
    fichaAgente(SEDE.dados.agentes.find((a) => a.nome === b.dataset.agente), sedeAtualizar);
  });
  $("#sede-feed").addEventListener("click", (e) => {
    const l = e.target.closest("[data-trab]"); if (!l) return;
    e.preventDefault(); abrirTrabalho(+l.dataset.trab, sedeAtualizar);
  });
  const fechar = () => { location.hash = "#/sede"; };
  janelaFlexivel();
  $("#janela-fechar").addEventListener("click", fechar);
  $("#janela-predio").addEventListener("click", fechar);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && document.body.classList.contains("janela-aberta") && !document.querySelector("dialog[open]")) fechar();
  });
  const marca = $(".trilho .marca"); marca.href = "#/sede"; marca.setAttribute("aria-label", "Atlas, voltar ao prédio");
  SEDE.timer = setInterval(() => { if (!document.hidden) sedeAtualizar().catch(() => {}); }, 4000);
  sedeAtualizar().catch(() => {});
}
async function sedeAtualizar() {
  if (!SEDE.esc) return;
  const novo = await api("GET", "escritorio");
  if (SEDE.dados) SEDE.feed.comparar(SEDE.dados, novo); else SEDE.feed.semear(novo);
  SEDE.dados = novo;
  SEDE.esc.atualizar(novo);
  $("#sede-equipe-lista").innerHTML = htmlEquipe(novo);
  $("#sede-feed").innerHTML = SEDE.feed.html();
  $("#sede-resumo").textContent = resumoEscritorio(novo);
  document.body.classList.remove("carregando");
}
// Selos do menu também aparecem em cima do objeto de cada área no prédio
function sedeSelos() {
  if (!SEDE.esc) return;
  const m = {};
  $$(".trilho nav a[data-rota]").forEach((a) => {
    const s = $(".selo", a);
    if (s && !s.hidden && +s.textContent) m[a.dataset.rota] = +s.textContent;
  });
  SEDE.esc.selos(m);
}

ROTAS.escritorio = async () => {
  if (SEDE_ATIVA) return escritorioMesas();       // no prédio, esta janela mostra projetos e mesas
  let vista = "pixel";
  try { vista = localStorage.getItem("esc-vista") || "pixel"; } catch (e) {}
  if (vista === "mesas" || typeof EscritorioIso === "undefined") return escritorioMesas();
  return escritorioPixel();
};

// Escritório em pixel art (escritorio.js): a mesma informação das mesas, como um escritório vivo.
// Usa só GET /api/escritorio e as ações que já existem (ficha do agente, abrir trabalho, novo projeto).
async function escritorioPixel() {
  main.innerHTML = `
    <div class="topo"><div><h1>Escritório</h1><p class="sub" id="esc-resumo">Sua equipe da HAIZEN trabalhando agora.</p></div>
      <div class="acoes-topo"><button class="botao" id="esc-vista">Ver em mesas</button>
      <button class="botao primario" id="novo-projeto">Novo projeto</button></div></div>
    <div class="esc-pixel">
      <aside class="esc-lado" aria-label="Equipe"><h2>Equipe</h2><ul id="esc-equipe" class="esc-equipe"></ul></aside>
      <div class="esc-palco">
        <canvas id="esc-canvas" aria-label="Escritório da HAIZEN: clique num agente para ver o trabalho dele"></canvas>
        <div class="esc-zoom"><button class="botao" data-zoom="0.5" aria-label="Aproximar">+</button><button class="botao" data-zoom="-0.5" aria-label="Afastar">−</button>
          <button class="botao" data-zoom="0" aria-label="Enquadrar tudo">⤢</button></div>
        <p class="esc-dica">Arraste para mover · role para aproximar · clique num agente, na sua mesa, no Atlas ou no quadro</p>
      </div>
      <aside class="esc-lado" aria-label="Atividade"><h2>Atividade</h2><ol id="esc-feed" class="esc-feed"></ol></aside>
    </div>
    <section class="bloco" id="esc-projetos-bloco" style="margin-top:20px"><h2>Projetos</h2><div id="projetos" class="projetos"></div></section>`;
  let dados = null, antes = null;
  const feed = [];
  const nomeDe = (a) => a.titulo || a.nome;
  const quando = (ts) => {
    if (!ts) return "";
    const m = Math.max(0, Math.round((Date.now() / 1000 - ts) / 60));
    return m < 1 ? "agora" : m < 60 ? `há ${m} min` : m < 1440 ? `há ${Math.round(m / 60)} h` : `há ${Math.round(m / 1440)} d`;
  };
  const evento = (ts, cor, texto, id) => {
    if (feed.some((e) => e.texto === texto)) return;
    feed.unshift({ ts: ts || Date.now() / 1000, cor, texto, id });
    feed.sort((a, b) => b.ts - a.ts); feed.length = Math.min(feed.length, 30);
  };
  const semear = (d) => {                       // o que já está acontecendo quando a tela abre
    for (const a of d.agentes) {
      if (a.atual) evento(a.atual.criado_em || a.atual.atualizado_em, "#9BC53D", `${nomeDe(a)} começou: ${a.atual.titulo || a.atual.pedido.slice(0, 60)}`, a.atual.id);
      for (const t of a.aprovar || []) evento(t.atualizado_em, "#E8B23A", `${nomeDe(a)} entregou: ${t.titulo || t.pedido.slice(0, 60)} — aguardando você`, t.id);
      if (a.erro) evento(a.erro.atualizado_em, "#C2483B", `${nomeDe(a)} teve um erro em ${a.erro.titulo || "um trabalho"}`, a.erro.id);
      if (a.ultimo && !(a.aprovar || []).some((t) => t.id === a.ultimo.id)) evento(a.ultimo.atualizado_em, "#2F7F94", `${nomeDe(a)} concluiu: ${a.ultimo.titulo || a.ultimo.pedido.slice(0, 60)}`, a.ultimo.id);
    }
  };
  const comparar = (velho, novo) => {           // o que mudou desde a última olhada
    const v = Object.fromEntries(velho.agentes.map((a) => [a.nome, a]));
    for (const a of novo.agentes) {
      const o = v[a.nome];
      if (!o) continue;
      if (a.atual && a.atual.id !== o.atual?.id) evento(null, "#9BC53D", `${nomeDe(a)} começou: ${a.atual.titulo || a.atual.pedido.slice(0, 60)}`, a.atual.id);
      if (a.atual && o.atual && a.atual.id === o.atual.id && a.atual.atividade !== o.atual.atividade && a.atual.atividade !== "trabalhando")
        evento(null, "#9AA6A4", `${nomeDe(a)} está ${a.atual.atividade}`, a.atual.id);
      for (const t of a.aprovar || []) if (!(o.aprovar || []).some((x) => x.id === t.id)) evento(null, "#E8B23A", `${nomeDe(a)} entregou: ${t.titulo || t.pedido.slice(0, 60)} — aguardando você`, t.id);
      if (a.erro && a.erro.id !== o.erro?.id) evento(null, "#C2483B", `${nomeDe(a)} teve um erro em ${a.erro.titulo || "um trabalho"}`, a.erro.id);
      if (a.estado === "livre" && o.estado !== "livre") evento(null, "#9AA6A4", `${nomeDe(a)} terminou e foi para a copa`);
    }
  };
  const esc_ = EscritorioIso.criar($("#esc-canvas"), {
    aoAgente: (nome) => { const a = dados?.agentes.find((x) => x.nome === nome); if (a) fichaAgente(a, desenhar); },
    aoVoce: () => suaMesa(),
    aoAtlas: () => { location.hash = "#/jarvis"; },
    aoQuadro: () => $("#esc-projetos-bloco").scrollIntoView({ behavior: "smooth" }),
  });
  function suaMesa() {
    const pend = (dados?.agentes || []).flatMap((a) => (a.aprovar || []).map((t) => ({ ...t, quem: nomeDe(a) })));
    if (pend.length === 1) return abrirTrabalho(pend[0].id, desenhar);
    dialogo({
      titulo: "Sua mesa",
      corpo: pend.length ? `<p class="sub" style="margin-top:0">Entregas esperando a sua aprovação:</p>
        <ul class="lista">${pend.map((t) => `<li><a href="#" data-abrir="${t.id}">${esc(t.titulo || t.pedido.slice(0, 70))}</a><span class="meta">${esc(t.quem)}</span></li>`).join("")}</ul>`
        : '<p class="vazio">Nada esperando você agora. Bom trabalho!</p>',
      acoes: [{ texto: "Fechar", classe: "primario", acao: () => {} }],
      aoAbrir: (corpo) => $$("[data-abrir]", corpo).forEach((l) => l.addEventListener("click", (e) => { e.preventDefault(); abrirTrabalho(+l.dataset.abrir, desenhar); })),
    });
  }
  async function desenhar() {
    const novo = await api("GET", "escritorio");
    if (antes) comparar(antes, novo); else semear(novo);
    antes = dados = novo;
    esc_.atualizar(novo);
    const cores = Object.fromEntries(novo.agentes.map((a) => [a.nome, a.cor]));
    const ordem = { trabalhando: 0, esperando_voce: 1, erro: 2, na_fila: 3, livre: 4 };
    const lista = [...novo.agentes].sort((x, y) => ordem[x.estado] - ordem[y.estado] || nomeDe(x).localeCompare(nomeDe(y)));
    $("#esc-equipe").innerHTML = lista.map((a) => `<li><button type="button" data-agente="${esc(a.nome)}">
        <span class="esc-ponto" style="background:${EscritorioIso.COR_ESTADO[a.estado] || "#9AA6A4"}"></span>
        <span class="esc-nome">${esc(nomeDe(a))}</span>
        <span class="esc-estado">${esc(a.estado === "trabalhando" && a.atual?.atividade ? a.atual.atividade : EscritorioIso.ROTULO[a.estado] || a.estado)}${a.fila ? ` · ${a.fila} na fila` : ""}</span></button></li>`).join("");
    $("#esc-feed").innerHTML = feed.length ? feed.map((e) => `<li>${e.id ? `<a href="#" data-trab="${e.id}">` : "<span>"}
        <span class="esc-ponto" style="background:${e.cor}"></span><span>${esc(e.texto)}<small>${quando(e.ts)}</small></span>${e.id ? "</a>" : "</span>"}</li>`).join("")
      : '<li class="vazio">Sem novidades ainda.</li>';
    const n = (e) => novo.agentes.filter((a) => a.estado === e).length;
    const aprovar = novo.agentes.reduce((s, a) => s + a.aprovar.length, 0);
    const fila = novo.agentes.reduce((s, a) => s + a.fila, 0);
    $("#esc-resumo").textContent = [n("trabalhando") ? `${n("trabalhando")} trabalhando` : "Ninguém trabalhando agora",
      aprovar ? `${aprovar} ${aprovar === 1 ? "entrega esperando" : "entregas esperando"} você` : "", fila ? `${fila} na fila` : ""].filter(Boolean).join(" · ");
    $("#projetos").innerHTML = novo.projetos.length ? novo.projetos.map((p) => cartaoProjeto(p, cores)).join("")
      : '<p class="vazio">Nenhum projeto ainda. Clique em Novo projeto, ou diga ao Atlas: "abre um projeto para a Padaria Sol: site e campanha de lançamento".</p>';
    $$("#esc-equipe [data-agente]").forEach((b) => b.addEventListener("click", () => fichaAgente(novo.agentes.find((a) => a.nome === b.dataset.agente), desenhar)));
    $$("#esc-feed [data-trab], #projetos [data-trab]").forEach((b) => b.addEventListener("click", (e) => { e.preventDefault(); abrirTrabalho(+b.dataset.trab, desenhar); }));
    $$("[data-abrir-proj]").forEach((b) => b.addEventListener("click", () =>
      abrirNoDrive(() => api("POST", `projetos/${b.dataset.abrirProj}/pasta`, { abrir: true })).catch((e) => avisar(e.message))));
    $$("[data-pasta-proj]").forEach((b) => b.addEventListener("click", () => mudarPastaProjeto(novo.projetos.find((p) => p.id === +b.dataset.pastaProj), desenhar)));
    $$("[data-apagar-proj]").forEach((b) => b.addEventListener("click", async () => {
      if (!(await confirmarExclusao("Excluir este projeto, as etapas e os arquivos das entregas? Não dá para desfazer."))) return;
      try { await api("DELETE", `projetos/${b.dataset.apagarProj}`); avisar("Projeto excluído"); desenhar(); } catch (e) { avisar(e.message); }
    }));
    atualizarSelo();
  }
  $$("[data-zoom]").forEach((b) => b.addEventListener("click", () => (+b.dataset.zoom ? esc_.zoom(+b.dataset.zoom) : esc_.centralizar())));
  $("#novo-projeto").addEventListener("click", () => novoProjeto(desenhar));
  $("#esc-vista").addEventListener("click", () => { try { localStorage.setItem("esc-vista", "mesas"); } catch (e) {} esc_.destruir(); navegar(); });
  await desenhar();
  clearInterval(navegar.timer);
  navegar.timer = setInterval(() => { if (!$("#dialogo").open && !document.hidden) desenhar().catch(() => {}); }, 3000);
}

async function escritorioMesas() {
  main.innerHTML = `
    <div class="topo"><div><h1>Escritório</h1><p class="sub" id="esc-resumo">Sua equipe da HAIZEN trabalhando agora.</p></div>
      <div class="acoes-topo"><button class="botao" id="esc-vista">Ver o escritório</button>
      <button class="botao primario" id="novo-projeto">Novo projeto</button></div></div>
    <section class="chao" id="chao" aria-label="Mesas dos agentes"></section>
    <section class="bloco" style="margin-top:20px"><h2>Projetos</h2><div id="projetos" class="projetos"></div></section>`;
  let dados = null;
  const desenhar = async () => {
    dados = await api("GET", "escritorio");
    const cores = Object.fromEntries(dados.agentes.map((a) => [a.nome, a.cor]));
    const ordem = { trabalhando: 0, esperando_voce: 1, erro: 2, na_fila: 3, livre: 4 };
    const agentes = [...dados.agentes].sort((x, y) => (x.nome === "gerente" ? -1 : y.nome === "gerente" ? 1 : ordem[x.estado] - ordem[y.estado]));
    $("#chao").innerHTML = agentes.map(mesa).join("");
    const n = (e) => dados.agentes.filter((a) => a.estado === e).length;
    const aprovar = dados.agentes.reduce((s, a) => s + a.aprovar.length, 0);
    $("#esc-resumo").textContent = [n("trabalhando") ? `${n("trabalhando")} trabalhando` : "Ninguém trabalhando agora",
      aprovar ? `${aprovar} ${aprovar === 1 ? "entrega esperando" : "entregas esperando"} você` : "",
      dados.agentes.reduce((s, a) => s + a.fila, 0) ? `${dados.agentes.reduce((s, a) => s + a.fila, 0)} na fila` : ""].filter(Boolean).join(" · ");
    $("#projetos").innerHTML = dados.projetos.length ? dados.projetos.map((p) => cartaoProjeto(p, cores)).join("")
      : '<p class="vazio">Nenhum projeto ainda. Clique em Novo projeto, ou diga ao Atlas: "abre um projeto para a Padaria Sol: site e campanha de lançamento".</p>';
    $$("[data-agente]").forEach((b) => b.addEventListener("click", () => fichaAgente(dados.agentes.find((a) => a.nome === b.dataset.agente), desenhar)));
    $$("#projetos [data-trab]").forEach((b) => b.addEventListener("click", () => abrirTrabalho(+b.dataset.trab, desenhar)));
    $$("[data-abrir-proj]").forEach((b) => b.addEventListener("click", () =>
      abrirNoDrive(() => api("POST", `projetos/${b.dataset.abrirProj}/pasta`, { abrir: true })).catch((e) => avisar(e.message))));
    $$("[data-pasta-proj]").forEach((b) => b.addEventListener("click", () => mudarPastaProjeto(dados.projetos.find((p) => p.id === +b.dataset.pastaProj), desenhar)));
    $$("[data-apagar-proj]").forEach((b) => b.addEventListener("click", async () => {
      if (!(await confirmarExclusao("Excluir este projeto, as etapas e os arquivos das entregas? Não dá para desfazer."))) return;
      try { await api("DELETE", `projetos/${b.dataset.apagarProj}`); avisar("Projeto excluído"); desenhar(); } catch (e) { avisar(e.message); }
    }));
    atualizarSelo();
  };
  $("#novo-projeto").addEventListener("click", () => novoProjeto(desenhar));
  if (SEDE_ATIVA) $("#esc-vista").textContent = "Ver o prédio";
  $("#esc-vista").addEventListener("click", () => {
    if (SEDE_ATIVA) { location.hash = "#/sede"; return; }
    try { localStorage.setItem("esc-vista", "pixel"); } catch (e) {} navegar();
  });
  await desenhar();
  clearInterval(navegar.timer);
  navegar.timer = setInterval(() => { if (!$("#dialogo").open && !document.hidden) desenhar().catch(() => {}); }, 3000);
}

// ── Atlas (conversa por texto e voz) ─────────────────────────────────────
const JARVIS_NOMES = {
  haizen: "agentes da HAIZEN", central: "central", lembrar: "memória", buscar_memoria: "memória",
  open_app: "abrir app", computer_settings: "ajustes do PC", web_search: "pesquisa na web",
  reminder: "lembrete", weather_report: "clima", google_agenda: "agenda",
  computer_control: "teclado e mouse", browser_control: "navegador", file_controller: "arquivos",
  file_processor: "leitura de arquivo", code_helper: "código", dev_agent: "projeto de código",
  desktop_control: "área de trabalho", flight_finder: "voos", game_updater: "jogos",
  screen_task: "tarefa na tela", send_message: "mensagem", video_player: "vídeo",
  whatsapp_desktop_search: "contatos do WhatsApp", whatsapp_draft: "rascunho no WhatsApp",
  youtube_video: "YouTube",
  // As ferramentas do Claude (cérebro do Atlas).
  painel: "painel", listar: "consulta", registrar: "registro", atualizar: "alteração", excluir_registro: "exclusão",
  ficha_cliente: "ficha do cliente", agenda_eventos: "agenda", agenda_criar: "agenda", agenda_editar: "agenda",
  agenda_excluir: "agenda", agenda_horarios_livres: "agenda", whatsapp_conversas: "WhatsApp", whatsapp_ler: "WhatsApp",
  whatsapp_enviar: "WhatsApp", projeto_criar: "novo projeto", projetos: "projetos", trabalho_delegar: "agentes",
  trabalhos: "agentes", trabalho_ver: "agentes", trabalho_aprovar: "aprovação", trabalho_refazer: "nova versão",
  guia_da_marca: "guia da marca", guia_anotar: "guia da marca", computador_acoes: "PC", computador: "PC",
  Read: "leitura de arquivo", Glob: "pastas", Grep: "busca em arquivos", LS: "pastas", WebSearch: "pesquisa na web",
  WebFetch: "página da web", desligar: "desligar",
};

// Markdown simples das respostas do Claude: negrito, código, listas e parágrafos.
// O texto é escapado antes; só estas marcações viram HTML.
function mdSimples(texto) {
  const inline = (t) => esc(t)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/(^|[\s(])\*([^*\s][^*]*?)\*(?=[\s.,;:!?)]|$)/g, "$1<em>$2</em>");
  const blocos = [];
  let lista = null;
  for (const linha of String(texto || "").split("\n")) {
    const item = linha.match(/^\s*(?:[-*•]|\d+[.)])\s+(.*)$/);
    if (item) {
      const tipo = /^\s*\d/.test(linha) ? "ol" : "ul";
      if (!lista || lista.tipo !== tipo) { lista = { tipo, itens: [] }; blocos.push(lista); }
      lista.itens.push(inline(item[1]));
      continue;
    }
    lista = null;
    const tit = linha.match(/^#{1,4}\s+(.*)$/);
    if (tit) blocos.push(`<p><strong>${inline(tit[1])}</strong></p>`);
    else if (linha.trim()) blocos.push(`<p>${inline(linha)}</p>`);
  }
  return blocos.map((b) => (typeof b === "string" ? b : `<${b.tipo}>${b.itens.map((i) => `<li>${i}</li>`).join("")}</${b.tipo}>`)).join("");
}

async function apiBin(caminho, corpo) {
  const r = await fetch(`/api/${caminho}`, { method: "POST", headers: { "X-Central": "1", "Content-Type": "application/octet-stream" }, body: corpo });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.erro || `Erro ${r.status}`);
  return d;
}

async function tocar(texto) {
  const r = await fetch("/api/jarvis/falar", { method: "POST", headers: { "X-Central": "1", "Content-Type": "application/json" }, body: JSON.stringify({ texto }) });
  if (!r.ok) { const d = await r.json().catch(() => ({})); throw new Error(d.erro || "A voz não respondeu"); }
  const url = URL.createObjectURL(await r.blob());
  const som = new Audio(url);
  som.addEventListener("ended", () => URL.revokeObjectURL(url));
  JARVIS.som?.pause();
  JARVIS.som = som;
  const fim = new Promise((ok) => ["ended", "pause", "error"].forEach((ev) => som.addEventListener(ev, ok, { once: true })));
  await som.play();
  return fim;          // quem precisa (modo conversa) espera a fala terminar
}

// ── Modo conversa: ouve sem parar, responde em voz e volta a ouvir ───────────
// Detecta a fala pelo volume (com um piso de ruído que se ajusta ao ambiente).
// Enquanto transcreve e enquanto o Atlas fala, ignora o microfone, para não
// responder à própria voz.
const CONVERSA = { ligada: false, estado: "parado", ctx: null, fluxo: null, antes: [], segmento: [],
                   fala: 0, silencio: 0, piso: 0.008, aoFrase: null, aoEstado: null };

async function ligarConversa(aoFrase, aoEstado) {
  if (!navigator.mediaDevices?.getUserMedia) throw new Error("Este navegador não libera o microfone. No celular, abra pelo endereço https do Tailscale.");
  CONVERSA.fluxo = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
  CONVERSA.ctx = new AudioContext({ sampleRate: 16000 });
  await CONVERSA.ctx.audioWorklet.addModule("/microfone.js");
  const fonte = CONVERSA.ctx.createMediaStreamSource(CONVERSA.fluxo);
  const no = new AudioWorkletNode(CONVERSA.ctx, "microfone");
  Object.assign(CONVERSA, { ligada: true, antes: [], segmento: [], fala: 0, silencio: 0, aoFrase, aoEstado });
  mudarConversa("ouvindo");
  no.port.onmessage = (e) => blocoConversa(e.data);
  fonte.connect(no);
}

function desligarConversa() {
  CONVERSA.ligada = false;
  CONVERSA.fluxo?.getTracks().forEach((t) => t.stop());
  CONVERSA.ctx?.close().catch(() => {});
  CONVERSA.ctx = CONVERSA.fluxo = null;
  mudarConversa("parado");
}

function mudarConversa(estado) {
  CONVERSA.estado = estado;
  CONVERSA.aoEstado?.(estado);
}

function blocoConversa(bloco) {
  if (!CONVERSA.ligada || !["ouvindo", "gravando"].includes(CONVERSA.estado)) return;
  const taxa = CONVERSA.ctx.sampleRate;
  const dur = bloco.length / taxa;
  let soma = 0;
  for (const v of bloco) soma += v * v;
  const rms = Math.sqrt(soma / bloco.length);
  const limiar = Math.max(0.012, CONVERSA.piso * 3);
  if (CONVERSA.estado === "ouvindo") {
    CONVERSA.antes.push(bloco);
    if (CONVERSA.antes.length > Math.ceil(0.3 / dur)) CONVERSA.antes.shift();      // 300 ms antes da fala
    if (rms < limiar) { CONVERSA.piso = CONVERSA.piso * 0.995 + rms * 0.005; CONVERSA.fala = 0; return; }
    CONVERSA.fala += dur;
    if (CONVERSA.fala < 0.15) return;
    CONVERSA.segmento = CONVERSA.antes.slice();
    CONVERSA.silencio = 0;
    mudarConversa("gravando");
    return;
  }
  CONVERSA.segmento.push(bloco);
  CONVERSA.silencio = rms < limiar ? CONVERSA.silencio + dur : 0;
  const total = CONVERSA.segmento.length * dur;
  if (CONVERSA.silencio < 0.9 && total < 25) return;          // fim da frase: ~1 s de silêncio
  const blocos = CONVERSA.segmento;
  CONVERSA.segmento = [];
  CONVERSA.antes = [];
  mudarConversa("pensando");
  const pcm = new Int16Array(blocos.reduce((n, b) => n + b.length, 0));
  let i = 0;
  for (const b of blocos) for (const v of b) pcm[i++] = Math.max(-1, Math.min(1, v)) * 0x7fff;
  Promise.resolve(CONVERSA.aoFrase(pcm, taxa))
    .catch((e) => avisar(e.message))
    .finally(() => { if (CONVERSA.ligada) mudarConversa("ouvindo"); });
}

const JARVIS = { gravando: false, blocos: [], ctx: null, fluxo: null, som: null, ocupado: false };

async function comecarGravacao() {
  if (!navigator.mediaDevices?.getUserMedia) throw new Error("Este navegador não libera o microfone. No celular, abra pelo endereço https do Tailscale.");
  JARVIS.fluxo = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } });
  JARVIS.ctx = new AudioContext({ sampleRate: 16000 });
  await JARVIS.ctx.audioWorklet.addModule("/microfone.js");
  const fonte = JARVIS.ctx.createMediaStreamSource(JARVIS.fluxo);
  const no = new AudioWorkletNode(JARVIS.ctx, "microfone");
  JARVIS.blocos = [];
  no.port.onmessage = (e) => JARVIS.blocos.push(e.data);
  fonte.connect(no);
  JARVIS.gravando = true;
}

async function pararGravacao() {
  JARVIS.gravando = false;
  const taxa = JARVIS.ctx.sampleRate;
  JARVIS.fluxo.getTracks().forEach((t) => t.stop());
  await JARVIS.ctx.close();
  const total = JARVIS.blocos.reduce((n, b) => n + b.length, 0);
  const pcm = new Int16Array(total);
  let i = 0;
  for (const b of JARVIS.blocos) for (const v of b) pcm[i++] = Math.max(-1, Math.min(1, v)) * 0x7fff;
  JARVIS.blocos = [];
  if (total < taxa * 0.3) return "";
  return (await apiBin(`jarvis/ouvir?taxa=${taxa}`, pcm.buffer)).texto;
}

function balao(m) {
  const origem = m.origem === "janela" ? '<span class="msg-origem">pela janela de voz</span>' : "";
  if (m.papel === "usuario") {
    const { texto, ids } = separarAnexos(m.texto);
    return `<div class="msg eu">${texto ? `<p>${esc(texto)}</p>` : ""}${htmlAnexos(ids)}${origem}</div>`;
  }
  const acoes = (m.acoes || []).map((a) => JARVIS_NOMES[a] || a);
  const unicas = [...new Set(acoes)];
  return `<div class="msg ele"><div class="md">${mdSimples(m.texto)}</div>${unicas.length ? `<span class="msg-acoes">Usou: ${esc(unicas.join(", "))}</span>` : ""}${origem}</div>`;
}

function mostrarConfirmacao(c) {
  const el = $("#confirmacao");
  if (!el) return;
  if (!c) { el.hidden = true; return; }
  el.hidden = false;
  $("#conf-titulo").textContent = c.titulo + (c.detalhe ? `: "${c.detalhe}"` : "");
}

ROTAS.jarvis = async () => (PONTE ? jarvisNativo() : jarvisWeb());

const jarvisWeb = async () => {
  const [estado, hist] = await Promise.all([api("GET", "jarvis/estado"), api("GET", "jarvis/historico")]);
  const voz = lembrar("central.voz", true);
  main.innerHTML = `
    <div class="jarvis">
      <div class="topo"><div><h1>Atlas</h1><p class="sub">${esc(estado.onde)}${estado.modelo ? `, ${esc(estado.modelo)}` : ""}</p></div>
        <div class="jarvis-opcoes"><label class="voz-opcao"><input type="checkbox" id="voz"${voz ? " checked" : ""}${estado.voz ? "" : " disabled"}> Responder em voz</label>
        <label class="voz-opcao" title="No modo conversa, só responde quando a frase tiver o nome dele"><input type="checkbox" id="chamar"${lembrar("central.chamar", false) ? " checked" : ""}> Só quando eu disser "Atlas"</label>
        <button class="botao" id="limpar">Limpar conversa</button></div></div>
      <div class="confirmacao" id="confirmacao" role="alert" hidden>
        <span><strong>Confirmar no PC:</strong> <span id="conf-titulo"></span></span>
        <span class="confirmacao-acoes"><button class="botao" id="conf-nao">Cancelar</button><button class="botao primario" id="conf-sim">Confirmar</button></span>
      </div>
      <div class="conversa" id="conversa" aria-live="polite">${hist.length ? hist.map(balao).join("") : `
        <div class="boas-vindas"><p>Pergunte sobre o faturamento, peça uma proposta a um agente ou mande o PC fazer algo.</p>
          <div class="sugestoes">
            <button class="sugestao">Como está o financeiro deste mês?</button>
            <button class="sugestao">Quais tarefas estão atrasadas?</button>
            <button class="sugestao">Quais agentes eu tenho?</button>
          </div></div>`}</div>
      <form class="compositor" id="compositor">
        <button type="button" class="microfone" id="mic" aria-pressed="false" ${estado.ouvido ? "" : "disabled title=\"Ouvido não configurado\""}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 15a3 3 0 0 0 3-3V6a3 3 0 1 0-6 0v6a3 3 0 0 0 3 3Zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-2.08A7 7 0 0 0 19 12h-2Z" fill="currentColor"/></svg>
          <span id="mic-rotulo">Falar</span></button>
        <button type="button" class="botao conversa-botao" id="modo-conversa" aria-pressed="false" ${estado.ouvido ? "" : "disabled"}>Conversa</button>
        <button type="button" class="botao clipe" id="clipe" title="Enviar fotos, vídeos ou arquivos" aria-label="Anexar arquivos">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M16.5 6.5v10a4.5 4.5 0 0 1-9 0V5a3 3 0 0 1 6 0v10.5a1.5 1.5 0 0 1-3 0V6.5H9v9a3 3 0 0 0 6 0V5a4.5 4.5 0 0 0-9 0v11.5a6 6 0 0 0 12 0v-10h-1.5Z" fill="currentColor"/></svg></button>
        <div class="compositor-texto"><div id="anexos-chat" class="anexos-chat"></div>
        <textarea id="entrada" rows="1" placeholder="Escreva para o Atlas (pode arrastar ou colar fotos aqui)" aria-label="Mensagem para o Atlas"></textarea></div>
        <button class="botao primario" type="submit" id="enviar">Enviar</button>
      </form>
    </div>`;
  const conversa = $("#conversa");
  const rolar = () => { conversa.scrollTop = conversa.scrollHeight; };
  rolar();
  hidratarAnexos(conversa);
  const anexosChat = seletorAnexos($("#anexos-chat"), $(".jarvis"), { compacto: true });
  $("#clipe").addEventListener("click", () => anexosChat.abrir());
  mostrarConfirmacao(estado.confirmacao);

  // O que foi dito na janela de voz do PC aparece aqui sem recarregar.
  const ultima = (h) => (h.length ? h[h.length - 1].criado_em : 0);
  let vista = ultima(hist);
  clearInterval(JARVIS.sincronia);
  JARVIS.sincronia = setInterval(async () => {
    if (!document.body.contains(conversa)) { clearInterval(JARVIS.sincronia); return; }
    if (JARVIS.ocupado || document.hidden) return;
    try {
      const h = await api("GET", "jarvis/historico");
      if (ultima(h) === vista || JARVIS.ocupado) return;
      vista = ultima(h);
      conversa.innerHTML = h.map(balao).join("");
      hidratarAnexos(conversa);
      rolar();
    } catch (e) { /* PC ocupado ou sem rede: tenta de novo na próxima volta */ }
  }, 5000);

  const enviar = async (texto, porVoz = false, opcoes = {}) => {
    texto = texto.trim();
    if (anexosChat.enviando()) { avisar("Espere os arquivos terminarem de enviar."); return null; }
    const anexos = anexosChat.ids();
    if ((!texto && !anexos.length) || JARVIS.ocupado) return null;
    JARVIS.ocupado = true;
    anexosChat.limpar();
    $(".boas-vindas", conversa)?.remove();
    const marcas = anexos.map((id) => `\n[anexo:${id}]`).join("");
    conversa.insertAdjacentHTML("beforeend", balao({ papel: "usuario", texto: texto + marcas }) + '<div class="msg ele pensando" id="pensando"><p>Pensando…</p></div>');
    hidratarAnexos(conversa);
    rolar();
    $("#enviar").disabled = true;
    try {
      const r = await api("POST", "jarvis/mensagem", { texto, voz: porVoz, anexos });
      $("#pensando")?.remove();
      conversa.insertAdjacentHTML("beforeend", balao({ papel: "jarvis", texto: r.resposta, acoes: r.acoes }));
      rolar();
      vista = ultima(await api("GET", "jarvis/historico").catch(() => [])) || vista;
      mostrarConfirmacao(r.confirmacao);
      if (opcoes.falar !== false && $("#voz")?.checked) tocar(r.resposta).catch((e) => avisar(e.message));
      atualizarSelo();
      return r;
    } catch (e) {
      $("#pensando")?.remove();
      conversa.insertAdjacentHTML("beforeend", `<div class="msg ele erro-msg"><p>${esc(e.message)}</p></div>`);
      rolar();
      return null;
    } finally {
      JARVIS.ocupado = false;
      if ($("#enviar")) $("#enviar").disabled = false;
    }
  };

  const entrada = $("#entrada");
  entrada.addEventListener("input", () => { entrada.style.height = "auto"; entrada.style.height = `${Math.min(entrada.scrollHeight, 160)}px`; });
  entrada.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#compositor").requestSubmit(); } });
  $("#compositor").addEventListener("submit", (e) => { e.preventDefault(); const t = entrada.value; entrada.value = ""; entrada.style.height = "auto"; enviar(t); });
  $$(".sugestao", conversa).forEach((b) => b.addEventListener("click", () => enviar(b.textContent)));
  $("#voz").addEventListener("change", (e) => guardar("central.voz", e.target.checked));
  $("#limpar").addEventListener("click", async () => { await api("DELETE", "jarvis/historico"); ROTAS.jarvis(); });
  $("#conf-sim").addEventListener("click", async () => { await api("POST", "jarvis/confirmacao", { aceitar: true }); mostrarConfirmacao(null); avisar("Confirmado"); });
  $("#conf-nao").addEventListener("click", async () => { await api("POST", "jarvis/confirmacao", { aceitar: false }); mostrarConfirmacao(null); avisar("Cancelado"); });

  $("#chamar").addEventListener("change", (e) => guardar("central.chamar", e.target.checked));

  const botaoConversa = $("#modo-conversa");
  const ROTULOS = { ouvindo: "Ouvindo…", gravando: "Ouvindo você…", pensando: "Pensando…", falando: "Respondendo…" };
  const aoEstado = (estado) => {
    if (!document.body.contains(botaoConversa)) { desligarConversa(); return; }
    const ligada = estado !== "parado";
    botaoConversa.setAttribute("aria-pressed", String(ligada));
    botaoConversa.textContent = ligada ? `${ROTULOS[estado] || "Conversa"} (parar)` : "Conversa";
    $("#mic").disabled = ligada;
  };
  const aoFrase = async (pcm, taxa) => {
    if (pcm.length < taxa * 0.4) return;                         // estalo, não fala
    let texto = (await apiBin(`jarvis/ouvir?taxa=${taxa}`, pcm.buffer)).texto || "";
    if (!texto.trim()) return;
    if ($("#chamar")?.checked) {
      if (!/\bjarvis\b/i.test(texto)) return;                       // conversa de fundo
      texto = texto.replace(/^\W*(ei|ok|olá|oi)?\W*jarvis\W*/i, "") || texto;
    }
    const r = await enviar(texto, true, { falar: false });
    if (r?.resposta && CONVERSA.ligada) {
      mudarConversa("falando");
      await tocar(r.resposta).catch((e) => avisar(e.message));
    }
  };
  botaoConversa.addEventListener("click", async () => {
    if (CONVERSA.ligada) { desligarConversa(); return; }
    try {
      JARVIS.som?.pause();
      await ligarConversa(aoFrase, aoEstado);
      avisar("Modo conversa ligado. Fale normalmente; toque de novo para parar.");
    } catch (e) {
      desligarConversa();
      avisar(e.name === "NotAllowedError" ? "O navegador bloqueou o microfone. Libere nas permissões do site." : e.message);
    }
  });

  const mic = $("#mic");
  mic.addEventListener("click", async () => {
    try {
      if (!JARVIS.gravando) {
        JARVIS.som?.pause();
        await comecarGravacao();
        mic.setAttribute("aria-pressed", "true");
        $("#mic-rotulo").textContent = "Ouvindo… toque para enviar";
      } else {
        mic.setAttribute("aria-pressed", "false");
        mic.disabled = true;
        $("#mic-rotulo").textContent = "Transcrevendo…";
        const texto = await pararGravacao();
        mic.disabled = false;
        $("#mic-rotulo").textContent = "Falar";
        if (texto) enviar(texto, true); else avisar("Não ouvi nada. Fale um pouco mais perto do microfone.");
      }
    } catch (e) {
      JARVIS.gravando = false;
      mic.disabled = false;
      mic.setAttribute("aria-pressed", "false");
      $("#mic-rotulo").textContent = "Falar";
      avisar(e.message.includes("Permission") || e.name === "NotAllowedError" ? "O navegador bloqueou o microfone. Libere nas permissões do site." : e.message);
    }
  });

  // Confirmações que aparecem depois (uma ação do PC pedindo seu ok).
  navegar.timer = setInterval(async () => {
    try { mostrarConfirmacao((await api("GET", "jarvis/confirmacao")).confirmacao); } catch (_) { /* silencioso */ }
  }, 4000);
};

// ── versão nova no disco: avisar e reiniciar ────────────────────────────────
async function conferirVersao() {
  try {
    const v = await api("GET", "sistema/versao");
    $("#versao").hidden = !(v.desatualizado && v.pode_reiniciar);
    conferirVersao.pid = conferirVersao.pid || v.pid;
    if (v.servidor) $("#desligar-jarvis")?.setAttribute("hidden", "");
    const rodape = $(".trilho-rodape");
    if (v.servidor && rodape && !rodape.dataset.servidor) {
      rodape.dataset.servidor = "1";
      rodape.innerHTML = `No servidor · ${esc(v.email || "")} · <a href="/sair">Sair</a>`;
    }
  } catch (_) { /* central reiniciando ou fora do ar */ }
}

$("#versao-reiniciar").addEventListener("click", async () => {
  const botao = $("#versao-reiniciar");
  botao.disabled = true;
  botao.textContent = "Reiniciando…";
  try { await api("POST", "sistema/reiniciar"); } catch (e) { avisar(e.message); botao.disabled = false; botao.textContent = "Reiniciar agora"; return; }
  const antigo = conferirVersao.pid;
  for (let i = 0; i < 120; i++) {               // até 4 minutos (o modelo local demora a subir)
    await new Promise((ok) => setTimeout(ok, 2000));
    try {
      const v = await api("GET", "sistema/versao");
      if (v.pid !== antigo) { location.reload(); return; }
    } catch (_) { /* ainda subindo */ }
  }
  botao.disabled = false;
  botao.textContent = "Reiniciar agora";
  avisar("O Atlas não voltou sozinho. Abra de novo pelo atalho ou com py jarvis_web.py.");
});

// ── atualizações pelo GitHub e pacote de diagnóstico ───────────────────────
async function esperarReinicio(pidAntigo) {
  for (let i = 0; i < 300; i++) {               // até 10 minutos (espera agentes, backup, bibliotecas)
    await new Promise((ok) => setTimeout(ok, 2000));
    try {
      const v = await api("GET", "sistema/versao");
      if (v.pid !== pidAntigo) { location.reload(); return true; }
      const a = await api("GET", "sistema/atualizacao?buscar=0");
      const el = $("#sis-etapa");
      if (el) el.textContent = a.erro ? `Não deu: ${a.erro}` : (a.etapa || "trabalhando…");
      if (a.erro) return false;
    } catch (_) { /* reiniciando */ }
  }
  return false;
}

async function dialogoSistema() {
  let a;
  try { a = await api("GET", "sistema/atualizacao"); } catch (e) { avisar(e.message); return; }
  const novidades = a.novidades || [];
  const corpo = !a.disponivel
    ? `<p>${esc(a.motivo || "Atualização automática indisponível neste computador.")}</p>`
    : `${a.erro && !a.rodando ? `<p class="erro">${esc(a.erro)}</p>` : ""}
      <p>Versão instalada: <strong>${esc(a.atual || "")}</strong>${a.data ? ` · ${new Date(a.data).toLocaleString("pt-BR")}` : ""}</p>
      ${novidades.length ? `<p><strong>${novidades.length} ${novidades.length === 1 ? "novidade" : "novidades"} para instalar:</strong></p>
        <ul class="sis-novidades">${novidades.map((c) => `<li>${esc(c.titulo)} <span class="sub">${new Date(c.quando).toLocaleDateString("pt-BR")}</span></li>`).join("")}</ul>
        <p class="sub">Antes de atualizar o Atlas faz o backup do banco e espera os agentes terminarem. Depois reinicia sozinho (cerca de 1 minuto).</p>`
        : "<p>Este Atlas já está na versão mais nova.</p>"}
      <p id="sis-etapa" class="sub" role="status">${a.rodando ? esc(a.etapa || "atualizando…") : ""}</p>`;
  const acoes = [{ texto: "Fechar", acao: () => {} }];
  acoes.push({ texto: "Baixar diagnóstico", acao: async () => {
    const r = await fetch("/api/sistema/diagnostico", { headers: { "X-Central": "1" } });
    if (!r.ok) { avisar("Não consegui gerar o diagnóstico"); return; }
    const nome = decodeURIComponent((r.headers.get("Content-Disposition") || "").split("''")[1] || "jarvis-diagnostico.zip");
    const url = URL.createObjectURL(await r.blob());
    const link = Object.assign(document.createElement("a"), { href: url, download: nome });
    document.body.append(link); link.click(); link.remove();
    avisar("Diagnóstico salvo em Downloads: mande esse arquivo para o Claude");
  } });
  if (a.disponivel && a.anterior) acoes.push({ texto: `Voltar à versão ${a.anterior}`, acao: async () => {
    const pid = (await api("GET", "sistema/versao")).pid;
    await api("POST", "sistema/atualizar", { acao: "voltar" });
    avisar("Voltando à versão anterior…");
    if (!(await esperarReinicio(pid))) avisar("Não voltou sozinho: veja Atualizações e diagnóstico");
  } });
  if (a.disponivel && novidades.length) acoes.push({ texto: "Atualizar agora", classe: "primario", acao: async () => {
    const pid = (await api("GET", "sistema/versao")).pid;
    await api("POST", "sistema/atualizar", { acao: "atualizar" });
    avisar("Atualizando… a página recarrega sozinha quando terminar");
    if (!(await esperarReinicio(pid))) avisar("A atualização não terminou: abra Atualizações e diagnóstico para ver o motivo");
  } });
  dialogo({ titulo: "Atualizações e diagnóstico", corpo, acoes });
}
$("#abrir-sistema")?.addEventListener("click", dialogoSistema);

conferirVersao();
setInterval(conferirVersao, 60000);

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => { /* sem app instalável, a página funciona igual */ });
}

// ── WhatsApp ──────────────────────────────────────────────────────────────
const WA = { conversa: null, timer: null, auto: null, filtro: "todas", ocupado: false, n: 20, respostas: null };   // conversa: {contato, mensagens, cliente}

ROTAS.whatsapp = async () => {
  clearTimeout(WA.timer); clearInterval(WA.auto);
  main.innerHTML = `
    <div class="topo"><div><h1>WhatsApp</h1><p class="sub">Suas conversas do WhatsApp, aqui no Atlas. Abrir uma conversa a marca como lida. Nada é enviado sem o seu OK.</p></div>
      <div class="wa-topo-acoes"><button class="botao" id="wa-janela">Mostrar o WhatsApp Web</button><button class="botao" id="wa-atualizar">Atualizar</button></div></div>
    <div class="wa">
      <section class="bloco wa-lista">
        <div class="wa-lista-topo"><h2>Conversas</h2><span class="sub" id="wa-hora"></span></div>
        <input class="wa-busca" id="wa-busca" type="search" placeholder="Buscar conversa" aria-label="Buscar conversa">
        <div class="ind-periodos wa-filtros" role="group" aria-label="Filtro">
          ${[["todas", "Todas"], ["nao_lidas", "Não lidas"], ["clientes", "Clientes"]].map(([id, rot]) => `<button type="button" class="ind-chip" data-filtro="${id}" aria-pressed="${WA.filtro === id}">${rot}</button>`).join("")}</div>
        <div id="wa-lista"><p class="carregando">Abrindo o WhatsApp Web…</p></div>
        <form id="wa-abrir" class="wa-abrir"><input name="contato" placeholder="Abrir conversa pelo nome exato" aria-label="Nome do contato"><button class="botao" type="submit">Abrir</button></form>
      </section>
      <section class="bloco wa-conversa" id="wa-conversa"><p class="vazio">Escolha uma conversa para ler, responder, resumir ou transformar em tarefa e evento.</p></section>
    </div>`;
  const caixa = $("#wa-lista");
  const viva = () => document.body.contains(caixa);
  let conversas = [];
  const desenharLista = () => {
    const busca = ($("#wa-busca").value || "").trim().toLowerCase();
    const lista = conversas.filter((c) => (WA.filtro === "nao_lidas" ? c.nao_lidas : WA.filtro === "clientes" ? c.cliente : true)
      && (!busca || `${c.contato} ${c.previa} ${c.cliente?.nome || ""}`.toLowerCase().includes(busca)));
    caixa.innerHTML = lista.length ? `<ul class="wa-itens">${lista.map((c) => `
        <li><button type="button" data-contato="${esc(c.contato)}" class="${c.nao_lidas ? "tem-nao-lidas" : ""}${WA.conversa?.contato === c.contato ? " atual" : ""}"><span class="wa-nome">${esc(c.contato)}</span>${c.nao_lidas ? `<span class="selo">${c.nao_lidas}</span>` : "<span></span>"}
          <span class="wa-previa">${c.cliente ? `<span class="wa-tag">Cliente</span>` : ""}${esc(c.previa)}</span></button></li>`).join("")}</ul>`
      : `<p class="vazio">${conversas.length ? "Nenhuma conversa com esse filtro." : "Nenhuma conversa apareceu ainda. Clique em Atualizar em alguns segundos."}</p>`;
    $$("[data-contato]", caixa).forEach((b) => b.addEventListener("click", () => abrirConversaWa(b.dataset.contato)));
  };
  const carregarLista = async (silencioso = false) => {
    if (!silencioso) caixa.innerHTML = '<p class="carregando">Lendo as conversas…</p>';
    try {
      const r = await api("GET", "whatsapp/recentes");
      if (!viva()) return;
      conversas = r.conversas.sort((a, b) => (b.nao_lidas > 0) - (a.nao_lidas > 0));
      $("#wa-hora").textContent = `atualizado ${new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}`;
      desenharLista();
    } catch (e) { if (viva() && !silencioso) erroWa(e.message); }
  };
  const erroWa = (msg) => {
    caixa.innerHTML = `<p class="erro">${esc(msg)}</p><button class="botao" type="button" id="wa-tentar">Tentar de novo</button>`;
    $("#wa-tentar").addEventListener("click", conferir);
  };
  // Conectado? Pedindo QR? Ainda carregando? A tela acompanha até conectar.
  const conferir = async () => {
    clearTimeout(WA.timer);
    let e;
    try { e = await api("GET", "whatsapp/estado"); } catch (err) { e = { estado: "erro", erro: err.message }; }
    if (!viva()) return;
    if (e.estado === "ok") {
      await carregarLista();
      // A lista se atualiza sozinha enquanto a tela está aberta (sem abrir conversas: nada é marcado como lido).
      clearInterval(WA.auto);
      WA.auto = setInterval(() => { if (!viva()) { clearInterval(WA.auto); return; } if (!document.hidden && !WA.ocupado) carregarLista(true); }, 60000);
      return;
    }
    if (e.estado === "qr") {
      caixa.innerHTML = `<div class="wa-qr"><img alt="QR Code para conectar o WhatsApp" src="data:image/png;base64,${e.imagem}">
        <ol><li>No celular, abra o WhatsApp.</li><li>Toque em Configurações (ou ⋮) e depois em <strong>Aparelhos conectados</strong>.</li><li>Toque em <strong>Conectar um aparelho</strong> e aponte a câmera para este código.</li></ol>
        <p class="sub">O código muda a cada poucos segundos; esta tela acompanha sozinha.</p></div>`;
    } else if (e.estado === "carregando") {
      caixa.innerHTML = '<p class="carregando">Abrindo o WhatsApp Web… Na primeira vez pode levar até um minuto.</p>';
    } else { erroWa(e.erro || "Não consegui abrir o WhatsApp Web."); return; }
    WA.timer = setTimeout(() => { if (viva()) conferir(); }, e.estado === "qr" ? 4000 : 3000);
  };
  $("#wa-atualizar").addEventListener("click", conferir);
  $("#wa-janela").addEventListener("click", async () => { try { await api("POST", "whatsapp/janela", { mostrar: true }); } catch (e) { avisar(e.message); } });
  $("#wa-busca").addEventListener("input", desenharLista);
  $$("[data-filtro]").forEach((b) => b.addEventListener("click", () => {
    WA.filtro = b.dataset.filtro; $$("[data-filtro]").forEach((x) => x.setAttribute("aria-pressed", String(x === b))); desenharLista();
  }));
  $("#wa-abrir").addEventListener("submit", (e) => { e.preventDefault(); const n = e.target.contato.value.trim(); if (n) abrirConversaWa(n); });
  if (WA.conversa) desenharConversaWa();
  await conferir();
};

function msgWa(m) {
  if (m.tipo === "audio") {
    return `<div class="msg ${m.de === "eu" ? "eu" : "ele"} audio"><p><span class="msg-voz" aria-hidden="true">🎤</span> Mensagem de voz${m.duracao ? ` · ${esc(m.duracao)}` : ""}</p>
      ${m.transcricao ? `<p class="msg-transcricao">${esc(m.transcricao)}</p>` : `${m.erro_audio ? `<p class="msg-erro-audio">${esc(m.erro_audio)}</p>` : ""}<button class="botao mini" type="button" data-ouvir="${esc(m.id)}">${m.erro_audio ? "Tentar de novo" : "Transcrever"}</button>`}
      <span class="msg-acoes">${esc(m.hora)}</span></div>`;
  }
  return `<div class="msg ${m.de === "eu" ? "eu" : "ele"}${m.tipo === "midia" ? " midia" : ""}"><p>${esc(m.texto)}</p><span class="msg-acoes">${esc(m.hora)}</span></div>`;
}

async function abrirConversaWa(contato) {
  const caixa = $("#wa-conversa");
  caixa.innerHTML = `<p class="carregando">Abrindo a conversa com ${esc(contato)}…</p>`;
  try {
    if (WA.conversa?.contato !== contato) WA.n = 20;
    WA.ocupado = true;
    WA.conversa = await api("GET", `whatsapp/conversa?contato=${encodeURIComponent(contato)}&n=${WA.n}`);
    $$(".wa-itens [data-contato]").forEach((b) => { b.classList.toggle("atual", b.dataset.contato === contato); if (b.dataset.contato === contato) { b.classList.remove("tem-nao-lidas"); b.querySelector(".selo")?.remove(); } });
    desenharConversaWa();
  } catch (e) { caixa.innerHTML = `<p class="erro">${esc(e.message)}</p>`; }
  finally { WA.ocupado = false; }
}

function respostasRapidasWa() {
  const lista = WA.respostas || [];
  dialogo({
    titulo: "Respostas rápidas",
    corpo: `<p class="sub" style="margin-top:0">Textos que você usa sempre. Clicar num deles na conversa só preenche a resposta: você revisa antes de enviar.</p>
      <div class="wa-rr-edicao" id="wa-rr">${[...lista, { titulo: "", texto: "" }].map((r, i) => `<div class="campos wa-rr-linha">
        ${campo({ nome: `t${i}`, rotulo: "Nome", valor: r.titulo })}${campo({ nome: `x${i}`, rotulo: "Texto", tipo: "textarea", valor: r.texto, largo: true })}</div>`).join("")}</div>
      <p class="sub">Para apagar uma, deixe o nome vazio. Para criar, preencha a última linha.</p>`,
    acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Salvar", classe: "primario", enviar: true, acao: async (v) => {
      const novas = [];
      for (let i = 0; i <= lista.length; i++) if ((v[`t${i}`] || "").trim() && (v[`x${i}`] || "").trim()) novas.push({ titulo: v[`t${i}`], texto: v[`x${i}`] });
      WA.respostas = (await api("POST", "whatsapp/respostas", { respostas: novas })).respostas;
      avisar("Respostas salvas"); desenharConversaWa();
    } }],
  });
}

function desenharConversaWa() {
  const c = WA.conversa;
  const caixa = $("#wa-conversa");
  if (!c || !caixa) return;
  caixa.innerHTML = `
    <header class="wa-topo"><div><h2>${esc(c.contato)}</h2>${c.cliente ? `<a class="sub" href="#/clientes/${c.cliente.id}">Cliente da central: ${esc(c.cliente.nome)}</a>` : '<span class="sub">Não está nos clientes da central</span>'}</div>
      <div class="wa-topo-acoes"><button class="botao pequeno" type="button" id="wa-resumir">Resumir conversa</button><button class="botao pequeno" type="button" id="wa-recarregar">Atualizar</button></div></header>
    <div class="wa-resumo" id="wa-resumo" hidden></div>
    <div class="wa-msgs" id="wa-msgs">${c.mensagens.length >= WA.n && WA.n < 80 ? '<button class="botao pequeno wa-mais" type="button" id="wa-mais">Carregar mensagens anteriores</button>' : ""}${c.mensagens.map(msgWa).join("") || '<p class="vazio">Sem mensagens.</p>'}</div>
    ${c.mensagens.some((m) => m.tipo === "audio" && !m.transcricao) ? '<p class="wa-audios-aviso" id="wa-audios-aviso"><span class="traf-girando" aria-hidden="true"></span> <span class="sub">Transcrevendo os áudios aqui no PC para você (e o Atlas) responder certo…</span></p>' : ""}
    <div class="wa-acoes">
      <button class="botao" type="button" id="wa-sugerir">Sugerir resposta</button>
      <button class="botao" type="button" id="wa-tarefa">Criar tarefa</button>
      <button class="botao" type="button" id="wa-evento">Criar evento</button>
      <button class="botao" type="button" id="wa-livre">Ver disponibilidade</button>
    </div>
    <div class="wa-rapidas" id="wa-rapidas">${(WA.respostas || []).map((r, i) => `<button type="button" class="ind-chip" data-rapida="${i}" title="${esc(r.texto)}">${esc(r.titulo)}</button>`).join("")}<button type="button" class="ind-chip wa-rr-editar" id="wa-rr-editar">Editar respostas rápidas</button></div>
    <input class="wa-orientacao" id="wa-orientacao" placeholder="Orientação para a sugestão (opcional). Ex.: confirmar para quinta às 14h, tom mais formal" aria-label="Orientação para a sugestão">
    <form class="compositor" id="wa-compositor">
      <textarea id="wa-texto" rows="2" placeholder="Escreva a resposta para ${esc(c.contato)}" aria-label="Resposta"></textarea>
      <button class="botao primario" type="submit">Enviar</button>
    </form>`;
  const msgs = $("#wa-msgs");
  msgs.scrollTop = msgs.scrollHeight;
  const transcrever = async (b) => {
    const m = c.mensagens.find((x) => x.id === b.dataset.ouvir);
    if (!m || m.transcricao) return;
    b.disabled = true; b.textContent = "Ouvindo…";
    try {
      const r = await api("POST", "whatsapp/transcrever", { contato: c.contato, id: m.id });
      Object.assign(m, { transcricao: r.texto, texto: `[áudio] ${r.texto}`, erro_audio: "" });
    } catch (e) { m.erro_audio = e.message; }
    const el = b.closest(".msg");
    if (el) el.outerHTML = msgWa(m);
    ligarOuvir();
  };
  const ligarOuvir = () => $$("[data-ouvir]", msgs).forEach((b) => { if (!b.dataset.ligado) { b.dataset.ligado = "1"; b.addEventListener("click", () => transcrever(b)); } });
  ligarOuvir();
  // Os áudios são transcritos sozinhos ao abrir a conversa (os mais recentes primeiro),
  // para você ler e para a sugestão de resposta entender o que foi dito.
  const pendentes = $$("[data-ouvir]", msgs).reverse().slice(0, 8);
  const transcrevendo = (async () => {
    for (const b of pendentes) { if (WA.conversa !== c) return; await transcrever(b); }
    $("#wa-audios-aviso")?.remove();
  })();
  const dele = () => c.mensagens.filter((m) => m.de !== "eu").map((m) => m.texto);
  const resumo = () => dele().slice(-3).join("\n");
  $("#wa-sugerir").addEventListener("click", async (ev) => {
    const b = ev.currentTarget; b.disabled = true; b.textContent = pendentes.length ? "Ouvindo os áudios…" : "Pensando…";
    try {
      await transcrevendo;
      b.textContent = "Pensando…";
      $("#wa-texto").value = (await api("POST", "whatsapp/sugerir", { contato: c.contato, mensagens: c.mensagens, pedido: $("#wa-orientacao").value })).texto;
    }
    catch (e) { avisar(e.message); }
    finally { b.disabled = false; b.textContent = "Sugerir resposta"; }
  });
  $("#wa-resumir").addEventListener("click", async (ev) => {
    const b = ev.currentTarget, caixaR = $("#wa-resumo");
    b.disabled = true; b.textContent = pendentes.length ? "Ouvindo os áudios…" : "Resumindo…";
    try {
      await transcrevendo; b.textContent = "Resumindo…";
      const r = await api("POST", "whatsapp/resumir", { contato: c.contato, mensagens: c.mensagens });
      caixaR.innerHTML = `<div class="bloco-topo"><strong>Resumo</strong><button class="botao-icone" type="button" aria-label="Fechar resumo" id="wa-resumo-fechar">×</button></div><div class="md">${mdSimples(r.texto)}</div>`;
      caixaR.hidden = false;
      $("#wa-resumo-fechar").addEventListener("click", () => { caixaR.hidden = true; });
    } catch (e) { avisar(e.message); }
    finally { b.disabled = false; b.textContent = "Resumir conversa"; }
  });
  $("#wa-recarregar").addEventListener("click", () => abrirConversaWa(c.contato));
  $("#wa-mais")?.addEventListener("click", () => { WA.n = Math.min(80, WA.n + 20); abrirConversaWa(c.contato); });
  const desenharRapidas = () => {
    const alvo = $("#wa-rapidas");
    if (!alvo || WA.conversa !== c) return;
    alvo.innerHTML = (WA.respostas || []).map((x, i) => `<button type="button" class="ind-chip" data-rapida="${i}" title="${esc(x.texto)}">${esc(x.titulo)}</button>`).join("")
      + '<button type="button" class="ind-chip wa-rr-editar" id="wa-rr-editar">Editar respostas rápidas</button>';
    $$("[data-rapida]", alvo).forEach((b) => b.addEventListener("click", () => {
      const t = $("#wa-texto"); const r = WA.respostas[+b.dataset.rapida];
      t.value = t.value.trim() ? `${t.value.trim()}\n${r.texto}` : r.texto; t.focus();
    }));
    $("#wa-rr-editar", alvo).addEventListener("click", respostasRapidasWa);
  };
  desenharRapidas();
  if (!WA.respostas) api("GET", "whatsapp/respostas").then((r) => { WA.respostas = r.respostas; desenharRapidas(); }).catch(() => {});
  $("#wa-tarefa").addEventListener("click", () => editarTarefa({
    titulo: `${c.contato}: ${(dele()[dele().length - 1] || "").slice(0, 70)}`, cliente_id: c.cliente?.id ?? "",
    descricao: `Pedido pelo WhatsApp:\n${resumo()}`,
  }, () => avisar("Tarefa criada")));
  $("#wa-evento").addEventListener("click", () => criarEventoWa(c.contato, resumo()));
  $("#wa-livre").addEventListener("click", () => disponibilidadeWa(c.contato, resumo()));
  $("#wa-compositor").addEventListener("submit", async (e) => {
    e.preventDefault();
    const texto = $("#wa-texto").value.trim();
    if (!texto) return;
    if (!(await confirmarEnvio(c.contato, texto))) return;
    try {
      await api("POST", "whatsapp/enviar", { contato: c.contato, texto });
      avisar(`Enviado para ${c.contato}`);
      abrirConversaWa(c.contato);
    } catch (err) { avisar(err.message); }
  });
}

const confirmarEnvio = (contato, texto) => new Promise((ok) => {
  const d = document.createElement("dialog");
  d.className = "confirmar";
  d.innerHTML = `<p><strong>Enviar para ${esc(contato)}?</strong></p><p class="wa-previa-envio">${esc(texto)}</p>
    <div class="dialogo-acoes"><button class="botao" value="nao">Cancelar</button><button class="botao primario" value="sim">Enviar</button></div>`;
  document.body.appendChild(d);
  d.addEventListener("click", (e) => { const v = e.target.closest("button")?.value; if (v) { d.close(); ok(v === "sim"); } });
  d.addEventListener("close", () => { d.remove(); ok(false); });
  d.showModal();
});

function amanhaIso() { const d = new Date(Date.now() + 864e5); return new Date(d.getTime() - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10); }

function criarEventoWa(contato, resumo, pre = {}) {
  dialogo({
    titulo: "Novo evento no Google Agenda",
    corpo: `<div class="campos">
      ${campo({ nome: "titulo", rotulo: "Título", valor: pre.titulo || `${contato}`, largo: true, obrig: true })}
      ${campo({ nome: "dia", rotulo: "Dia", tipo: "date", valor: pre.dia || amanhaIso(), obrig: true })}
      ${campo({ nome: "inicio", rotulo: "Início", tipo: "time", valor: pre.inicio || "09:00", obrig: true })}
      ${campo({ nome: "fim", rotulo: "Fim", tipo: "time", valor: pre.fim || "10:00", obrig: true })}
      ${campo({ nome: "descricao", rotulo: "Descrição", tipo: "textarea", valor: `Pedido pelo WhatsApp (${contato}):\n${resumo}`, largo: true })}
    </div>`,
    acoes: [{ texto: "Cancelar", acao: () => {} },
      { texto: "Criar evento", classe: "primario", enviar: true, acao: async (v) => { await api("POST", "agenda/evento", v); avisar("Evento criado no Google Agenda"); } }],
  });
}

function disponibilidadeWa(contato, resumo) {
  dialogo({
    titulo: "Disponibilidade",
    corpo: `<div class="campos">${campo({ nome: "dia", rotulo: "Dia", tipo: "date", valor: amanhaIso(), largo: true })}</div><div id="wa-livres"><p class="carregando">Lendo o Google Agenda…</p></div>`,
    acoes: [{ texto: "Fechar", acao: () => {} }],
    aoAbrir: (corpo) => {
      const pintar = async () => {
        const dia = $("[name=dia]", corpo).value;
        const caixa = $("#wa-livres", corpo);
        caixa.innerHTML = '<p class="carregando">Lendo o Google Agenda…</p>';
        try {
          const r = await api("GET", `agenda/livre?dia=${dia}`);
          caixa.innerHTML = `<h3 class="wa-sub">Livre</h3>${r.livres.length ? `<ul class="wa-faixas">${r.livres.map(([a, b]) => `<li><span>${a} às ${b}</span><button type="button" class="botao" data-a="${a}" data-b="${b}">Marcar aqui</button></li>`).join("")}</ul>` : '<p class="vazio">Nada livre entre 8h e 19h.</p>'}
            <h3 class="wa-sub">Ocupado</h3>${r.ocupados.length ? `<ul class="wa-faixas">${r.ocupados.map((o) => `<li><span>${o.dia_todo ? "Dia todo" : `${o.ini} às ${o.fim}`}</span><span class="sub">${esc(o.titulo)}</span></li>`).join("")}</ul>` : '<p class="vazio">Nenhum compromisso.</p>'}`;
          $$("[data-a]", caixa).forEach((b) => b.addEventListener("click", () => {
            const fim = (() => { const [h, m] = b.dataset.a.split(":").map(Number); const t = h * 60 + m + 60; const lim = b.dataset.b; const s = `${String(Math.floor(t / 60)).padStart(2, "0")}:${String(t % 60).padStart(2, "0")}`; return s < lim ? s : lim; })();
            criarEventoWa(contato, resumo, { dia, inicio: b.dataset.a, fim });
          }));
        } catch (e) { caixa.innerHTML = `<p class="erro">${esc(e.message)}</p>`; }
      };
      $("[name=dia]", corpo).addEventListener("change", pintar);
      pintar();
    },
  });
}

// ── Ponte com a janela do Atlas ──────────────────────────────────────────
const ESTADOS = {
  LISTENING: ["ouvindo", "Ouvindo. Pode falar."],
  THINKING: ["pensando", "Pensando…"],
  SPEAKING: ["falando", "Respondendo"],
  MUTED: ["mudo", "Microfone desligado"],
  SLEEPING: ["dormindo", "Em espera"],
};
const PONTE_ESTADO = { desde: 0, linhas: [], ultimo: null };

function lerEstado(e) {
  if (e.agente === false) return ["desligado", "Atlas desligado"];
  if (e.mudo) return ESTADOS.MUTED;
  if (e.dormindo) return ESTADOS.SLEEPING;
  return ESTADOS[e.estado] || ["ouvindo", "Pronto"];
}

function pintarSistema(e) {
  const pilula = $("#mic-global");
  pilula.setAttribute("aria-pressed", String(!e.mudo));
  $("#mic-global-rotulo").textContent = e.mudo ? "Microfone desligado" : "Microfone ligado";
  const ligado = e.agente !== false;
  const bAg = $("#agente-jarvis");
  bAg.hidden = false;
  bAg.dataset.ligado = String(ligado);
  $("#agente-rotulo").textContent = ligado ? "Desligar só o Atlas" : "Ligar Atlas";
  bAg.title = ligado ? "Desliga a voz e a conversa do Atlas; a central, a agenda, o WhatsApp e os agentes continuam" : "Liga de novo a voz e a conversa do Atlas";
  pilula.hidden = !ligado;
  const [classe, texto] = lerEstado(e);
  const ponto = $("#nav-estado");
  ponto.hidden = false;
  ponto.dataset.estado = classe;
  ponto.title = texto;
}

async function lacoPonte() {
  for (;;) {
    try {
      const e = await api("GET", `janela/estado?desde=${PONTE_ESTADO.desde}`);
      for (const l of e.atividade) {
        PONTE_ESTADO.linhas.push(l.texto);
        PONTE_ESTADO.desde = l.id;
      }
      PONTE_ESTADO.linhas = PONTE_ESTADO.linhas.slice(-150);
      PONTE_ESTADO.ultimo = e;
      pintarSistema(e);
      if (NATIVO) NATIVO(e);
    } catch (_) { /* janela ocupada ou reiniciando: tenta de novo */ }
    await new Promise((ok) => setTimeout(ok, document.hidden ? 5000 : 1000));
  }
}

$("#agente-jarvis").addEventListener("click", async () => {
  const b = $("#agente-jarvis");
  const ligar = b.dataset.ligado === "false";
  b.disabled = true;
  try {
    await api("POST", "janela/agente", { ligado: ligar });
    pintarSistema({ ...(PONTE_ESTADO.ultimo || {}), agente: ligar });
    avisar(ligar ? "Ligando o Atlas…" : "Atlas desligado. O resto do sistema continua funcionando.");
  } catch (e) { avisar(e.message); }
  finally { b.disabled = false; }
});

$("#mic-global").addEventListener("click", async () => {
  const ligado = $("#mic-global").getAttribute("aria-pressed") !== "true";
  try {
    await api("POST", "janela/microfone", { ligado });
    pintarSistema({ ...(PONTE_ESTADO.ultimo || {}), mudo: !ligado });
  } catch (e) { avisar(e.message); }
});

const AJUSTES = [
  ["audio", "Áudio", "Microfone e alto-falante usados pelo Atlas"],
  ["memoria", "Memória", "O que o Atlas guardou sobre você"],
  ["motor", "Modelo e voz", "Qual modelo responde, como ele ouve e fala"],
  ["personalizar", "Aparência e nome", "Nome do assistente e cores do visual clássico"],
  ["plugins", "Plugins", "Ligar e desligar extensões"],
  ["plugins_ajustes", "Ajustes dos plugins", "Configurações de cada extensão"],
  ["remoto", "Controle pelo celular", "Código para usar o Atlas no celular"],
  ["classico", "Visual clássico", "Volta ao visual antigo, com o avatar (F9 alterna)"],
];
$("#abrir-ajustes").addEventListener("click", () => {
  dialogo({
    titulo: "Ajustes",
    corpo: `<ul class="lista-ajustes">${AJUSTES.map(([id, nome, desc]) =>
      `<li><button type="button" class="ajuste" data-ajuste="${id}"><strong>${esc(nome)}</strong><span>${esc(desc)}</span></button></li>`).join("")}</ul>`,
    acoes: [{ texto: "Fechar", acao: () => {} }],
    aoAbrir: (corpo) => $$(".ajuste", corpo).forEach((b) => b.addEventListener("click", async () => {
      try {
        await api("POST", "janela/ajuste", { nome: b.dataset.ajuste });
        $("#dialogo").close();
      } catch (e) { avisar(e.message); }
    })),
  });
});

// ── Tela Atlas com a janela nativa ───────────────────────────────────────
async function jarvisNativo() {
  const [e, hist] = await Promise.all([api("GET", "janela/estado"), api("GET", "jarvis/historico")]);
  const nome = e.nome || "Atlas";
  main.innerHTML = `
    <div class="jarvis nativo">
      <header class="jarvis-topo">
        <div class="orbe" id="orbe" aria-hidden="true"><i></i><i></i><i></i><i></i></div>
        <div class="jarvis-titulo"><h1>${esc(nome)}</h1><p class="sub" id="jarvis-estado" role="status">…</p></div>
        <div class="jarvis-acoes">
          <button class="botao" type="button" id="acordar" hidden>Acordar</button>
          <button class="botao" type="button" id="interromper" hidden>Interromper</button>
          <button class="botao" type="button" id="ver-registro" aria-expanded="false" aria-controls="registro">Registro</button>
        </div>
      </header>
      <div class="jarvis-corpo">
        <div class="conversa" id="conversa" aria-live="polite"></div>
        <aside class="registro" id="registro" hidden aria-label="Registro do Atlas"><ol id="registro-linhas"></ol></aside>
      </div>
      <form class="compositor" id="compositor">
        <textarea id="entrada" rows="1" placeholder="Fale ou escreva para o ${esc(nome)}" aria-label="Mensagem para o ${esc(nome)}"></textarea>
        <button class="botao primario" type="submit" id="enviar">Enviar</button>
      </form>
    </div>`;
  const conversa = $("#conversa");
  const rolar = () => { conversa.scrollTop = conversa.scrollHeight; };
  const vazio = `<div class="boas-vindas"><p>Fale com o ${esc(nome)} pelo microfone ou escreva aqui. Ele abre programas, mexe em arquivos, consulta a agenda e cuida do financeiro da HAIZEN.</p>
    <div class="sugestoes"><button class="sugestao" type="button">O que tenho na agenda hoje?</button><button class="sugestao" type="button">Como está o financeiro deste mês?</button><button class="sugestao" type="button">Abre o WhatsApp</button></div></div>`;
  let vista = hist.length ? hist[hist.length - 1].criado_em : 0;
  let aguardando = null;           // {desde, quando}: mensagem enviada esperando resposta
  const desenhar = (h) => {
    conversa.innerHTML = h.length ? h.map((m) => balao({ ...m, origem: "" })).join("") : vazio;
    if (aguardando) conversa.insertAdjacentHTML("beforeend", '<div class="msg ele pensando"><p>Pensando…</p></div>');
    $$(".sugestao", conversa).forEach((b) => b.addEventListener("click", () => enviar(b.textContent)));
    rolar();
  };
  desenhar(hist);

  const registro = $("#registro");
  const linhas = $("#registro-linhas");
  const pintarRegistro = () => {
    linhas.innerHTML = PONTE_ESTADO.linhas.slice(-80).map((l) => `<li>${esc(l.replace(/^SYS:\s*/, ""))}</li>`).join("");
    registro.scrollTop = registro.scrollHeight;
  };
  $("#ver-registro").addEventListener("click", (ev) => {
    registro.hidden = !registro.hidden;
    ev.currentTarget.setAttribute("aria-expanded", String(!registro.hidden));
    guardar("central.registro", !registro.hidden);
    if (!registro.hidden) pintarRegistro();
  });
  if (lembrar("central.registro", false)) $("#ver-registro").click();

  const enviar = async (texto) => {
    texto = (texto || "").trim();
    if (!texto) return;
    try {
      await api("POST", "janela/mensagem", { texto });
      aguardando = { quando: Date.now() };
      // Mostra na hora; o histórico de verdade chega com a resposta.
      $(".boas-vindas", conversa)?.remove();
      $(".pensando", conversa)?.remove();
      conversa.insertAdjacentHTML("beforeend", balao({ papel: "usuario", texto }) + '<div class="msg ele pensando"><p>Pensando…</p></div>');
      rolar();
    } catch (e) { avisar(e.message); }
  };
  const entrada = $("#entrada");
  entrada.addEventListener("input", () => { entrada.style.height = "auto"; entrada.style.height = `${Math.min(entrada.scrollHeight, 160)}px`; });
  entrada.addEventListener("keydown", (ev) => { if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); $("#compositor").requestSubmit(); } });
  $("#compositor").addEventListener("submit", (ev) => { ev.preventDefault(); const t = entrada.value; entrada.value = ""; entrada.style.height = "auto"; enviar(t); });
  $("#acordar").addEventListener("click", () => api("POST", "janela/acordar").catch((er) => avisar(er.message)));
  $("#interromper").addEventListener("click", () => api("POST", "janela/interromper").catch((er) => avisar(er.message)));

  const orbe = $("#orbe");
  const pintar = async (est) => {
    const [classe, texto] = lerEstado(est);
    orbe.dataset.estado = classe;
    $("#jarvis-estado").textContent = est.dormindo ? "Em espera. Diga a palavra de ativação ou toque em Acordar." : texto;
    $("#acordar").hidden = !est.dormindo;
    $("#interromper").hidden = !["THINKING", "SPEAKING"].includes(est.estado) || est.mudo;
    if (!registro.hidden) pintarRegistro();
    if (est.ultima && est.ultima !== vista) {
      vista = est.ultima;
      const h = await api("GET", "jarvis/historico").catch(() => null);
      if (h) {
        const ultima = h[h.length - 1];
        if (aguardando && ultima && ultima.papel === "jarvis") aguardando = null;
        desenhar(h);
      }
    } else if (aguardando && Date.now() - aguardando.quando > 240000) {
      aguardando = null;
      $(".pensando", conversa)?.remove();
      avisar("O Atlas não respondeu a tempo. Veja o Registro para saber o que aconteceu.");
    }
  };
  NATIVO = pintar;
  pintar(e);
}

$("#desligar-jarvis").addEventListener("click", async () => {
  const d = document.createElement("dialog");
  d.className = "confirmar";
  d.innerHTML = `<p><strong>Desligar tudo?</strong></p><p class="sub">A janela, a voz, a central, o WhatsApp e os agentes param. Para desligar só a voz do Atlas, use "Desligar só o Atlas". O que um agente estiver fazendo volta para a fila quando você abrir de novo pelo atalho da área de trabalho.</p>
    <div class="dialogo-acoes"><button class="botao" value="nao">Cancelar</button><button class="botao perigo" value="sim">Desligar</button></div>`;
  document.body.appendChild(d);
  const sim = await new Promise((ok) => {
    d.addEventListener("click", (e) => { const v = e.target.closest("button")?.value; if (v) { d.close(); ok(v === "sim"); } });
    d.addEventListener("close", () => { d.remove(); ok(false); });
    d.showModal();
  });
  if (!sim) return;
  try { await api("POST", "sistema/desligar"); } catch (e) { avisar(e.message); return; }
  clearInterval(navegar.timer);
  document.body.innerHTML = `<main class="desligado"><div><h1>Atlas desligado</h1><p>Para ligar de novo, use o atalho <strong>Atlas HAIZEN</strong> na área de trabalho.</p></div></main>`;
});

// ── avisos: agentes, perguntas, erros, tráfego ──────────────────────────────
const AVISOS = { ultimo: null, perguntou: false };
const NO_PC = ["127.0.0.1", "localhost", "[::1]"].includes(location.hostname);

function bip() {
  try {
    const ctx = new AudioContext();
    const o = ctx.createOscillator();
    const g = ctx.createGain();
    o.type = "sine"; o.frequency.value = 880;
    g.gain.setValueAtTime(0.0001, ctx.currentTime);
    g.gain.exponentialRampToValueAtTime(0.25, ctx.currentTime + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + 0.45);
    o.connect(g).connect(ctx.destination);
    o.start(); o.stop(ctx.currentTime + 0.5);
    o.onended = () => ctx.close();
  } catch (_) { /* sem áudio */ }
}

function mostrarAviso(a) {
  const caixa = $("#avisos-caixa") || (() => {
    const c = document.createElement("div");
    c.id = "avisos-caixa"; c.className = "avisos-caixa"; c.setAttribute("aria-live", "polite");
    document.body.appendChild(c); return c;
  })();
  const el = document.createElement("button");
  el.className = `aviso-card tipo-${a.tipo}`;
  el.innerHTML = `<strong>${esc(a.titulo)}</strong>${a.texto ? `<span>${esc(a.texto)}</span>` : ""}`;
  el.addEventListener("click", () => { if (a.link) location.hash = a.link; el.remove(); });
  caixa.appendChild(el);
  setTimeout(() => el.remove(), 12000);
  // No PC o Windows já toca o som; no celular (ou outro aparelho) toca aqui.
  if (!NO_PC) bip();
  if (document.hidden && "Notification" in window && Notification.permission === "granted") {
    try { const n = new Notification(`Atlas: ${a.titulo}`, { body: a.texto || "", tag: `haizen-${a.id}` }); n.onclick = () => { window.focus(); if (a.link) location.hash = a.link; }; } catch (_) { /* ignora */ }
  }
}

async function lacoAvisos() {
  try {
    const r = await api("GET", `notificacoes?desde=${AVISOS.ultimo ?? 0}`);
    if (AVISOS.ultimo === null) AVISOS.ultimo = r.ultimo;     // a primeira olhada só marca onde parou
    else {
      for (const a of [...r.avisos].reverse()) if (a.id > AVISOS.ultimo) mostrarAviso(a);
      AVISOS.ultimo = Math.max(AVISOS.ultimo, r.ultimo);
      if (r.avisos.length) atualizarSelo();
    }
  } catch (_) { /* tenta de novo */ }
  setTimeout(lacoAvisos, 12000);
}

// O navegador só pede permissão de notificação depois de um clique seu.
document.addEventListener("click", () => {
  if (AVISOS.perguntou || !("Notification" in window) || Notification.permission !== "default") return;
  AVISOS.perguntou = true;
  Notification.requestPermission().catch(() => {});
}, { once: false });

// ── Uso do Claude ───────────────────────────────────────────────────────────
const ORIGEM_USO = { jarvis: "Atlas (conversa)", agente: "Agentes", trafego: "Gestor de tráfego", social: "Social (Instagram)" };
const fmtTokens = (n) => (n >= 1e6 ? `${(n / 1e6).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} mi` : n >= 1e3 ? `${Math.round(n / 1e3).toLocaleString("pt-BR")} mil` : String(n));
const fmtUsd = (v) => `US$ ${(+v || 0).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

// ── Skills dos agentes ────────────────────────────────────────────────────
// ── Ao vivo: a peça nascendo enquanto o agente trabalha ───────────────────
const avTempo = (s) => { s = Math.max(0, Math.round(s)); return s < 60 ? `${s} s` : s < 3600 ? `${Math.floor(s / 60)} min` : `${Math.floor(s / 3600)} h ${Math.floor(s % 3600 / 60)} min`; };
ROTAS.aovivo = async (param) => {
  clearInterval(navegar.timer);
  main.innerHTML = `<div class="topo"><div><h1>Ao vivo</h1><p class="sub" id="av-sub"></p></div>
      <div class="acoes-topo"><select id="av-qual" aria-label="Qual trabalho"></select><button class="botao" id="av-abrir" hidden>Abrir trabalho</button></div></div>
    <div class="av" hidden><div class="av-esq"><div class="av-agora" role="status"><i></i><span id="av-agora"></span><small id="av-ha"></small><button class="botao primario pequeno" id="av-retomar" hidden>Continuar agora</button></div>
        <div class="av-palco" id="av-palco"></div>
        <div class="av-legenda"><span id="av-legenda"></span><button class="botao pequeno" id="av-seguir" hidden>Voltar ao vivo</button></div>
        <div class="av-tira" id="av-tira" aria-label="Versões, da mais nova para a mais antiga"></div>
        <details class="av-refs" id="av-refs" open hidden><summary></summary><div class="av-tira"></div></details>
        <details class="av-refs" id="av-fotos" hidden><summary></summary><div class="av-tira"></div></details></div>
      <aside class="av-dir"><section class="av-chat" id="av-chat" hidden><h2>Falar com o agente</h2><div id="av-recados" aria-live="polite"></div>
          <form id="av-form"><textarea name="texto" rows="2" placeholder="Ex.: troca o fundo por algo mais natalino e aumenta o preço" aria-label="Recado para o agente"></textarea>
            <div id="av-anexos" class="anexos-caixa"></div><button class="botao primario">Enviar</button></form></section>
        <section id="av-plano" hidden><h2>Plano do agente</h2><ul></ul></section>
        <section><h2>Passo a passo</h2><ol id="av-passos"></ol></section></aside></div>
    <div id="av-vazio" class="vazio" hidden></div>`;
  const caixa = $(".av"), urls = new Map(), vivo = () => location.hash.startsWith("#/aovivo") && caixa.isConnected;
  let id = +param || 0, fixo = null, d = null, mostrado = "", ultimaTira = "", ocupado = false, defasagem = 0;
  const foto = async (n) => {
    const k = `${id}/${n}`;
    if (!urls.has(k)) urls.set(k, fetch(`/api/aovivo/${k}`, { headers: { "X-Central": "1" } }).then((r) => { if (!r.ok) throw 0; return r.blob(); }).then((b) => URL.createObjectURL(b)));
    return urls.get(k).catch(() => { urls.delete(k); return ""; });
  };
  const TIPO = { rascunho: "rascunho, ainda montando", video: "vídeo", imagem: "" };
  const nomeQ = (q) => `${q.nome.split("/").pop()}${q.versao > 1 ? ` · versão ${q.versao}` : ""}${TIPO[q.tipo] ? ` · ${TIPO[q.tipo]}` : ""}`;
  const palco = async () => {
    const pecas = d.quadros.filter((q) => q.papel === "peca" || q.papel === "previa");
    const lista = pecas.length ? pecas : d.quadros;
    const q = (fixo && d.quadros.find((x) => x.n === fixo)) || lista[lista.length - 1];
    const texto = d.texto && !fixo && (!pecas.length || (d.texto.q > pecas[pecas.length - 1].q + 60 && !["criativos", "designer", "social", "video", "dev"].includes(d.agente))) ? d.texto : null;
    $("#av-seguir").hidden = !fixo || !d.rodando;
    const chave = texto ? `t${texto.q}` : q ? `${id}/${q.n}` : "nada";
    if (chave === mostrado) return;
    mostrado = chave;
    const p = $("#av-palco");
    if (texto) { p.innerHTML = `<div class="av-doc md">${mdSimples(texto.conteudo)}</div>`; $("#av-legenda").textContent = `Escrevendo ${texto.nome}`; return; }
    if (!q) { p.innerHTML = `<p>${d.rodando ? "A primeira imagem aparece aqui assim que o agente gerar algo." : "Este trabalho não gerou imagens."}</p>`; $("#av-legenda").textContent = ""; return; }
    const u = await foto(q.n);
    if (mostrado !== chave || !vivo()) return;
    p.innerHTML = `<img src="${u}" alt="${esc(nomeQ(q))}">${q.tipo === "video" ? '<button type="button" class="botao primario av-play">▶ Assistir</button>' : ""}`;
    $("#av-legenda").textContent = `${nomeQ(q)} · ${new Date(q.q * 1000).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}`;
    $(".av-play", p)?.addEventListener("click", async (e) => { e.target.disabled = true; e.target.textContent = "Carregando…"; fixo = q.n; $("#av-seguir").hidden = !d.rodando;
      try { const v = await arquivoBlob(id, q.nome); if (mostrado === chave) p.innerHTML = `<video src="${v}" controls autoplay playsinline></video>`; }
      catch (_) { avisar("Esse vídeo já foi trocado por outra versão"); e.target.remove(); } });
  };
  const tira = (el, itens) => {
    el.innerHTML = itens.map((q) => `<button type="button" data-n="${q.n}" title="${esc(nomeQ(q))}"><img alt="${esc(nomeQ(q))}">${q.tipo === "video" ? "<b>▶</b>" : q.tipo === "rascunho" ? "<b>rascunho</b>" : ""}</button>`).join("");
    $$("button", el).forEach((b) => { foto(+b.dataset.n).then((u) => { if (u) $("img", b).src = u; else b.remove(); });
      b.addEventListener("click", () => { fixo = +b.dataset.n; palco(); marcar(); }); });
  };
  const marcar = () => $$(".av-tira button").forEach((b) => b.setAttribute("aria-pressed", mostrado === `${id}/${b.dataset.n}`));
  const anexosAv = seletorAnexos($("#av-anexos"), $("#av-form"));
  const hm = (q) => new Date(q * 1000).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  const conversa = () => {
    $("#av-chat").hidden = !d.aceita_recado && !d.recados.length; $("#av-form").hidden = !d.aceita_recado;
    const el = $("#av-recados"), falas = d.passos.filter((p) => p.t === "fala" && p.quem === "agente");
    const h = d.recados.map((r, i) => { const prox = d.recados[i + 1]?.lido_em || Infinity;
      const resp = r.lido_em ? falas.find((f) => f.q > r.lido_em && f.q < prox) : null;
      return `<p class="av-eu">${esc(r.texto)}${r.arquivos.length ? ` <small>+ ${r.arquivos.length} arquivo${r.arquivos.length > 1 ? "s" : ""}</small>` : ""}<small>${r.lido_em ? `Lido às ${hm(r.lido_em)}` : d.rodando ? "Ele lê assim que terminar o passo atual" : "Não deu tempo de ler: peça uma nova versão"}</small></p>${resp ? `<p class="av-ele">${esc(resp.texto)}</p>` : ""}`; }).join("")
      || '<p class="sub">Escreva a qualquer momento: ele lê entre um passo e outro, sem parar o trabalho.</p>';
    if (el.dataset.v !== h) { el.innerHTML = h; el.dataset.v = h; el.scrollTop = el.scrollHeight; }
  };
  $("#av-form").addEventListener("submit", async (e) => { e.preventDefault(); const tx = e.target.texto, b = $("#av-form > .botao");
    try { b.disabled = true; const an = exigirAnexosProntos(anexosAv); await api("POST", `aovivo/${id}/recado`, { texto: tx.value, anexos: an });
      tx.value = ""; $$("#av-anexos [data-tirar]").forEach(() => $("#av-anexos [data-tirar]")?.click()); await desenhar(); } catch (err) { avisar(err.message); } finally { b.disabled = false; } });
  $("#av-form textarea").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing && innerWidth > 1000) { e.preventDefault(); $("#av-form").requestSubmit(); } });
  const relogio = () => { if (!d) return; const h = Date.now() / 1000 + defasagem;
    $("#av-ha").textContent = d.agora ? `há ${avTempo(h - d.agora.q)}` : "";
    $("#av-sub").textContent = `${d.cliente || "Sem cliente"} · ${d.titulo}${d.rodando && d.inicio ? ` · começou há ${avTempo(h - d.inicio)}` : ""}`; };
  const desenhar = async () => {
    if (ocupado) return; ocupado = true;
    try {
      const l = await api("GET", "aovivo"); if (!vivo()) return;
      if (!param && l.rodando.length && !l.rodando.some((t) => t.id === id) && !fixo) { id = l.rodando[0].id; mostrado = ultimaTira = ""; }
      if (!id) id = l.anteriores[0]?.id || 0;
      if (!id) { caixa.hidden = true; $("#av-vazio").hidden = false; $("#av-vazio").textContent = "Nenhum agente trabalhando agora. Mande um pedido e acompanhe por aqui."; return; }
      d = await api("GET", `aovivo/${id}`); if (!vivo()) return;
      defasagem = d.hora - Date.now() / 1000;
      const todos = [...l.rodando.map((t) => ({ ...t, r: 1 })), ...l.anteriores]; if (!todos.some((t) => t.id === id)) todos.push(d);
      const op = todos.map((t) => `<option value="${t.id}"${t.id === id ? " selected" : ""}>${t.r ? "● " : ""}${esc(t.titulo.slice(0, 50))}</option>`).join("");
      const s = $("#av-qual"); if (s.dataset.v !== op && document.activeElement !== s) { s.innerHTML = op; s.dataset.v = op; }
      caixa.hidden = false; $("#av-vazio").hidden = true; $("#av-abrir").hidden = false; caixa.classList.toggle("parado", !d.rodando);
      $("#av-agora").textContent = d.agora ? `${d.agora.quem === "diretor" ? "Diretor de criação avaliando: " : ""}${d.agora.texto}` : d.parado ? d.parado.texto : `${STATUS_TRAB[d.status] || d.status}${l.fila ? ` · ${l.fila} na fila` : ""}`;
      $("#av-retomar").hidden = !d.parado;
      relogio(); conversa(); await palco();
      const pecas = d.quadros.filter((q) => q.papel !== "referencia" && q.papel !== "material").reverse(), refs = d.quadros.filter((q) => q.papel === "referencia").reverse(), fotos = d.quadros.filter((q) => q.papel === "material").reverse();
      const kt = d.quadros.map((q) => q.n).join();
      if (kt !== ultimaTira) { ultimaTira = kt; tira($("#av-tira"), pecas); $("#av-refs").hidden = !refs.length; $("#av-refs summary").textContent = `Referências de design (${refs.length})`; tira($("#av-refs .av-tira"), refs);
        $("#av-fotos").hidden = !fotos.length; $("#av-fotos summary").textContent = `Fotos de banco e material para montar a peça (${fotos.length})`; tira($("#av-fotos .av-tira"), fotos); }
      marcar();
      $("#av-plano").hidden = !d.plano.length;
      $("#av-plano ul").innerHTML = d.plano.map((x) => `<li class="${x.s === "completed" ? "feito" : x.s === "in_progress" ? "fazendo" : ""}">${esc(x.texto)}</li>`).join("");
      $("#av-passos").innerHTML = [...d.passos].reverse().map((x) => `<li class="${x.t}${x.quem === "diretor" ? " diretor" : ""}"><time>${new Date(x.q * 1000).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}</time><span>${esc(x.texto)}</span></li>`).join("") || '<li><span class="sub">Os passos aparecem aqui.</span></li>';
    } catch (e) { if (vivo() && !d) { $("#av-vazio").hidden = false; $("#av-vazio").textContent = e.message; } } finally { ocupado = false; }
  };
  $("#av-seguir").addEventListener("click", () => { fixo = null; mostrado = ""; palco().then(marcar); });
  $("#av-retomar").addEventListener("click", async (e) => { e.target.disabled = true;
    try { await api("POST", `trabalhos/${id}/agora`, {}); avisar("Continuando de onde parou"); setTimeout(desenhar, 1200); } catch (err) { avisar(err.message); } finally { e.target.disabled = false; } });
  $("#av-abrir").addEventListener("click", () => abrirTrabalho(id, desenhar));
  $("#av-qual").addEventListener("change", (e) => { location.hash = `#/aovivo/${e.target.value}`; });
  await desenhar();
  let voltas = 0;
  navegar.timer = setInterval(() => { if (!vivo()) { clearInterval(navegar.timer); urls.forEach((p) => p.then((u) => u && URL.revokeObjectURL(u)).catch(() => {})); return; }
    if (document.hidden) return; relogio(); if (++voltas % (d?.rodando ? 3 : 8) === 0) desenhar(); }, 1000);
};

// ── Referências: o repertório visual dos agentes de criação ───────────────
const REF = { cliente: lembrar("central.ref.cliente", ""), escolhidas: new Set(), busca: null };
async function refImagens(raiz) {              // a API pede cabeçalho: <img> direto não serve
  await Promise.all($$("img[data-src]", raiz).map(async (im) => {
    try { const r = await fetch(im.dataset.src, { headers: { "X-Central": "1" } }); if (!r.ok) throw 0;
      im.onload = () => URL.revokeObjectURL(im.src); im.src = URL.createObjectURL(await r.blob()); }
    catch (_) { im.closest("[data-some]")?.remove(); }
  }));
}

ROTAS.referencias = async () => {
  const d = await api("GET", `repertorio${REF.cliente ? `?cliente=${REF.cliente}` : ""}`);
  const nomeCli = Object.fromEntries(OPCOES.clientes.map((c) => [String(c.id), c.nome]));
  const tipos = Object.entries(d.tipos);
  const opCli = (v) => [["", "Todos os clientes"], ...OPCOES.clientes.map((c) => [c.id, c.nome])].map(([k, n]) => `<option value="${k}"${String(k) === String(v ?? "") ? " selected" : ""}>${esc(n)}</option>`).join("");
  const opTipo = (v) => tipos.map(([k, n]) => `<option value="${k}"${k === v ? " selected" : ""}>${esc(n)}</option>`).join("");
  main.innerHTML = `
    <div class="topo"><div><h1>Referências</h1><p class="sub">O que você guarda aqui vira a régua das próximas peças. Os agentes revezam as referências e não podem repetir a receita das 3 últimas.</p></div>
      <div class="acoes-topo"><label class="ref-filtro">Cliente <select id="ref-cliente">${opCli(REF.cliente)}</select></label></div></div>
    <section class="bloco"><h2>Buscar nos sites</h2>
      <form id="ref-busca" class="ref-linha"><input name="tema" required minlength="3" placeholder="Ex.: social media pousada praia" value="${esc(d.busca.tema || "")}" aria-label="O que procurar">
        <button class="botao primario" ${d.busca.fazendo ? "disabled" : ""}>Buscar</button></form>
      <p class="sub">Pinterest, Behance, Dribbble e Designspiration. Não gasta o Claude. Buscar de novo traz imagens novas.</p>
      <div id="ref-res"></div></section>
    <section class="bloco"><h2>Mandar um link ou print</h2>
      <form id="ref-link" class="campos">
        ${campo({ nome: "link", rotulo: "Link (projeto do Behance, pin, Dribbble)", largo: true })}
        <label>Para <select name="cliente_id">${opCli(REF.cliente)}</select></label>
        <label>Serve para <select name="tipo">${opTipo("post")}</select></label>
        ${campo({ nome: "nota", rotulo: "O que você gostou nela? (os agentes leem)", largo: true })}
        <div class="largo ref-linha"><button class="botao primario" type="submit">Guardar link</button>
          <label class="botao ref-arq">Enviar prints<input type="file" accept="image/png,image/jpeg,image/webp" multiple hidden id="ref-arq"></label></div>
      </form></section>
    <section class="bloco"><h2>Guardadas <span class="selo-mini selo-ok">${d.itens.length}</span></h2>
      ${d.itens.length ? `<div class="ref-lista">${d.itens.map((r) => `<article class="ref-item" data-ref="${r.id}">
        <div class="ref-capas">${r.arquivos.slice(0, 4).map((_, i) => `<img data-src="/api/repertorio/${r.id}/${i}" alt="">`).join("") || `<span>${r.status === "abrindo" ? "Abrindo o link…" : "Sem imagem"}</span>`}</div>
        <div class="ref-txt"><strong>${esc(r.titulo || "Referência")}</strong><span class="sub">${esc(r.cliente_id ? nomeCli[r.cliente_id] || "Cliente" : "Todos os clientes")} · ${esc(d.tipos[r.tipo] || "")} · ${r.usos ? `usada ${r.usos}x` : "ainda não usada"}</span>
          ${r.nota ? `<p>${esc(r.nota)}</p>` : ""}${r.erro ? `<p class="anexo-erro">${esc(r.erro)}</p>` : ""}
          <div class="acoes"><button class="botao pequeno" data-ref-editar="${r.id}">Editar</button>${/^https?:/.test(r.link) ? ` <a class="botao pequeno" href="${esc(r.link)}" target="_blank" rel="noopener">Abrir</a>` : ""} <button class="botao pequeno" data-ref-apagar="${r.id}">Apagar</button></div></div></article>`).join("")}</div>`
      : '<p class="vazio">Nenhuma ainda. Busque acima e toque nas que você gostar.</p>'}</section>
    ${d.historico.length ? `<section class="bloco"><h2>O que já foi feito</h2><p class="sub" style="margin-top:0">A receita de cada peça. A próxima precisa mudar pelo menos 3 itens.</p>
      <div class="tabela-caixa"><table><thead><tr><th>Peça</th><th>Composição</th><th>Título</th><th>Fundo</th><th>Recurso</th><th>Cor</th></tr></thead><tbody>${d.historico.map((h) => `<tr><td>${esc(h.titulo || h.trabalho_id)}</td>${["composição", "título", "fundo", "recurso", "cor"].map((k) => `<td>${esc(h.dados[k] || "—")}</td>`).join("")}</tr>`).join("")}</tbody></table></div></section>` : ""}`;
  const naTela = () => location.hash.startsWith("#/referencias");
  const res = $("#ref-res");
  const desenhar = (b) => {
    if (b.fazendo) { res.innerHTML = '<p class="carregando">Buscando nos sites… leva de 1 a 2 minutos.</p>'; return; }
    if (b.erro) { res.innerHTML = `<p class="anexo-erro">${esc(b.erro)}</p>`; return; }
    if (!b.itens.length) { res.innerHTML = ""; return; }
    if (REF.busca !== b.id) { REF.busca = b.id; REF.escolhidas.clear(); }
    res.innerHTML = `<div class="ref-grade">${b.itens.map((x) => `<button type="button" class="ref-foto" data-some data-i="${x.i}" aria-pressed="${REF.escolhidas.has(x.i)}" title="${esc(x.titulo)}"><img data-src="/api/repertorio/busca/${b.id}/${x.i}" alt="${esc(x.titulo || "Referência")}"><span>${esc(x.fonte)}</span></button>`).join("")}</div>
      ${b.falhas.length ? `<p class="sub">Não responderam agora: ${esc(b.falhas.join(", "))}.</p>` : ""}
      <form id="ref-guardar" class="ref-barra"><strong id="ref-n"></strong><select name="cliente_id" aria-label="Cliente">${opCli(REF.cliente)}</select><select name="tipo" aria-label="Tipo">${opTipo("post")}</select>
        <input name="nota" placeholder="O que você gostou?" aria-label="O que você gostou"><button class="botao primario">Guardar</button></form>`;
    const contar = () => { const n = REF.escolhidas.size; $("#ref-n").textContent = n ? `${n} escolhida${n > 1 ? "s" : ""}` : "Toque nas que gostar"; $("#ref-guardar button").disabled = !n; };
    contar(); refImagens(res);
    $$(".ref-foto", res).forEach((f) => f.addEventListener("click", () => { const i = +f.dataset.i;
      REF.escolhidas.has(i) ? REF.escolhidas.delete(i) : REF.escolhidas.add(i); f.setAttribute("aria-pressed", REF.escolhidas.has(i)); contar(); }));
    $("#ref-guardar").addEventListener("submit", async (e) => { e.preventDefault();
      try { await api("POST", "repertorio/guardar", { ...lerFormulario(e.target), busca: b.id, itens: [...REF.escolhidas] });
        REF.escolhidas.clear(); avisar("Guardado: entra nas próximas peças"); ROTAS.referencias(); } catch (err) { avisar(err.message); } });
  };
  const acompanhar = async () => { for (;;) { await new Promise((r) => setTimeout(r, 3000)); if (!naTela() || !res.isConnected) return;
    const b = await api("GET", "repertorio/busca").catch(() => null); if (b && !b.fazendo) { desenhar(b); const bt = $("#ref-busca button"); if (bt) bt.disabled = false; return; } } };
  desenhar(d.busca); if (d.busca.fazendo) acompanhar();
  refImagens($(".ref-lista") || document.createElement("div"));
  if (d.itens.some((r) => r.status === "abrindo")) setTimeout(() => { if (naTela() && res.isConnected && !REF.escolhidas.size && !main.contains(document.activeElement)) ROTAS.referencias(); }, 6000);
  $("#ref-cliente").addEventListener("change", (e) => { REF.cliente = e.target.value; guardar("central.ref.cliente", REF.cliente); ROTAS.referencias(); });
  $("#ref-busca").addEventListener("submit", async (e) => { e.preventDefault();
    try { desenhar(await api("POST", "repertorio/busca", lerFormulario(e.target))); $("#ref-busca button").disabled = true; acompanhar(); } catch (err) { avisar(err.message); } });
  $("#ref-link").addEventListener("submit", async (e) => { e.preventDefault(); const v = lerFormulario(e.target);
    if (!v.link) { avisar("Cole o link ou envie prints"); return; }
    try { await api("POST", "repertorio/link", v); avisar("Abrindo o link e guardando as peças…"); document.activeElement?.blur(); ROTAS.referencias(); } catch (err) { avisar(err.message); } });
  $("#ref-arq").addEventListener("change", async (e) => { const v = lerFormulario($("#ref-link")), ids = [];
    try { for (const f of [...e.target.files]) { avisar(`Enviando ${f.name}…`); ids.push((await enviarAnexo(f)).id); }
      await api("POST", "repertorio/arquivos", { ...v, anexos: ids }); avisar("Guardado: entra nas próximas peças"); ROTAS.referencias(); } catch (err) { avisar(err.message); } });
  $$("[data-ref-apagar]").forEach((b) => b.addEventListener("click", async () => {
    if (!(await confirmarAcao("Apagar esta referência? Os agentes deixam de usar.", "Apagar"))) return;
    try { await api("DELETE", `repertorio/${b.dataset.refApagar}`); ROTAS.referencias(); } catch (err) { avisar(err.message); } }));
  $$("[data-ref-editar]").forEach((b) => b.addEventListener("click", () => { const r = d.itens.find((x) => x.id === +b.dataset.refEditar);
    dialogo({ titulo: "Editar referência", corpo: `<div class="campos">${campo({ nome: "titulo", rotulo: "Nome", valor: r.titulo, largo: true })}
      <label>Para <select name="cliente_id">${opCli(r.cliente_id)}</select></label><label>Serve para <select name="tipo">${opTipo(r.tipo)}</select></label>
      ${campo({ nome: "nota", rotulo: "O que você gostou nela?", tipo: "textarea", valor: r.nota, largo: true })}</div>`,
      acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Salvar", classe: "primario", enviar: true, acao: async (v) => { await api("POST", `repertorio/${r.id}`, v); avisar("Salvo"); ROTAS.referencias(); } }] }); }));
};

function blocoCanva(c) {
  if (!c) return "";
  const passos = `<ol class="cv-passos">
      <li>Abra <a href="https://www.canva.com/developers/" target="_blank" rel="noopener">canva.com/developers</a> (a mesma conta Pro) e crie um app (Create an app).</li>
      <li>No app, ligue o <strong>Canva MCP</strong> e, em Redirect URLs, cadastre: <code>${esc(c.retorno)}</code></li>
      <li>Em Credentials, copie o <strong>Client ID</strong> e gere o <strong>Client secret</strong>. Cole abaixo e salve.</li>
      <li>Clique em <strong>Conectar ao Canva</strong> e autorize com a sua conta.</li></ol>`;
  return `<section class="bloco" id="cv-bloco"><h2>Canva ${c.conectado ? '<span class="tag tag-ok">conectado</span>' : c.app ? '<span class="tag">falta conectar</span>' : ""}</h2>
    <p class="sub" style="margin-top:0">Com o Canva ligado, os agentes de criação montam as peças no seu Canva Pro (fotos e elementos premium, tipografia) e trazem o PNG pronto. Os designs ficam na sua conta para ajustar à mão.</p>
    ${c.erro ? `<p class="anexo-erro">${esc(c.erro)}</p>` : ""}
    ${c.conectado ? `<p>Conectado${c.desde ? ` desde ${new Date(c.desde * 1000).toLocaleDateString("pt-BR")}` : ""}${c.usuario ? ` · ${esc(c.usuario)}` : ""}.</p>
      <div class="acoes"><button class="botao" id="cv-testar">Testar</button> <button class="botao" id="cv-conectar">Conectar de novo</button> <button class="botao" id="cv-sair">Desconectar</button></div>`
    : `${passos}
      <form id="cv-form" class="campos">
        <label>Client ID<input name="client_id" autocomplete="off" placeholder="${c.app ? "salvo (cole para trocar)" : ""}"></label>
        <label>Client secret<input name="client_secret" type="password" autocomplete="off" placeholder="${c.app ? "salvo (cole para trocar)" : ""}"></label>
        <div class="acoes"><button class="botao">Salvar</button> ${c.app ? '<button type="button" class="botao primario" id="cv-conectar">Conectar ao Canva</button>' : ""}</div>
      </form>`}
  </section>`;
}

function ligarCanva() {
  const f = $("#cv-form");
  if (f) f.addEventListener("submit", async (e) => {
    e.preventDefault();
    const d = Object.fromEntries(new FormData(f));
    try { await api("POST", "canva/app", d); avisar("Salvo"); ROTAS.skills(); } catch (err) { avisar(err.message); }
  });
  const con = $("#cv-conectar");
  if (con) con.addEventListener("click", async () => {
    try { const r = await api("POST", "canva/conectar", {}); location.href = r.url; } catch (err) { avisar(err.message); }
  });
  const sair = $("#cv-sair");
  if (sair) sair.addEventListener("click", async () => { await api("POST", "canva/desconectar", {}); ROTAS.skills(); });
  const t = $("#cv-testar");
  if (t) t.addEventListener("click", async () => {
    t.disabled = true; t.textContent = "Testando…";
    try { const r = await api("POST", "canva/testar", {}); avisar(`Canva respondeu: ${r.ferramentas.length} ferramentas disponíveis`); }
    catch (err) { avisar(err.message); }
    t.disabled = false; t.textContent = "Testar";
  });
}

ROTAS.skills = async () => {
  const [st, ags, cv] = await Promise.all([api("GET", "skills"), api("GET", "agentes").catch(() => []), api("GET", "canva").catch(() => null)]);
  const nomes = Object.fromEntries((ags || []).map((a) => [a.nome, a.titulo || a.nome]));
  const agentes = [...new Set([...Object.keys(nomes), ...Object.keys(st.agentes)])].filter((a) => a !== "revisor");
  const deps = st.departamentos || [], info = Object.fromEntries(st.skills.map((x) => [x.nome, x]));
  const depDe = Object.fromEntries((ags || []).map((a) => [a.nome, a.departamento_nome || ""]));
  agentes.sort((a, b) => (depDe[a] || "").localeCompare(depDe[b] || "") || a.localeCompare(b));
  const doDep = deps.flatMap((d) => d.skills), prontas = doDep.filter((n) => info[n]?.instalada).length;
  const inst = st.skills.filter((x) => x.instalada).length;
  main.innerHTML = `
    <div class="topo"><div><h1>Skills</h1><p class="sub">Os departamentos da agência, os agentes de cada um e o que eles sabem fazer. Cada agente carrega a skill quando o trabalho pede.</p></div>
      <div class="acoes-topo">${st.instalando ? `<span class="sub">${esc(st.mensagem || "Instalando…")}</span>` : ""}
        <button class="botao primario" id="sk-instalar" ${st.instalando ? "disabled" : ""}>${!inst ? "Instalar todas as skills" : prontas < doDep.length ? "Instalar as que faltam" : "Atualizar skills"}</button></div></div>
    ${st.mensagem && !st.instalando ? `<p class="sub">${esc(st.mensagem)}</p>` : ""}
    <section class="bloco"><h2>Departamentos <span class="selo-mini ${prontas === doDep.length ? "selo-ok" : ""}">${prontas} de ${doDep.length} skills prontas</span></h2>
      <div class="dep-grade">${deps.map((d) => `<article class="dep-cartao"><h3>${esc(d.nome)}</h3>
        <p class="dep-equipe">${d.agentes.map((a) => `<span class="tag" title="${esc(a.nome)}">${esc(a.titulo)}</span>`).join(" ")}</p>
        <ul>${d.skills.map((n) => `<li class="${info[n]?.instalada ? "ok" : ""}"><strong>${esc(n)}</strong> <span>${esc(info[n]?.descricao || "")}</span></li>`).join("")}
        ${d.fora.map((f) => `<li class="fora"><strong>${esc(f.nome)}</strong> <span>${esc(f.motivo)}</span></li>`).join("")}</ul></article>`).join("")}</div></section>
    ${blocoCanva(cv)}
    <section class="bloco"><h2>Outras skills (${st.skills.filter((x) => !x.departamento && x.instalada).length} instaladas)</h2>
      <ul class="lista">${st.skills.filter((x) => !x.departamento).map((x) => `<li><div><strong>${esc(x.nome)}</strong><br><span class="sub">${esc(x.descricao || "")}</span></div>
        <span class="meta">${x.instalada ? "instalada" : "não instalada"}</span></li>`).join("")}</ul></section>
    <section class="bloco"><h2>Quem usa o quê</h2><p class="sub" style="margin-top:0">Marque as skills de cada agente. Ele só usa quando o pedido combina (ex.: docx só se pedirem Word). Toque no agente para abrir.</p>
      <div class="sk-grade">${agentes.map((a) => `<details class="sk-agente" data-agente="${esc(a)}"><summary>${esc(nomes[a] || a)} <small>${esc(depDe[a] || "")} · ${(st.agentes[a] || []).length}</small></summary>
        ${st.skills.map((x) => `<label class="sk-op"><input type="checkbox" value="${esc(x.nome)}" ${(st.agentes[a] || []).includes(x.nome) ? "checked" : ""}> ${esc(x.nome)}</label>`).join("")}
      </details>`).join("")}</div></section>`;
  ligarCanva();
  $("#sk-instalar").addEventListener("click", async () => {
    await api("POST", "skills/instalar", {}); avisar("Baixando as skills… leva alguns segundos"); ROTAS.skills();
    const t = setInterval(async () => { const e = await api("GET", "skills").catch(() => null);
      if (!e || !e.instalando) { clearInterval(t); if (location.hash.startsWith("#/skills")) ROTAS.skills(); if (e) avisar(e.mensagem); } }, 2500);
  });
  $$(".sk-agente input").forEach((c) => c.addEventListener("change", async () => {
    const fs = c.closest(".sk-agente");
    await api("POST", "skills/agente", { agente: fs.dataset.agente, skills: $$("input:checked", fs).map((i) => i.value) });
    avisar("Salvo");
  }));
};

// "Seu uso": sessão de 5 h e semana da assinatura, como no claude.ai (barra, marca de "agora", reinício)
function painelAssinatura(a) {
  if (!a || (!a.sessao && !a.semana)) {
    return `<section class="bloco assin"><div class="assin-topo"><h2>Seu uso</h2></div>
      <p class="vazio">${esc(a?.erro || "Ainda não consegui ler os limites da assinatura.")}</p></section>`;
  }
  const DIAS = ["dom.", "seg.", "ter.", "qua.", "qui.", "sex.", "sáb."];
  const DIAS_LONGOS = ["domingo", "segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado"];
  const hora = (d) => d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  const reinicia = (ts, longo) => {
    if (!ts) return "";
    const d = new Date(ts * 1000), hoje = new Date();
    const amanha = new Date(hoje); amanha.setDate(hoje.getDate() + 1);
    const dia = d.toDateString() === hoje.toDateString() ? "hoje" : d.toDateString() === amanha.toDateString() ? "amanhã"
      : longo ? DIAS_LONGOS[d.getDay()] : DIAS[d.getDay()];
    return `${dia}, ${hora(d)}`;
  };
  const durTexto = (s) => s < 3600 ? `${Math.max(1, Math.round(s / 60))} min` : `${Math.floor(s / 3600)} h${s % 3600 >= 60 ? ` ${Math.round((s % 3600) / 60)} min` : ""}`;
  const linha = (rot, j, tipo) => {
    if (!j) return "";
    const pct = Math.max(0, Math.min(100, j.pct));
    const agora = j.passado == null ? "" : tipo === "semana"
      ? `Agora: dia ${Math.min(7, Math.floor(j.decorrido_s / 86400) + 1)} de 7`
      : `Agora: ${durTexto(j.decorrido_s)} de 5 h`;
    const cor = pct >= 90 ? "alto" : j.previsao > 100 ? "atencao" : "";
    return `<div class="assin-linha">
      <div class="assin-rot"><strong>${rot}</strong><small>${j.reinicia_em ? `Reinicia ${esc(reinicia(j.reinicia_em, tipo === "semana"))}` : ""}</small></div>
      <div class="assin-barra ${cor}"><div class="assin-trilho"><i style="width:${pct}%"></i>
        ${j.passado == null ? "" : `<b class="assin-agora" style="left:${(j.passado * 100).toFixed(1)}%"></b>`}</div>
        ${agora ? `<small class="assin-agora-txt" style="left:${Math.max(8, Math.min(92, j.passado * 100)).toFixed(1)}%">${agora}</small>` : ""}</div>
      <div class="assin-pct">${Math.round(pct)}%</div></div>`;
  };
  const v = a.veredito || {};
  const fimSemana = a.semana?.reinicia_em ? new Date(a.semana.reinicia_em * 1000) : null;
  let frase = v.texto || "";
  if (v.nivel === "ok" && fimSemana) frase = `Dentro do previsto. Você deve chegar à redefinição de ${DIAS_LONGOS[fimSemana.getDay()]} com folga.`;
  if (v.nivel === "alto" && v.limite_em) frase = `Acima do previsto: nesse ritmo o limite chega ${reinicia(v.limite_em, true)}, antes da redefinição.`;
  const extras = [["semana_opus", "Semana · Opus"], ["semana_sonnet", "Semana · Sonnet"]].filter(([k]) => a[k] && a[k].pct > 0);
  return `<section class="bloco assin">
    <div class="assin-topo"><h2>Seu uso</h2>${a.plano ? `<span class="assin-plano">${esc(a.plano.charAt(0).toUpperCase() + a.plano.slice(1))}</span>` : ""}
      <button type="button" class="botao-icone" id="assin-atualizar" title="Atualizar agora" aria-label="Atualizar agora">↻</button></div>
    ${frase ? `<p class="assin-frase ${esc(v.nivel || "")}">${esc(frase)}</p>` : ""}
    ${linha("Sessão atual", a.sessao, "sessao")}
    ${linha("Esta semana", a.semana, "semana")}
    ${extras.map(([k, rot]) => linha(rot, a[k], "semana")).join("")}
    ${a.erro ? `<p class="sub assin-nota">${esc(a.erro)}${a.atualizado_em ? ` Números de ${new Date(a.atualizado_em * 1000).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}.` : ""}</p>` : ""}
  </section>`;
}

ROTAS.uso = async () => {
  const dias = +(lembrar("uso.dias", 7)) || 7;
  const r = await api("GET", `uso?dias=${dias}`);
  const cartao = (rot, s, extra = "") => `<div class="uso-cartao"><span>${rot}</span><strong>${s.chamadas} chamada${s.chamadas === 1 ? "" : "s"}</strong>
    <small>${fmtTokens(s.tokens)} tokens · ${s.minutos.toLocaleString("pt-BR")} min · ${fmtUsd(s.custo_usd)}</small>${extra}</div>`;
  const maxDia = Math.max(0.0001, ...r.por_dia.map((d) => d.custo_usd));
  const totalOrigem = Math.max(0.0001, ...Object.values(r.por_origem).map((s) => s.custo_usd));
  const opcoesModelo = (area) => [["", "Padrão"], ["sonnet", "Sonnet (econômico)"], ["opus", "Opus (máxima qualidade)"], ["haiku", "Haiku (mais leve)"]]
    .map(([v, t]) => `<option value="${v}"${(r.modelos[area] || "") === v ? " selected" : ""}>${t}</option>`).join("");
  main.innerHTML = `
    <div class="topo"><div><h1>Uso do Claude</h1><p class="sub">Os limites da sua assinatura e quanto cada parte do sistema pesa neles.</p></div></div>
    ${painelAssinatura(r.assinatura)}
    <label class="eco-opcao"><input type="checkbox" id="eco-ativa" ${r.economia?.ativa !== false ? "checked" : ""}>
      <span><strong>Economizar o limite automaticamente</strong><br><small class="sub">Com a sessão quase no fim (92%) ou a semana em 95%, só trabalhos urgentes rodam. Se a semana estiver acima do ritmo, vídeos e sites esperam e o resto segue. Nada é cancelado: volta sozinho quando o limite reinicia.</small></span></label>
    ${r.limite ? `<div class="traf-faixa erro"><strong>O Claude atingiu o limite de uso.</strong> ${esc(r.limite.mensagem)}</div>` : ""}
    <div class="topo uso-detalhe"><h2>Detalhes do sistema</h2>
      <label class="voz-opcao">Período <select id="uso-dias">${[1, 7, 30].map((d) => `<option value="${d}"${d === dias ? " selected" : ""}>${d === 1 ? "hoje" : `${d} dias`}</option>`).join("")}</select></label></div>
    <div class="uso-cartoes">
      ${cartao("Hoje", r.hoje)}
      ${cartao("Últimas 5 horas", r.ultimas_5h, '<small class="uso-nota">a janela em que o limite da assinatura costuma ser contado</small>')}
      ${cartao(dias === 1 ? "Hoje" : `Últimos ${dias} dias`, r.periodo)}
    </div>
    <p class="sub uso-explica">Os valores em US$ são o equivalente em API que o próprio Claude Code informa. A assinatura não cobra isso: serve para comparar o peso de cada chamada.</p>
    <div class="uso-grade">
      <section class="bloco"><h2>Por área</h2>
        ${Object.keys(r.por_origem).length ? Object.entries(r.por_origem).sort((a, b) => b[1].custo_usd - a[1].custo_usd).map(([o, s]) => `
          <div class="uso-barra"><span>${esc(ORIGEM_USO[o] || o)}</span><div class="uso-trilho"><i style="width:${Math.max(2, (s.custo_usd / totalOrigem) * 100)}%"></i></div><small>${s.chamadas} · ${fmtUsd(s.custo_usd)}</small></div>`).join("") : '<p class="vazio">Nada ainda.</p>'}
      </section>
      <section class="bloco"><h2>Por dia</h2>
        ${r.por_dia.length ? `<div class="uso-dias">${r.por_dia.map((d) => `<div class="uso-dia" title="${esc(d.dia)}: ${d.chamadas} chamadas, ${fmtUsd(d.custo_usd)}"><i style="height:${Math.max(3, (d.custo_usd / maxDia) * 100)}%"></i><small>${esc(d.dia.slice(8, 10))}/${esc(d.dia.slice(5, 7))}</small></div>`).join("")}</div>` : '<p class="vazio">Nada ainda.</p>'}
      </section>
    </div>
    <section class="bloco" style="margin-top:16px"><h2>O que mais pesou</h2>
      ${r.maiores.length ? `<div class="uso-tabela"><table class="tabela"><thead><tr><th>O quê</th><th>Área</th><th>Chamadas</th><th>Tokens</th><th>Equivalente</th></tr></thead><tbody>
        ${r.maiores.map((m) => `<tr><td>${esc(m.referencia)}</td><td>${esc(ORIGEM_USO[m.origem] || m.origem)}</td><td>${m.chamadas}</td><td>${fmtTokens(m.tokens)}</td><td>${fmtUsd(m.custo_usd)}</td></tr>`).join("")}</tbody></table></div>` : '<p class="vazio">Nada ainda.</p>'}
    </section>
    <section class="bloco" style="margin-top:16px"><h2>Modelos</h2>
      <p class="sub" style="margin-top:0">Sonnet gasta bem menos limite e dá conta da maioria do trabalho. Opus fica para o que precisa de mais qualidade. Em "Agentes", o padrão usa o modelo de cada agente (Criativos e Identidade visual em Opus, os outros em Sonnet).</p>
      <div class="campos">${Object.entries(r.areas).map(([area, nome]) => `<label>${esc(nome)}<select data-modelo="${area}">${opcoesModelo(area)}</select></label>`).join("")}</div>
    </section>
    <section class="bloco" style="margin-top:16px"><h2>Avisos</h2>
      <p class="sub" style="margin-top:0">Quando um agente termina, pergunta algo ou trava, e quando o gestor de tráfego tem otimizações.</p>
      <label class="caixa"><input type="checkbox" data-aviso="som"${r.notificacoes.som ? " checked" : ""}> Tocar som no computador</label>
      <label class="caixa"><input type="checkbox" data-aviso="windows"${r.notificacoes.windows ? " checked" : ""}> Mostrar notificação do Windows</label>
      <div class="traf-botoes"><button class="botao" id="aviso-teste">Testar aviso</button></div>
    </section>
    <section class="bloco" style="margin-top:16px"><h2>Últimas chamadas</h2>
      ${r.recentes.length ? `<div class="uso-tabela"><table class="tabela"><thead><tr><th>Quando</th><th>Área</th><th>O quê</th><th>Modelo</th><th>Tokens</th><th>Tempo</th><th></th></tr></thead><tbody>
        ${r.recentes.map((x) => `<tr><td>${new Date(x.criado_em * 1000).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}</td><td>${esc(ORIGEM_USO[x.origem] || x.origem)}</td><td>${esc(x.referencia)}</td><td>${esc(x.modelo || "—")}</td><td>${fmtTokens(x.entrada + x.saida + x.cache_escrita)}</td><td>${Math.round(x.duracao_ms / 1000)} s</td><td>${x.erro ? `<span class="erro" title="${esc(x.erro)}">erro</span>` : ""}</td></tr>`).join("")}</tbody></table></div>` : '<p class="vazio">Nada ainda.</p>'}
    </section>`;
  $("#uso-dias").addEventListener("change", (e) => { guardar("uso.dias", +e.target.value); ROTAS.uso(); });
  $("#eco-ativa").addEventListener("change", async (e) => {
    try { await api("POST", "uso/config", { economia: { ativa: e.target.checked } }); avisar(e.target.checked ? "Modo econômico ligado" : "Modo econômico desligado"); } catch (err) { avisar(err.message); }
  });
  $("#assin-atualizar")?.addEventListener("click", async () => {
    try { await api("GET", "uso/assinatura?forcar=1"); ROTAS.uso(); } catch (e) { avisar(e.message); }
  });
  $$("[data-modelo]").forEach((s) => s.addEventListener("change", async () => {
    try { await api("POST", "uso/config", { modelos: { [s.dataset.modelo]: s.value } }); avisar("Modelo salvo"); } catch (e) { avisar(e.message); }
  }));
  $$("[data-aviso]").forEach((c) => c.addEventListener("change", async () => {
    try { await api("POST", "uso/config", { notificacoes: { [c.dataset.aviso]: c.checked } }); avisar("Salvo"); } catch (e) { avisar(e.message); }
  }));
  $("#aviso-teste").addEventListener("click", async () => { try { await api("POST", "notificacoes/teste", {}); avisar("Aviso enviado"); } catch (e) { avisar(e.message); } });
};

async function iniciar() {
  // Doca do tema pixel: o nome de cada área aparece ao passar o mouse
  $$(".trilho nav a").forEach((a) => { if (!a.title) a.title = $("span", a)?.textContent.trim() || ""; });
  iniciarSede();
  lacoAvisos();
  try { await api("GET", "janela/estado"); PONTE = true; } catch (_) { PONTE = false; }
  if (PONTE) {
    $("#sistema").hidden = false;
    $("#abrir-ajustes").hidden = !APP;     // os painéis abrem na tela do PC
    document.body.classList.add("ponte");
    lacoPonte();
  }
  navegar();
}
iniciar();
