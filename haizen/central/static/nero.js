// ── Nero: o assistente que acompanha todas as telas (chat e chamada) ──────────
// A chamada é voz com voz: o microfone vai direto para o modelo e a resposta volta falada, sem
// passar por texto. Este arquivo cuida do som, da janelinha e das ações que são da página (ler e
// trocar de tela). O que mexe em dados passa por /api/nero, no servidor.
const NERO = {
  tela: "", caixa: null, msgs: [], estado: null, ligado: false, modo: "", fase: "", mudo: false, inicio: 0, relogio: 0, atividade: 0,
  ws: null, pronto: false, retomar: "", tentativa: 0, quedas: 0, mic: null, som: null, geracao: 0,
  ouvi: "", falei: "", acoes: [], nivel: 0, pedidos: 0, pensando: 0, anexos: null, rascunho: false,
};
const NERO_FASES = { ligando: "Ligando…", ouvindo: "Ouvindo você", falando: "Falando", pensando: "Vendo isso…", reconectando: "Reconectando…" };
const NERO_ICONES = {
  fone: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6.6 3.5 9.3 4l1.3 4-2 1.6a13 13 0 0 0 5.8 5.8l1.6-2 4 1.3.5 2.7a2 2 0 0 1-2 2.3A16.5 16.5 0 0 1 4.3 5.500a2 2 0 0 1 2.3-2Z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>',
  mic: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3ZM5 11a7 7 0 0 0 14 0M12 18v3" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/><path class="nero-risco" d="M4 4l16 16" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
  clipe: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m20 11-8.5 8.500a5 5 0 0 1-7-7L13 4a3.3 3.3 0 0 1 4.7 4.700L9.3 17a1.7 1.7 0 0 1-2.4-2.400L14.5 7" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
};
const NERO_ROSTO = '<span class="nero-rosto" aria-hidden="true"><i class="nero-olho"></i><i class="nero-olho"></i></span>';

const neroNomeDaTela = (tela) => $(`.trilho nav a[data-rota="${tela}"] span`)?.textContent?.trim() || "Início";
const neroSemPrefixo = (t) => String(t || "").replace(/^\[Pedido feito na tela [^\n]*\]\n/, "");

// O texto visível da tela. Campos, senhas e o próprio Nero ficam de fora; o WhatsApp também, porque são conversas de clientes.
function neroLerTela() {
  if (NERO.tela === "whatsapp") return { tela: "WhatsApp", texto: "As conversas de clientes não são lidas por aqui. Para resumir ou responder, use pedir_ao_atlas." };
  const dialogo = $("#dialogo");
  const alvos = dialogo?.open ? [dialogo, main] : [main];
  if (document.body.classList.contains("sede") && !document.body.classList.contains("janela-aberta")) alvos.push($("#sede"));
  const linhas = [];
  for (const alvo of alvos.filter(Boolean)) {
    const passeio = document.createTreeWalker(alvo, NodeFilter.SHOW_TEXT);
    let bloco = null, linha = "";
    while (passeio.nextNode()) {
      const no = passeio.currentNode, pai = no.parentElement, texto = no.textContent.replace(/\s+/g, " ").trim();
      if (!texto || !pai || pai.closest("textarea,select,input,script,style,.acessos,[hidden]") || !pai.getClientRects().length) continue;
      const dono = pai.closest("p,li,tr,h1,h2,h3,h4,button,label,article,section,div");
      if (dono !== bloco && linha) { linhas.push(linha); linha = ""; }
      bloco = dono; linha += (linha ? " | " : "") + texto;
    }
    if (linha) linhas.push(linha);
  }
  if (NERO.tela === "email" && EMAIL.aberta) linhas.unshift(`[conversa de e-mail aberta: id ${EMAIL.aberta.id}; para ler tudo, consultar email_ler]`);
  return { tela: neroNomeDaTela(NERO.tela), texto: linhas.join("\n").slice(0, 6000) || "(tela sem texto)" };
}

function neroNaTela(tela) {
  NERO.tela = tela;
  if (typeof PONTE !== "undefined" && (PONTE || EXPORTANDO || EMBUTIDO)) { NERO.caixa?.remove(); NERO.caixa = null; return; }
  if (!NERO.caixa) neroMontar();
  $(".nero-onde", NERO.caixa).textContent = `Vendo: ${neroNomeDaTela(tela)}`;
}

function neroMontar() {
  document.body.insertAdjacentHTML("beforeend", `<div id="nero">
    <div class="nero-pilula" hidden><button type="button" class="nero-abrir" aria-label="Abrir a chamada">${NERO_ROSTO}<span class="nero-tempo">0:00</span></button>
      <button type="button" class="nero-mudo" aria-pressed="false" aria-label="Silenciar microfone">${NERO_ICONES.mic}</button>
      <button type="button" class="nero-desligar" aria-label="Desligar">${NERO_ICONES.fone}</button></div>
    <button type="button" class="nero-botao nero-abrir" aria-label="Falar com o Nero">${NERO_ROSTO}<span>Nero</span></button>
    <section class="nero-painel" hidden aria-label="Nero, assistente do Atlas">
      <header>${NERO_ROSTO}<div><strong>Nero</strong><span class="nero-onde"></span></div>
        <button type="button" class="nero-ligar">${NERO_ICONES.fone}<span>Ligar</span></button>
        <button type="button" class="nero-fechar" aria-label="Minimizar">–</button></header>
      <div class="nero-chamada" hidden>
        <div class="nero-palco">${NERO_ROSTO}</div>
        <p class="nero-fase" role="status"></p><p class="nero-legenda"></p>
        <div class="nero-controles"><button type="button" class="nero-mudo" aria-pressed="false">${NERO_ICONES.mic}<span>Silenciar</span></button><span class="nero-tempo">0:00</span>
          <button type="button" class="nero-desligar">${NERO_ICONES.fone}<span>Desligar</span></button></div>
      </div>
      <div class="nero-confirma" role="alert" hidden><p></p><button type="button" class="botao" data-conf="0">Cancelar</button><button type="button" class="botao primario" data-conf="1">Confirmar</button></div>
      <div class="nero-msgs" aria-live="polite"></div>
      <div class="nero-anexos"></div>
      <form class="nero-form"><button type="button" class="nero-clipe" aria-label="Anexar arquivo">${NERO_ICONES.clipe}</button>
        <textarea rows="1" placeholder="Pergunte ou peça algo" aria-label="Mensagem para o Nero"></textarea><button class="botao primario" type="submit">Enviar</button></form>
    </section></div>`);
  const c = NERO.caixa = $("#nero"), campoTexto = $("textarea", c);
  NERO.anexos = seletorAnexos($(".nero-anexos", c), $(".nero-painel", c), { compacto: true });
  $$(".nero-abrir", c).forEach((b) => b.addEventListener("click", () => neroAbrir(true)));
  $(".nero-fechar", c).addEventListener("click", () => neroAbrir(false));
  $(".nero-ligar", c).addEventListener("click", neroLigar);
  $$(".nero-desligar", c).forEach((b) => b.addEventListener("click", () => neroDesligar()));
  $$(".nero-mudo", c).forEach((b) => b.addEventListener("click", () => { NERO.mudo = !NERO.mudo; neroPintar(); }));
  $(".nero-clipe", c).addEventListener("click", () => NERO.anexos.abrir());
  $$("[data-conf]", c).forEach((b) => b.addEventListener("click", async () => {
    const sim = b.dataset.conf === "1";
    try { await api("POST", "jarvis/confirmacao", { aceitar: sim }); neroConfirmacao(null); avisar(sim ? "Confirmado" : "Cancelado"); } catch (e) { avisar(e.message); }
  }));
  campoTexto.addEventListener("input", () => { campoTexto.style.height = "auto"; campoTexto.style.height = `${Math.min(campoTexto.scrollHeight, 130)}px`; });
  campoTexto.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $(".nero-form", c).requestSubmit(); } });
  $(".nero-form", c).addEventListener("submit", (e) => {
    e.preventDefault();
    let ids = [];
    try { ids = exigirAnexosProntos(NERO.anexos); } catch (err) { avisar(err.message); return; }
    const texto = campoTexto.value.trim();
    if (!texto && !ids.length) return;
    campoTexto.value = ""; campoTexto.style.height = "auto"; NERO.anexos.limpar();
    neroEnviar(texto, ids);
  });
  window.addEventListener("pagehide", () => { if (NERO.ligado) neroDesligar(""); });
}

async function neroAbrir(sim) {
  const c = NERO.caixa;
  $(".nero-painel", c).hidden = !sim;
  neroPintar();
  if (!sim) return;
  if (!NERO.msgs.length) {
    const h = await api("GET", "jarvis/historico?limite=30").catch(() => []);
    if (!NERO.msgs.length) NERO.msgs = h.map((m) => ({ ...m, texto: neroSemPrefixo(m.texto) }));
  }
  neroDesenhar();
  api("GET", "jarvis/estado").then((e) => neroConfirmacao(e.confirmacao)).catch(() => {});
  if (!NERO.ligado && matchMedia("(hover: hover)").matches) $("textarea", c).focus();
}

function neroDesenhar() {
  if (!NERO.caixa) return;
  const lista = $(".nero-msgs", NERO.caixa);
  lista.innerHTML = (NERO.msgs.length ? NERO.msgs.slice(-40).map((m) => balao({ ...m, origem: "" })).join("")
    : `<div class="nero-vazio"><p>Oi! Eu acompanho você em qualquer tela. Pergunte sobre o que está vendo, peça algo ou me ligue.</p>
        <button type="button" class="sugestao">Como está meu dia?</button><button type="button" class="sugestao">Resume esta tela</button><button type="button" class="sugestao">O que os agentes estão fazendo?</button></div>`)
    + (NERO.pedidos ? '<div class="msg ele pensando"><p>Trabalhando no seu pedido…</p></div>' : NERO.pensando ? '<div class="msg ele pensando"><p>Pensando…</p></div>' : "");
  $$(".sugestao", lista).forEach((b) => b.addEventListener("click", () => neroEnviar(b.textContent)));
  hidratarAnexos(lista);
  lista.scrollTop = lista.scrollHeight;
}

function neroConfirmacao(conf) {
  if (!NERO.caixa) return;
  const el = $(".nero-confirma", NERO.caixa);
  el.hidden = !conf;
  if (conf) $("p", el).textContent = `Confirmar: ${conf.titulo}${conf.detalhe ? ` (${conf.detalhe})` : ""}?`;
}

function neroIrPara(tela) {
  if (!Object.hasOwn(ROTAS, tela)) return { erro: "essa tela não existe" };
  location.hash = `#/${tela}`;
  return { resultado: `tela ${neroNomeDaTela(tela)} aberta; para ver o que há nela, chame ler_tela` };
}

// O pedido grande: o Atlas (Claude) executa, com as aprovações de sempre.
async function neroPedirAoAtlas(pedido, { anexos = [], mostrar = false } = {}) {
  const def = CHAT_TELAS[NERO.tela], prefixo = def ? `[Pedido feito na tela ${def.nome}. ${def.contexto}]\n` : "";
  NERO.pedidos += 1; neroDesenhar();
  try {
    const r = await api("POST", "jarvis/mensagem", { texto: prefixo + pedido, anexos });
    if (mostrar) NERO.msgs.push({ papel: "jarvis", texto: r.resposta, acoes: r.acoes });
    neroConfirmacao(r.confirmacao);
    neroAtualizarTela();
    return { resultado: r.resposta, ...(r.confirmacao ? { atencao: "falta ele confirmar no botão que apareceu na tela" } : {}) };
  } catch (e) {
    if (mostrar) NERO.msgs.push({ papel: "jarvis", texto: `Não consegui: ${e.message}` });
    return { erro: e.message };
  } finally { NERO.pedidos -= 1; neroDesenhar(); }
}

// Mostra na tela o que acabou de mudar, sem atrapalhar quem está digitando.
function neroAtualizarTela() {
  const digitando = document.activeElement?.closest?.("#conteudo, #dialogo") && /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
  if ($("#dialogo").open || digitando || !CHAT_TELAS[NERO.tela] && !["tarefas", "agenda", "painel", "email"].includes(NERO.tela)) return;
  ROTAS[NERO.tela]?.()?.catch?.(() => {});
}

async function neroEnviar(texto, ids = []) {
  NERO.msgs.push({ papel: "usuario", texto: texto + ids.map((id) => `\n[anexo:${id}]`).join("") });
  if (NERO.ligado && NERO.modo === "viva" && NERO.pronto && !ids.length) {       // escreveu durante a chamada: ele responde falando
    NERO.ws.send(JSON.stringify({ realtimeInput: { text: texto } }));
    NERO.ouvi = texto; NERO.rascunho = true; NERO.atividade = Date.now(); neroDesenhar();
    return;
  }
  if (ids.length) { await neroPedirAoAtlas(texto || "Veja os arquivos que enviei.", { anexos: ids, mostrar: true }); return; }
  NERO.pensando += 1; neroDesenhar();
  try {
    const lida = neroLerTela();
    const r = await api("POST", "nero/mensagem", { texto, tela: NERO.tela, tela_texto: lida.texto });
    if (r.abrir) neroIrPara(r.abrir);
    if (r.compor) { emailEscrever(r.compor); neroAbrir(false); avisar("E-mail pronto: revise e toque em Enviar"); }
    if (r.resposta) NERO.msgs.push({ papel: "jarvis", texto: r.resposta, acoes: r.acoes });
    if (r.encaminhar) neroPedirAoAtlas(r.encaminhar, { mostrar: true });
    else if ((r.acoes || []).some((a) => /^(criar_|organizar_)/.test(a))) neroAtualizarTela();
  } catch (e) {
    NERO.msgs.push({ papel: "jarvis", texto: `Não consegui responder: ${e.message}` });
  } finally { NERO.pensando -= 1; neroDesenhar(); }
}

// ── A chamada ────────────────────────────────────────────────────────────────
async function neroLigar() {
  if (NERO.ligado) return;
  const vez = ++NERO.geracao;
  Object.assign(NERO, { ligado: true, modo: "", mudo: false, inicio: 0, retomar: "", tentativa: 0, quedas: 0, ouvi: "", falei: "", acoes: [], rascunho: false, atividade: Date.now() });
  NERO.som = { ctx: new AudioContext(), fontes: new Set(), fim: 0 };       // criado no toque: no iPhone o som só sai assim
  NERO.som.volume = NERO.som.ctx.createAnalyser(); NERO.som.volume.fftSize = 256;
  NERO.som.volume.connect(NERO.som.ctx.destination);
  NERO.som.ctx.resume().catch(() => {});
  neroFase("ligando");
  try {
    NERO.estado = await api("GET", "nero/estado");
    if (vez !== NERO.geracao) return;
    if (!NERO.estado.chamada) throw new Error("A chamada ainda não está configurada no servidor. O chat funciona normalmente.");
    if (NERO.estado.chamada === "simples") { await neroChamadaSimples(vez); return; }
    NERO.modo = "viva";
    await neroMicrofone(vez);
    if (vez !== NERO.geracao) return;
    await neroConectar(vez);
  } catch (e) {
    if (vez !== NERO.geracao) return;
    neroDesligar(e.name === "NotAllowedError" ? "O navegador bloqueou o microfone. Libere nas permissões do site." : e.name === "NotFoundError" ? "Não achei um microfone neste aparelho." : e.message);
  }
}

async function neroMicrofone(vez) {
  if (!navigator.mediaDevices?.getUserMedia) throw new Error("Este navegador não libera o microfone. Abra o Atlas pelo endereço https.");
  const fluxo = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
  if (vez !== NERO.geracao) { fluxo.getTracks().forEach((t) => t.stop()); return; }
  const mic = NERO.mic = { fluxo, ctx: new AudioContext({ sampleRate: 16000 }), blocos: [], n: 0 };
  await mic.ctx.audioWorklet.addModule("/microfone.js");
  if (vez !== NERO.geracao) return;
  const no = new AudioWorkletNode(mic.ctx, "microfone");
  no.port.onmessage = (e) => {
    mic.blocos.push(e.data); mic.n += e.data.length;
    if (mic.n < 640) return;                                   // pedaços de 40 ms
    const pcm = new Int16Array(mic.n); let i = 0, soma = 0;
    for (const b of mic.blocos) for (const v of b) { pcm[i++] = NERO.mudo ? 0 : Math.max(-1, Math.min(1, v)) * 0x7fff; soma += v * v; }
    if (NERO.fase === "ouvindo") NERO.nivel = NERO.mudo ? 0 : Math.min(1, Math.sqrt(soma / mic.n) * 9);
    mic.blocos = []; mic.n = 0;
    if (!NERO.pronto || NERO.ws?.readyState !== 1 || NERO.ws.bufferedAmount > 200000) return;     // rede ruim: melhor perder um pedaço que atrasar tudo
    const bytes = new Uint8Array(pcm.buffer); let bin = "";
    for (const b of bytes) bin += String.fromCharCode(b);
    NERO.ws.send(JSON.stringify({ realtimeInput: { audio: { data: btoa(bin), mimeType: "audio/pcm;rate=16000" } } }));
  };
  mic.ctx.createMediaStreamSource(fluxo).connect(no);
}

async function neroConectar(vez) {
  const d = await api("POST", "nero/chamada", { tela: NERO.tela, retomar: NERO.retomar, tentativa: NERO.tentativa });
  if (vez !== NERO.geracao) return;
  const ws = NERO.ws = new WebSocket(d.url);
  ws.binaryType = "arraybuffer";
  NERO.pronto = false;
  const prazo = setTimeout(() => { if (!NERO.pronto && NERO.ws === ws) ws.close(); }, 12000);
  ws.onopen = () => ws.send(JSON.stringify({ setup: d.setup }));
  ws.onmessage = (e) => { if (NERO.ws === ws) neroRecebeu(JSON.parse(typeof e.data === "string" ? e.data : new TextDecoder().decode(e.data)), ws); };
  ws.onclose = (e) => {
    clearTimeout(prazo);
    if (NERO.ws !== ws || vez !== NERO.geracao) return;
    const conectou = NERO.pronto;
    NERO.pronto = false;
    if (!conectou && !NERO.retomar && NERO.tentativa < 2) NERO.tentativa += 1;          // voz ou modelo recusado: tenta a configuração mais simples
    else if (!conectou && NERO.retomar) { NERO.retomar = ""; NERO.quedas += 1; }        // a sessão antiga venceu: continua numa nova
    else NERO.quedas += 1;
    if (NERO.quedas > 3 || (!conectou && NERO.tentativa >= 2 && NERO.quedas > 0)) { neroDesligar(`A chamada caiu${e.reason ? `: ${e.reason.slice(0, 160)}` : "."}`); return; }
    if (NERO.inicio) neroFase("reconectando");
    setTimeout(() => { if (vez === NERO.geracao) neroConectar(vez).catch((err) => { if (vez === NERO.geracao) neroDesligar(err.message); }); }, NERO.quedas * 600);
  };
}

function neroRecebeu(m, ws) {
  if (m.setupComplete) {
    NERO.pronto = true; NERO.quedas = 0; NERO.atividade = Date.now();
    neroFase("ouvindo");
    if (!NERO.inicio) {
      NERO.inicio = Date.now();
      clearInterval(NERO.relogio); NERO.relogio = setInterval(neroTempo, 1000);
      ws.send(JSON.stringify({ realtimeInput: { text: "[A chamada começou agora. Atenda com uma saudação bem curta, como quem atende um amigo do trabalho.]" } }));
    }
    return;
  }
  if (m.sessionResumptionUpdate?.resumable) NERO.retomar = m.sessionResumptionUpdate.newHandle || NERO.retomar;
  if (m.goAway) ws.close();                                    // o Google troca a conexão a cada ~10 min: reconecta e segue
  if (m.toolCall) neroAgir(m.toolCall.functionCalls || []);
  const s = m.serverContent;
  if (!s) return;
  if (s.interrupted) { neroCalar(); neroFechaTurno(); neroFase("ouvindo"); }
  if (s.inputTranscription?.text) {
    NERO.ouvi += s.inputTranscription.text; NERO.atividade = Date.now(); neroLegenda("eu", NERO.ouvi);
  }
  for (const p of s.modelTurn?.parts || []) if (p.inlineData?.data) neroTocar(p.inlineData.data, +(p.inlineData.mimeType?.match(/rate=(\d+)/)?.[1] || 24000));
  if (s.outputTranscription?.text) { NERO.falei += s.outputTranscription.text; NERO.atividade = Date.now(); neroLegenda("ele", NERO.falei); }
  if (s.turnComplete) neroFechaTurno();
}

function neroTocar(b64, taxa) {
  const som = NERO.som, bin = atob(b64), n = bin.length >> 1;
  if (!som || !n) return;
  const buf = som.ctx.createBuffer(1, n, taxa), canal = buf.getChannelData(0);
  for (let i = 0; i < n; i += 1) { const v = bin.charCodeAt(2 * i) | (bin.charCodeAt(2 * i + 1) << 8); canal[i] = (v > 32767 ? v - 65536 : v) / 32768; }
  const fonte = som.ctx.createBufferSource();
  fonte.buffer = buf; fonte.connect(som.volume);
  som.fim = Math.max(som.fim, som.ctx.currentTime + 0.04);
  fonte.start(som.fim); som.fim += buf.duration;
  som.fontes.add(fonte);
  fonte.onended = () => { som.fontes.delete(fonte); if (!som.fontes.size && NERO.som === som && NERO.fase === "falando") neroFase("ouvindo"); };
  neroFase("falando");
}

function neroCalar() {
  const som = NERO.som;
  if (!som) return;
  som.fontes.forEach((f) => { f.onended = null; try { f.stop(); } catch (_) { /* já parou */ } });
  som.fontes.clear(); som.fim = 0;
}

function neroAgir(chamadas) {
  chamadas.forEach(async (c) => {
    const ws = NERO.ws, vez = NERO.geracao, args = c.args || {}, demorada = c.name === "pedir_ao_atlas";
    if (!demorada) neroFase("pensando");
    NERO.acoes.push(args.o_que || c.name);
    let r;
    try {
      if (c.name === "ler_tela") r = neroLerTela();
      else if (c.name === "abrir_tela") r = neroIrPara(args.tela);
      else if (c.name === "escrever_email") { emailEscrever(args); neroAbrir(false); r = { resultado: "e-mail aberto na tela, ainda não enviado: falta ele tocar em Enviar" }; }
      else if (c.name === "encerrar_chamada") { r = { resultado: "ok" }; neroEncerrarDepoisDeFalar(vez); }
      else if (demorada) r = await neroPedirAoAtlas(String(args.pedido || ""));
      else {
        r = await api("POST", "nero/ferramenta", { nome: c.name, args });
        if (/^(criar_|organizar_)/.test(c.name) && !r.erro) neroAtualizarTela();
      }
    } catch (e) { r = { erro: e.message }; }
    NERO.atividade = Date.now();
    if (vez !== NERO.geracao) { if (demorada) avisar("O Atlas terminou o seu pedido: veja no chat do Nero"); return; }
    if (NERO.ws === ws && ws.readyState === 1) {
      ws.send(JSON.stringify({ toolResponse: { functionResponses: [{ id: c.id, name: c.name, response: r, ...(demorada ? { scheduling: "WHEN_IDLE" } : {}) }] } }));
    } else if (demorada && NERO.ws?.readyState === 1 && NERO.pronto) {      // a conexão trocou enquanto ele trabalhava: conta por texto
      NERO.ws.send(JSON.stringify({ realtimeInput: { text: `[O pedido ao Atlas terminou. Conte o resultado: ${JSON.stringify(r).slice(0, 3000)}]` } }));
    }
    if (NERO.fase === "pensando") neroFase("ouvindo");
  });
}

function neroEncerrarDepoisDeFalar(vez) {
  const comeco = Date.now();
  const olhar = () => {
    if (vez !== NERO.geracao) return;
    const passou = Date.now() - comeco;
    if ((passou > 2500 && !NERO.som?.fontes.size) || passou > 12000) neroDesligar(); else setTimeout(olhar, 300);
  };
  setTimeout(olhar, 1500);
}

function neroFechaTurno() {
  const ouvi = NERO.ouvi.trim(), falei = NERO.falei.trim(), acoes = [...new Set(NERO.acoes)];
  if (!falei && !ouvi) return;
  if (!falei && NERO.modo === "viva" && NERO.pronto && NERO.ligado) return;       // ele ainda vai responder a isso
  if (ouvi && !NERO.rascunho) NERO.msgs.push({ papel: "usuario", texto: ouvi });
  if (falei) NERO.msgs.push({ papel: "jarvis", texto: falei, acoes });
  Object.assign(NERO, { ouvi: "", falei: "", acoes: [], rascunho: false });
  api("POST", "nero/anotar", { usuario: ouvi, nero: falei, acoes }).catch(() => {});
  neroDesenhar();
}

// Sem a chave da voz ao vivo: ouve, transcreve, o Atlas responde e a voz lê. Funciona, mas é mais lento.
async function neroChamadaSimples(vez) {
  NERO.modo = "simples";
  if (CONVERSA.ligada) desligarConversa();
  await ligarConversa(async (pcm, taxa) => {
    if (vez !== NERO.geracao || NERO.mudo || pcm.length < taxa * 0.4) return;
    const ouvi = ((await apiBin(`jarvis/ouvir?taxa=${taxa}`, pcm.buffer)).texto || "").trim();
    if (!ouvi || vez !== NERO.geracao) return;
    NERO.atividade = Date.now(); neroLegenda("eu", ouvi);
    NERO.msgs.push({ papel: "usuario", texto: ouvi }); neroDesenhar();
    const r = await api("POST", "jarvis/mensagem", { texto: ouvi, voz: true });
    NERO.msgs.push({ papel: "jarvis", texto: r.resposta, acoes: r.acoes }); neroDesenhar(); neroConfirmacao(r.confirmacao);
    if (vez !== NERO.geracao) return;
    NERO.atividade = Date.now(); neroLegenda("ele", r.resposta); neroFase("falando");
    await tocar(r.resposta);
  }, (estado) => { if (vez === NERO.geracao && NERO.ligado && estado !== "parado") neroFase({ gravando: "ouvindo", pensando: "pensando", falando: "falando" }[estado] || "ouvindo"); });
  if (vez !== NERO.geracao) { desligarConversa(); return; }
  NERO.inicio = Date.now(); clearInterval(NERO.relogio); NERO.relogio = setInterval(neroTempo, 1000);
}

function neroDesligar(motivo = "") {
  if (!NERO.ligado) return;
  NERO.pronto = false;
  neroFechaTurno();
  NERO.geracao += 1;
  const { ws, mic, som, modo } = NERO;
  neroCalar();
  Object.assign(NERO, { ligado: false, ws: null, mic: null, som: null, modo: "", nivel: 0, retomar: "" });
  clearInterval(NERO.relogio);
  try { ws?.close(); } catch (_) { /* já fechou */ }
  mic?.fluxo.getTracks().forEach((t) => t.stop());
  mic?.ctx.close().catch(() => {});
  som?.ctx.close().catch(() => {});
  if (modo === "simples") { JARVIS.som?.pause(); desligarConversa(); }
  neroFase("");
  if (motivo) avisar(motivo);
}

// ── Aparência ────────────────────────────────────────────────────────────────
function neroFase(fase) { NERO.fase = fase; neroPintar(); }

function neroLegenda(quem, texto) {
  const el = $(".nero-legenda", NERO.caixa);
  if (!el) return;
  el.dataset.quem = quem; el.textContent = texto.length > 170 ? `…${texto.slice(-170)}` : texto;
}

function neroTempo() {
  const s = Math.floor((Date.now() - NERO.inicio) / 1000);
  if (NERO.caixa) $$(".nero-tempo", NERO.caixa).forEach((el) => { el.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; });
  if (!NERO.pedidos && Date.now() - NERO.atividade > 240000) neroDesligar("Desliguei a chamada: 4 minutos sem conversa.");
}

function neroPintar() {
  const c = NERO.caixa;
  if (!c) return;
  const aberto = !$(".nero-painel", c).hidden;
  c.dataset.fase = NERO.fase || "parado";
  c.classList.toggle("em-chamada", NERO.ligado);
  $(".nero-botao", c).hidden = aberto || NERO.ligado;
  $(".nero-pilula", c).hidden = aberto || !NERO.ligado;
  $(".nero-chamada", c).hidden = !NERO.ligado;
  $(".nero-ligar", c).hidden = NERO.ligado;
  $(".nero-fase", c).textContent = NERO.mudo && NERO.fase === "ouvindo" ? "Microfone silenciado" : NERO_FASES[NERO.fase] || "";
  $$(".nero-mudo", c).forEach((b) => { b.setAttribute("aria-pressed", String(NERO.mudo)); const r = $("span", b); if (r) r.textContent = NERO.mudo ? "Ativar som" : "Silenciar"; });
  if (!NERO.ligado) { $(".nero-legenda", c).textContent = ""; $$(".nero-tempo", c).forEach((el) => { el.textContent = "0:00"; }); }
  else if (!NERO.animando) { NERO.animando = true; requestAnimationFrame(neroAnimar); }
}

function neroAnimar() {
  if (!NERO.ligado || !NERO.caixa) { NERO.animando = false; NERO.caixa?.style.setProperty("--nivel", 0); return; }
  if (NERO.fase === "falando" && NERO.som) {
    const d = new Uint8Array(NERO.som.volume.fftSize); NERO.som.volume.getByteTimeDomainData(d);
    let soma = 0; for (const v of d) soma += ((v - 128) / 128) ** 2;
    NERO.nivel = Math.min(1, Math.sqrt(soma / d.length) * 4);
  } else if (NERO.fase !== "ouvindo") NERO.nivel = 0;
  NERO.suave = (NERO.suave || 0) * 0.75 + NERO.nivel * 0.25;
  NERO.caixa.style.setProperty("--nivel", NERO.suave.toFixed(3));
  requestAnimationFrame(neroAnimar);
}
