// ── E-mail (Gmail) ────────────────────────────────────────────────────────────
// Lista à esquerda, conversa à direita. O e-mail formatado abre num quadro isolado, sem script e sem
// imagem de fora. Só sai e-mail no botão Enviar.
const EMAIL = { conta: null, pasta: "entrada", busca: "", etiqueta: "", itens: [], proxima: "", etiquetas: [], aberta: null, marcadas: new Set(), compor: null, vez: 0, vezLista: 0 };
const EMAIL_PASTAS = [["entrada", "Entrada"], ["nao_lidos", "Não lidos"], ["estrela", "Com estrela"], ["enviados", "Enviados"], ["rascunhos", "Rascunhos"], ["todos", "Todos"], ["spam", "Spam"], ["lixeira", "Lixeira"]];
const EMAIL_FEITO = { arquivar: "Arquivado", entrada: "De volta na entrada", lida: "Marcado como lido", nao_lida: "Marcado como não lido", lixeira: "Foi para a lixeira", restaurar: "Restaurado", spam: "Marcado como spam", nao_spam: "Não é spam", etiquetar: "Etiqueta colocada", tirar_etiqueta: "Etiqueta retirada" };

function emailData(iso, completa = false) {
  const d = new Date(iso), hoje = new Date();
  if (completa) return d.toLocaleString("pt-BR", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
  if (d.toDateString() === hoje.toDateString()) return d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  return d.toLocaleDateString("pt-BR", d.getFullYear() === hoje.getFullYear() ? { day: "2-digit", month: "short" } : { day: "2-digit", month: "2-digit", year: "2-digit" });
}
const emailTamanho = (n) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

async function telaEmail(param) {
  EMAIL.conta = await api("GET", "correio/estado");
  if (!EMAIL.conta.conectado) { emailConectar(); return; }
  main.innerHTML = `<div class="topo email-topo"><div><h1>E-mail</h1><p class="sub">${esc(EMAIL.conta.email)}</p></div>
      <div class="email-topo-acoes"><button class="botao" id="email-conta" type="button">Conta</button><button class="botao primario" id="email-novo" type="button">Escrever</button></div></div>
    <div class="email-filtros"><select id="email-pasta" aria-label="Pasta">${EMAIL_PASTAS.map(([v, t]) => `<option value="${v}">${t}</option>`).join("")}<optgroup label="Etiquetas" id="email-etqs"></optgroup></select>
      <form id="email-busca"><input type="search" placeholder="Buscar em todos os e-mails" aria-label="Buscar e-mails" value="${esc(EMAIL.busca)}"></form>
      <button class="botao" id="email-atualizar" type="button">Atualizar</button></div>
    <div class="email-caixa"><section class="email-lista" aria-label="Conversas"><div class="email-massa" hidden></div><div id="email-itens"></div></section>
      <section class="email-leitura" aria-label="Conversa aberta"></section></div>`;
  $("#email-pasta").value = EMAIL.etiqueta ? "" : EMAIL.pasta;
  $("#email-pasta").addEventListener("change", (e) => {
    const v = e.target.value;
    if (v.startsWith("etq:")) { EMAIL.etiqueta = v.slice(4); EMAIL.pasta = "todos"; } else { EMAIL.etiqueta = ""; EMAIL.pasta = v; }
    EMAIL.busca = ""; $("#email-busca input").value = ""; emailLista();
  });
  $("#email-busca").addEventListener("submit", (e) => {
    e.preventDefault(); EMAIL.busca = $("input", e.target).value.trim();
    if (EMAIL.busca && !["rascunhos", "spam", "lixeira"].includes(EMAIL.pasta)) { EMAIL.pasta = "todos"; EMAIL.etiqueta = ""; $("#email-pasta").value = "todos"; }
    emailLista();
  });
  $("#email-novo").addEventListener("click", () => emailEscrever({}));
  $("#email-atualizar").addEventListener("click", () => emailLista());
  $("#email-conta").addEventListener("click", emailConta);
  api("GET", "correio/etiquetas").then((l) => {
    EMAIL.etiquetas = l;
    const g = $("#email-etqs"); if (!g) return;
    g.innerHTML = l.map((x) => `<option value="etq:${esc(x.id)}">${esc(x.nome)}</option>`).join("");
    if (EMAIL.etiqueta) $("#email-pasta").value = `etq:${EMAIL.etiqueta}`;
    emailDesenharLista();
  }).catch(() => {});
  if (param) emailAbrir(param);
  else if (EMAIL.compor) emailCompositor();
  else if (EMAIL.aberta) emailDesenharConversa();
  else emailVazio();
  await emailLista(true);
  clearInterval(navegar.timer);
  navegar.timer = setInterval(() => { if (!document.hidden && !EMAIL.marcadas.size && !$("#dialogo").open) emailLista(true); }, 60000);
}

function emailConectar() {
  const c = EMAIL.conta;
  main.innerHTML = `<div class="topo"><div><h1>E-mail</h1><p class="sub">Seu Gmail dentro do Atlas: ler, organizar, responder e enviar.</p></div></div>
    <div class="bloco email-conectar"><h2>Conectar o Gmail</h2>
      <p>O Google abre, você escolhe a conta e marca a permissão do e-mail. O Atlas não apaga nada para sempre e nenhum e-mail sai sem o seu toque.</p>
      <button class="botao primario" type="button" id="email-conectar"${c.cliente ? "" : " disabled"}>Conectar Gmail</button>
      ${c.cliente ? "" : '<p class="erro">O login do Google ainda não está configurado neste Atlas.</p>'}
      <details><summary>Primeira vez? Três ajustes no Google Cloud</summary><ol>
        <li>No projeto do login do Atlas: <strong>APIs e serviços → Biblioteca → Gmail API → Ativar</strong>.</li>
        <li>Em <strong>Credenciais → Atlas servidor</strong>, acrescente este retorno: <code>${esc(c.retorno)}</code></li>
        <li>Em <strong>Google Auth Platform → Público-alvo</strong>, deixe o app <strong>Em produção</strong>. Em teste, a conexão cai a cada 7 dias.</li></ol>
        <p>Se aparecer "app não verificado", é o seu próprio app: toque em <strong>Avançado</strong> e depois em <strong>Acessar</strong>.</p></details></div>`;
  $("#email-conectar").addEventListener("click", async () => { try { location.href = (await api("POST", "correio/conectar", {})).url; } catch (e) { avisar(e.message); } });
}

function emailConta() {
  dialogo({ titulo: "Conta de e-mail", corpo: `<p>Conectado como <strong>${esc(EMAIL.conta.email)}</strong>. ${EMAIL.conta.assinatura ? "A assinatura do seu Gmail entra em cada e-mail." : "Seu Gmail não tem assinatura configurada."}</p>
      <p class="sub">Mudou a assinatura ou o nome no Gmail? Conecte de novo para atualizar.</p>`,
    acoes: [{ texto: "Desconectar", classe: "perigo", acao: async () => { await api("POST", "correio/desconectar", {}); Object.assign(EMAIL, { itens: [], aberta: null, compor: null }); telaEmail(); } },
      { texto: "Conectar de novo", acao: async () => { location.href = (await api("POST", "correio/conectar", {})).url; } }, { texto: "Fechar", classe: "primario", acao: () => {} }] });
}

// ── lista ──
async function emailLista(quieto = false, mais = false) {
  const vez = ++EMAIL.vezLista, caixa = $("#email-itens");
  if (!caixa) return;
  if (!quieto && !mais) { EMAIL.marcadas.clear(); emailMassa(); caixa.innerHTML = '<p class="sub email-aviso">Carregando…</p>'; }
  try {
    const q = new URLSearchParams({ pasta: EMAIL.pasta, busca: EMAIL.busca, etiqueta: EMAIL.etiqueta, pagina: mais ? EMAIL.proxima : "", quantos: quieto && !mais ? Math.min(50, Math.max(25, EMAIL.itens.length)) : 25 });
    const r = await api("GET", `correio/lista?${q}`);
    if (vez !== EMAIL.vezLista) return;
    EMAIL.itens = mais ? [...EMAIL.itens, ...r.itens.filter((x) => !EMAIL.itens.some((y) => y.id === x.id))] : r.itens;
    EMAIL.proxima = r.proxima;
    emailDesenharLista();
  } catch (e) { if (vez === EMAIL.vezLista && !quieto && $("#email-itens")) $("#email-itens").innerHTML = `<p class="erro email-aviso">${esc(e.message)}</p>`; }
}

function emailDesenharLista() {
  const caixa = $("#email-itens");
  if (!caixa) return;
  const nome = Object.fromEntries(EMAIL.etiquetas.map((e) => [e.id, e.nome]));
  caixa.innerHTML = EMAIL.itens.map((m) => `<div class="email-item${m.nao_lida ? " nova" : ""}${EMAIL.aberta?.id === m.id ? " aberta" : ""}">
      <input type="checkbox" data-marcar="${esc(m.id)}" aria-label="Selecionar"${EMAIL.marcadas.has(m.id) ? " checked" : ""}>
      <button type="button" class="email-abrir" data-abrir="${esc(m.id)}" data-rasc="${esc(m.rascunho_id || "")}"><span class="email-de">${esc(m.de)}${m.mensagens > 1 ? ` <small>${m.mensagens}</small>` : ""}</span><time>${emailData(m.data)}</time>
        <span class="email-assunto">${esc(m.assunto)}</span><span class="email-previa">${esc(m.previa)}</span>
        ${m.anexo || m.rascunho || m.etiquetas.length ? `<span class="email-marcas">${m.rascunho ? "<i>Rascunho</i>" : ""}${m.anexo ? "<i>Anexo</i>" : ""}${m.etiquetas.map((e) => nome[e] ? `<i>${esc(nome[e])}</i>` : "").join("")}</span>` : ""}</button>
      <button type="button" class="email-estrela" data-estrela="${esc(m.id)}" aria-pressed="${m.estrela}" aria-label="Estrela">${m.estrela ? "★" : "☆"}</button></div>`).join("")
    + (EMAIL.itens.length ? "" : `<p class="sub email-aviso">${EMAIL.busca ? "Nada encontrado." : "Nada por aqui."}</p>`) + (EMAIL.proxima ? '<button type="button" class="botao email-mais">Carregar mais</button>' : "");
  $$("[data-abrir]", caixa).forEach((b) => b.addEventListener("click", () => (EMAIL.pasta === "rascunhos" && b.dataset.rasc ? emailEditarRascunho(b.dataset.rasc) : emailAbrir(b.dataset.abrir))));
  $$("[data-marcar]", caixa).forEach((c) => c.addEventListener("change", () => { EMAIL.marcadas[c.checked ? "add" : "delete"](c.dataset.marcar); emailMassa(); }));
  $$("[data-estrela]", caixa).forEach((b) => b.addEventListener("click", async () => {
    const m = EMAIL.itens.find((x) => x.id === b.dataset.estrela); if (!m) return;
    m.estrela = !m.estrela; emailDesenharLista();
    try { await api("POST", "correio/organizar", { ids: [m.id], acao: m.estrela ? "estrela" : "sem_estrela" }); } catch (e) { m.estrela = !m.estrela; emailDesenharLista(); avisar(e.message); }
  }));
  $(".email-mais", caixa)?.addEventListener("click", (e) => { e.target.disabled = true; emailLista(true, true); });
}

const emailBotoes = () => (EMAIL.pasta === "lixeira" ? [["restaurar", "Restaurar"]] : EMAIL.pasta === "spam" ? [["nao_spam", "Não é spam"], ["lixeira", "Excluir"]]
  : [["arquivar", "Arquivar"], ["nao_lida", "Não lido"], ["spam", "Spam"], ["lixeira", "Excluir"]]);

function emailMassa() {
  const el = $(".email-massa"), n = EMAIL.marcadas.size;
  if (!el) return;
  el.hidden = !n;
  el.innerHTML = `<strong>${n} selecionada${n > 1 ? "s" : ""}</strong>${[["lida", "Lido"], ...emailBotoes()].map(([a, t]) => `<button type="button" class="botao" data-massa="${a}">${t}</button>`).join("")}`;
  $$("[data-massa]", el).forEach((b) => b.addEventListener("click", () => emailOrganizar([...EMAIL.marcadas], b.dataset.massa)));
}

async function emailOrganizar(ids, acao, etiqueta = "") {
  try {
    await api("POST", "correio/organizar", { ids, acao, etiqueta });
    avisar(EMAIL_FEITO[acao] || "Feito");
    EMAIL.marcadas.clear(); emailMassa();
    if (EMAIL.aberta && ids.includes(EMAIL.aberta.id) && !["etiquetar", "tirar_etiqueta", "lida"].includes(acao)) emailVazio();
    await emailLista(true); atualizarSelo();
  } catch (e) { avisar(e.message); }
}

// ── conversa ──
function emailVazio() {
  EMAIL.aberta = null; EMAIL.compor = null;
  const p = $(".email-leitura"); if (!p) return;
  $(".email-caixa").classList.remove("lendo");
  p.innerHTML = '<p class="sub email-aviso">Escolha uma conversa para ler, ou toque em Escrever.</p>';
  emailDesenharLista();
}

async function emailAbrir(id) {
  if (EMAIL.compor && !(await emailLargar())) return;
  const vez = ++EMAIL.vez, p = $(".email-leitura");
  $(".email-caixa").classList.add("lendo");
  p.innerHTML = '<p class="sub email-aviso">Abrindo…</p>';
  try {
    const c = await api("GET", `correio/conversa/${encodeURIComponent(id)}`);
    if (vez !== EMAIL.vez) return;
    EMAIL.aberta = c;
    if ($(".email-leitura")) emailDesenharConversa();
    if (c.nao_lida) {
      const m = EMAIL.itens.find((x) => x.id === id); if (m) m.nao_lida = false;
      api("POST", "correio/organizar", { ids: [id], acao: "lida" }).then(atualizarSelo).catch(() => {});
    }
    emailDesenharLista();
  } catch (e) {
    if (vez !== EMAIL.vez || !$(".email-leitura")) return;
    p.innerHTML = `<button type="button" class="botao email-voltar">Voltar</button><p class="erro email-aviso">${esc(e.message)}</p>`;
    $(".email-voltar", p).addEventListener("click", emailVazio);
  }
}

function emailDesenharConversa() {
  const c = EMAIL.aberta, p = $(".email-leitura"), msgs = c.mensagens, ultima = [...msgs].reverse().find((m) => !m.rascunho_id) || msgs.at(-1);
  $(".email-caixa").classList.add("lendo");
  p.innerHTML = `<div class="email-barra"><button type="button" class="botao email-voltar">Voltar</button>${emailBotoes().filter(([a]) => a !== "arquivar" || c.na_entrada).map(([a, t]) => `<button type="button" class="botao" data-uma="${a}">${t}</button>`).join("")}
      <button type="button" class="botao" data-etiquetar>Etiquetas</button><button type="button" class="botao" data-resumir>Resumir</button></div>
    <h2 class="email-titulo">${esc(c.assunto)}</h2><div class="email-resumo" hidden></div>
    ${msgs.map((m, i) => `<article class="email-msg${i < msgs.length - 1 && !m.nao_lida ? " fechada" : ""}" data-msg="${i}">
        <button type="button" class="email-cab"><strong>${esc(m.de.nome)}</strong><time>${emailData(m.data, true)}</time><span>${m.rascunho_id ? "Rascunho" : `${esc(m.de.email)} para ${esc(m.para.map((x) => x.nome).join(", ") || "?")}${m.cc.length ? `, cópia ${esc(m.cc.map((x) => x.nome).join(", "))}` : ""}`}</span><em>${esc(m.previa)}</em></button>
        <div class="email-dentro"></div></article>`).join("")}
    ${ultima && !ultima.rascunho_id ? `<div class="email-responder"><button type="button" class="botao primario" data-modo="responder">Responder</button>${ultima.para.length + ultima.cc.length > 1 ? '<button type="button" class="botao" data-modo="todos">Responder a todos</button>' : ""}<button type="button" class="botao" data-modo="encaminhar">Encaminhar</button></div>` : ""}`;
  const encher = (art) => {
    const m = msgs[+art.dataset.msg], d = $(".email-dentro", art);
    if (d.childElementCount) return;
    if (m.rascunho_id) { d.innerHTML = `<p class="email-texto">${esc(m.texto)}</p><button type="button" class="botao">Continuar escrevendo</button>`; $("button", d).addEventListener("click", () => emailEditarRascunho(m.rascunho_id)); return; }
    const anexos = m.anexos.filter((a) => !a.embutido);
    d.innerHTML = `${m.html ? '<p class="email-fora" hidden>Imagens da internet bloqueadas. <button type="button" class="botao">Mostrar</button></p><iframe class="email-quadro" title="Conteúdo do e-mail" sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"></iframe>' : `<p class="email-texto">${esc(m.texto)}</p>`}
      ${anexos.length ? `<div class="email-anexos">${anexos.map((a) => `<a href="/correio/anexo/${encodeURIComponent(m.id)}/${encodeURIComponent(a.parte)}" download><strong>${esc(a.nome)}</strong><span>${emailTamanho(a.tamanho)}</span></a>`).join("")}</div>` : ""}`;
    if (!m.html) return;
    const q = $("iframe", d), url = `/correio/corpo/${encodeURIComponent(m.id)}`;
    const medir = () => { try { q.style.height = `${Math.max(60, q.contentDocument.documentElement.scrollHeight + 4)}px`; } catch (_) { q.style.height = "60vh"; } };
    q.addEventListener("load", () => { q.style.height = "0px"; medir(); [300, 1200].forEach((t) => setTimeout(medir, t)); });
    q.src = url;
    api("GET", `correio/imagens/${encodeURIComponent(m.id)}`).then((r) => { $(".email-fora", d).hidden = !r.tem; }).catch(() => {});
    $(".email-fora button", d).addEventListener("click", () => { q.src = `${url}?imagens=1`; $(".email-fora", d).hidden = true; });
  };
  $$(".email-msg", p).forEach((a) => { if (!a.classList.contains("fechada")) encher(a); $(".email-cab", a).addEventListener("click", () => { a.classList.toggle("fechada"); if (!a.classList.contains("fechada")) encher(a); }); });
  $(".email-voltar", p).addEventListener("click", emailVazio);
  $$("[data-uma]", p).forEach((b) => b.addEventListener("click", () => emailOrganizar([c.id], b.dataset.uma)));
  $("[data-etiquetar]", p).addEventListener("click", emailEtiquetar);
  $("[data-resumir]", p).addEventListener("click", async (e) => {
    const b = e.target, r = $(".email-resumo", p); b.disabled = true; r.hidden = false; r.textContent = "Lendo a conversa…";
    try { r.textContent = (await api("POST", `correio/resumir/${encodeURIComponent(c.id)}`, {})).texto.replace(/\*\*/g, ""); } catch (err) { r.textContent = `Não consegui resumir: ${err.message}`; }
    b.disabled = false;
  });
  $$("[data-modo]", p).forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true;
    try { const d = await api("GET", `correio/preparar/${encodeURIComponent(ultima.id)}?modo=${b.dataset.modo}`); emailComecar({ ...d, conversa: c.id }); } catch (e) { avisar(e.message); b.disabled = false; }
  }));
}

function emailEtiquetar() {
  const c = EMAIL.aberta, tem = new Set(c.etiquetas);
  dialogo({ titulo: "Etiquetas", corpo: `<div class="campos">${EMAIL.etiquetas.map((e) => campo({ nome: e.id, rotulo: e.nome, tipo: "checkbox", valor: tem.has(e.id) })).join("")}${campo({ nome: "_nova", rotulo: "Criar uma etiqueta", largo: true })}</div>`,
    acoes: [{ texto: "Cancelar", acao: () => {} }, { texto: "Salvar", classe: "primario", enviar: true, acao: async (v) => {
      if (v._nova.trim()) { const n = await api("POST", "correio/etiquetas", { nome: v._nova }); EMAIL.etiquetas.push(n); v[n.id] = true; }
      for (const e of EMAIL.etiquetas) if (!!v[e.id] !== tem.has(e.id)) await api("POST", "correio/organizar", { ids: [c.id], acao: v[e.id] ? "etiquetar" : "tirar_etiqueta", etiqueta: e.id });
      c.etiquetas = EMAIL.etiquetas.filter((e) => v[e.id]).map((e) => e.id); avisar("Etiquetas salvas"); emailLista(true);
    } }] });
}

// ── escrever ──
// Chamado também pelo Nero, de qualquer tela: abre o e-mail pronto para revisar.
async function emailEscrever(d) {
  let base = { para: "", cc: "", assunto: "", texto: "", responder_a: "", anexos: [], mensagem: "" };
  if (d.responder_a) {
    try { base = await api("GET", `correio/preparar/${encodeURIComponent(d.responder_a)}?modo=responder`); } catch (e) { avisar(`Não achei o e-mail original: ${e.message}`); }
  }
  const novo = { ...base, ...Object.fromEntries(Object.entries(d).filter(([k, v]) => v && ["para", "cc", "cco", "assunto", "texto"].includes(k))) };
  if (EMAIL.compor && !(await emailLargar())) return;
  EMAIL.compor = emailNovoEstado(novo);
  if ($(".email-leitura")) emailCompositor(); else location.hash = "#/email";
}
const emailNovoEstado = (d) => ({ para: "", cc: "", cco: "", assunto: "", texto: "", responder_a: "", rascunho: "", conversa: "", ...d, trazer: { mensagem: d.mensagem || "", partes: d.anexos || [] }, mudou: !!d.texto, sel: null });

async function emailComecar(d) { if (EMAIL.compor && !(await emailLargar())) return; EMAIL.compor = emailNovoEstado({ ...d }); EMAIL.compor.mudou = false; emailCompositor(); }

async function emailEditarRascunho(id) {
  if (EMAIL.compor && !(await emailLargar())) return;
  try { emailComecar(await api("GET", `correio/rascunho/${encodeURIComponent(id)}`)); } catch (e) { avisar(e.message); }
}

// Sair de um e-mail pela metade guarda o rascunho no Gmail.
async function emailLargar() {
  const c = EMAIL.compor;
  emailColher();
  if (c?.mudou && (c.texto.trim() || c.para || c.assunto)) {
    try { await emailSalvar(); avisar("Guardei nos rascunhos"); } catch (e) { avisar(`Não consegui guardar o rascunho: ${e.message}`); return false; }
  }
  EMAIL.compor = null;
  return true;
}

function emailColher() {
  const f = $("#email-compor"), c = EMAIL.compor;
  if (f && c) for (const k of ["para", "cc", "cco", "assunto", "texto"]) c[k] = f.elements[k].value;
}

function emailCorpo() {
  const c = EMAIL.compor;
  return { para: c.para, cc: c.cc, cco: c.cco, assunto: c.assunto, texto: c.texto, responder_a: c.responder_a, rascunho: c.rascunho,
    trazer: { mensagem: c.trazer.mensagem, partes: c.trazer.partes.map((p) => p.parte) }, anexos: c.sel ? exigirAnexosProntos(c.sel) : [] };
}

async function emailSalvar() {
  const c = EMAIL.compor, r = await api("POST", "correio/rascunho", emailCorpo());
  Object.assign(c, { rascunho: r.rascunho, mudou: false, trazer: { mensagem: r.mensagem, partes: r.anexos } });
  c.sel?.limpar(); emailTrazidos();
}

function emailTrazidos() {
  const el = $("#email-trazidos"), c = EMAIL.compor;
  if (!el || !c) return;
  el.innerHTML = c.trazer.partes.map((p, i) => `<span class="anexo-chip"><span class="anexo-nome">${esc(p.nome)}</span><span class="meta">${emailTamanho(p.tamanho)}</span><button type="button" class="anexo-tirar" data-soltar="${i}" aria-label="Tirar ${esc(p.nome)}">×</button></span>`).join("");
  $$("[data-soltar]", el).forEach((b) => b.addEventListener("click", () => { c.trazer.partes.splice(+b.dataset.soltar, 1); c.mudou = true; emailTrazidos(); }));
}

function emailCompositor() {
  const c = EMAIL.compor, p = $(".email-leitura");
  $(".email-caixa").classList.add("lendo");
  p.innerHTML = `<form id="email-compor" autocomplete="off"><div class="email-barra"><button type="button" class="botao" data-fechar>Voltar</button><span class="email-situacao sub" role="status">${c.rascunho ? "Rascunho" : ""}</span>
        <button class="botao" type="button" data-descartar>Descartar</button><button class="botao" type="button" data-guardar>Salvar rascunho</button><button class="botao primario" type="submit">Enviar</button></div>
      <label>Para<input name="para" list="email-contatos" value="${esc(c.para)}" placeholder="nome@empresa.com"></label>
      <details${c.cc || c.cco ? " open" : ""}><summary>Cópia</summary><label>Cc<input name="cc" list="email-contatos" value="${esc(c.cc)}"></label><label>Cco<input name="cco" list="email-contatos" value="${esc(c.cco)}"></label></details>
      <label>Assunto<input name="assunto" value="${esc(c.assunto)}"></label><datalist id="email-contatos"></datalist>
      <textarea name="texto" rows="13" aria-label="Mensagem" placeholder="Escreva aqui">${esc(c.texto)}</textarea>
      <p class="sub">${EMAIL.conta.assinatura ? "Sua assinatura do Gmail entra no fim." : ""}${c.responder_a ? " A mensagem original vai citada embaixo." : ""}</p>
      <div class="email-ia"><input aria-label="O que você quer dizer" placeholder="${c.responder_a ? "Ex.: aceita, mas pede para começar dia 10" : "Ex.: cobra a aprovação do logo, com jeito"}"><button type="button" class="botao">Escrever com IA</button></div>
      <div id="email-trazidos" class="anexos-lista"></div><div id="email-anexar"></div></form>`;
  const f = $("#email-compor"), dizer = (t) => { const s = $(".email-situacao", f); if (s) s.textContent = t; };
  c.sel = seletorAnexos($("#email-anexar"), f);
  emailTrazidos();
  f.addEventListener("input", (e) => {
    if (e.target.closest(".email-ia")) return;
    c.mudou = true; emailColher();
    if (["para", "cc", "cco"].includes(e.target.name)) {
      const partes = e.target.value.split(","), fim = partes.pop().trim(), antes = partes.map((x) => `${x.trim()}, `).join("");
      clearTimeout(emailCompositor.t);
      if (fim.length > 1 && !/>$/.test(fim)) emailCompositor.t = setTimeout(() => api("GET", `correio/contatos?busca=${encodeURIComponent(fim)}`).then((l) => {
        const dl = $("#email-contatos"); if (dl) dl.innerHTML = l.map((x) => `<option value="${esc(`${antes}${x.nome.replace(/[",<>]/g, " ")} <${x.email}>`)}">${esc(x.cliente ? "cliente" : "")}</option>`).join("");
      }).catch(() => {}), 350);
    }
  });
  $("[data-fechar]", f).addEventListener("click", async () => { if (await emailLargar()) { if (EMAIL.aberta) emailDesenharConversa(); else emailVazio(); emailLista(true); } });
  $("[data-guardar]", f).addEventListener("click", async () => { emailColher(); dizer("Salvando…"); try { await emailSalvar(); dizer("Rascunho salvo"); } catch (e) { dizer(""); avisar(e.message); } });
  $("[data-descartar]", f).addEventListener("click", async () => {
    emailColher();
    if ((c.texto.trim() || c.rascunho) && !(await confirmarAcao("Descartar este e-mail? O rascunho é apagado.", "Descartar"))) return;
    try { if (c.rascunho) await api("DELETE", `correio/rascunho/${encodeURIComponent(c.rascunho)}`); } catch (e) { avisar(e.message); }
    EMAIL.compor = null; if (EMAIL.aberta) emailDesenharConversa(); else emailVazio(); emailLista(true);
  });
  $(".email-ia button", f).addEventListener("click", async (e) => {
    const b = e.target; emailColher(); b.disabled = true; b.textContent = "Escrevendo…";
    try {
      const r = await api("POST", "correio/redigir", { pedido: $(".email-ia input", f).value, conversa: c.responder_a ? c.conversa : "", atual: c.texto, para: c.para });
      if (EMAIL.compor === c && r.texto) { c.texto = r.texto; f.elements.texto.value = r.texto; c.mudou = true; }
    } catch (err) { avisar(err.message); }
    b.disabled = false; b.textContent = "Escrever com IA";
  });
  f.addEventListener("submit", async (e) => {
    e.preventDefault(); emailColher();
    if (!c.assunto.trim() && !(await confirmarAcao("Enviar sem assunto?", "Enviar"))) return;
    if (/\[[^\]\n]{2,60}\]/.test(c.texto) && !(await confirmarAcao("Ainda há trechos entre [colchetes] para completar. Enviar assim?", "Enviar"))) return;
    const b = $("button[type=submit]", f); b.disabled = true; dizer("Enviando…");
    try {
      await api("POST", "correio/enviar", emailCorpo());
      avisar("E-mail enviado"); EMAIL.compor = null;
      if (EMAIL.aberta && EMAIL.aberta.id === c.conversa) emailAbrir(c.conversa); else emailVazio();
      emailLista(true);
    } catch (err) { b.disabled = false; dizer(""); avisar(err.message); }
  });
  if (!c.para) f.elements.para.focus(); else { f.elements.texto.focus(); f.elements.texto.setSelectionRange(0, 0); }
}
// Trocar de tela com um e-mail pela metade guarda o rascunho (com os anexos); ao voltar, ele está lá.
window.addEventListener("hashchange", () => {
  emailColher();
  const c = EMAIL.compor;
  if (c?.mudou && $("#email-compor") && (c.texto.trim() || c.para)) { try { emailSalvar().catch(() => {}); } catch (_) { /* anexo ainda subindo */ } }
}, true);
