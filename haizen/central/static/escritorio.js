/* Escritório isométrico do Atlas (pixel art desenhada em código, estilo "hotel de pixels").
   Só desenha e anima: os dados vêm de GET /api/escritorio (o mesmo que a tela de mesas usa) e os
   cliques chamam as ações que a central já tem. Nada aqui muda o funcionamento do sistema.

   Uso: const esc = EscritorioIso.criar(canvas, { aoAgente(nome), aoVoce(), aoAtlas(), aoQuadro() });
        esc.atualizar(dados);  esc.destruir();                                                     */
(function () {
  "use strict";

  const TW = 32, TH = 16;                 // losango do piso (pixels no buffer)
  const W = 30, H = 24;                   // tamanho do prédio em ladrilhos (y 19..23 = sala de Trade)
  const BW = 900, BH = 560;               // buffer de baixa resolução (ampliado sem suavizar)
  const OX = 404, OY = 118;               // onde fica o ladrilho (0,0) no buffer
  const ALT_PAREDE = 78;

  // ── Paleta (HAIZEN: petróleo e limão) ──────────────────────────────────────────────────────
  const C = {
    parede: "#1C3C46", paredeTopo: "#2A5562", faixa: "#9BC53D", janela: "#BFE3EA", janelaBrilho: "#E9F7F9",
    vidro: "rgba(190,228,236,0.42)", vidroAro: "#2C5562",
    pisoOpen: ["#ECE6D8", "#E3DCCB"], pisoRecep: ["#F3F3EF", "#E9E9E3"], pisoReuniao: ["#4F97A8", "#4890A1"],
    pisoCopa: ["#C99A63", "#BE8F57"], pisoSala: ["#2A4C56", "#26454F"],
    mesa: "#E9D8B8", mesaEscura: "#B99566", metal: "#5E6E72", monitor: "#1A262A", tela: "#3FA7C0", telaOn: "#9BE3F2",
    cadeira: "#2B3A3F", sofa: "#9BC53D", madeira: "#8E6238", planta: "#4E9A3A", plantaClara: "#79C04F", vaso: "#C2643B",
    papel: "#FFFFFF", pasta: "#E8B23A", quadro: "#FAFAF7", balcao: "#16323B", balcaoTopo: "#9BC53D",
    pele: ["#F2C9A6", "#D9A57B", "#B07A52", "#7C5235"], cabelo: ["#2B1D14", "#5A3A22", "#C98B3C", "#1D1D1D", "#8A4B2E", "#D8D0C4"],
    calca: ["#2E3A5A", "#3B3B3B", "#4A5D3A", "#5B4636"],
  };

  // ── Utilidades de desenho nítido (sem antialias: tudo por linhas de pixels) ──────────────
  let b;                                   // contexto do buffer
  const px = (x, y, w, h, cor) => { b.fillStyle = cor; b.fillRect(Math.round(x), Math.round(y), w, h); };

  function poligono(pts, cor) {
    let minY = Infinity, maxY = -Infinity;
    for (const p of pts) { minY = Math.min(minY, p[1]); maxY = Math.max(maxY, p[1]); }
    b.fillStyle = cor;
    for (let y = Math.floor(minY); y < Math.ceil(maxY); y++) {
      const yc = y + 0.5, xs = [];
      for (let i = 0; i < pts.length; i++) {
        const [x1, y1] = pts[i], [x2, y2] = pts[(i + 1) % pts.length];
        if ((y1 <= yc && y2 > yc) || (y2 <= yc && y1 > yc)) xs.push(x1 + (yc - y1) * (x2 - x1) / (y2 - y1));
      }
      xs.sort((a, c) => a - c);
      for (let i = 0; i + 1 < xs.length; i += 2) {
        const a = Math.round(xs[i]), c = Math.round(xs[i + 1]);
        if (c > a) b.fillRect(a, y, c - a, 1);
      }
    }
  }

  function linha(x0, y0, x1, y1, cor) {
    x0 = Math.round(x0); y0 = Math.round(y0); x1 = Math.round(x1); y1 = Math.round(y1);
    const dx = Math.abs(x1 - x0), dy = -Math.abs(y1 - y0), sx = x0 < x1 ? 1 : -1, sy = y0 < y1 ? 1 : -1;
    let e = dx + dy;
    b.fillStyle = cor;
    for (let n = 0; n < 2000; n++) {
      b.fillRect(x0, y0, 1, 1);
      if (x0 === x1 && y0 === y1) break;
      const e2 = 2 * e;
      if (e2 >= dy) { e += dy; x0 += sx; }
      if (e2 <= dx) { e += dx; y0 += sy; }
    }
  }

  function escurecer(hex, f) {
    const n = parseInt(hex.slice(1), 16);
    const r = Math.round(((n >> 16) & 255) * f), g = Math.round(((n >> 8) & 255) * f), bl = Math.round((n & 255) * f);
    return `rgb(${r},${g},${bl})`;
  }

  // Ladrilho (x,y) e altura z (pixels) -> ponto no buffer
  const P = (x, y, z = 0) => [OX + (x - y) * (TW / 2), OY + (x + y) * (TH / 2) - z];

  // Caixa isométrica: o tijolo de todos os móveis.
  function caixa(gx, gy, sx, sy, h, z, cor, opc = {}) {
    if (cor.startsWith("rgba")) {           // vidro: só as faces, translúcidas
      poligono([P(gx, gy + sy, z + h), P(gx + sx, gy + sy, z + h), P(gx + sx, gy + sy, z), P(gx, gy + sy, z)], cor);
      poligono([P(gx + sx, gy, z + h), P(gx + sx, gy + sy, z + h), P(gx + sx, gy + sy, z), P(gx + sx, gy, z)], cor);
      return;
    }
    const topo = opc.topo || cor;
    poligono([P(gx, gy + sy, z + h), P(gx + sx, gy + sy, z + h), P(gx + sx, gy + sy, z), P(gx, gy + sy, z)], opc.esq || escurecer(cor, 0.82));
    poligono([P(gx + sx, gy, z + h), P(gx + sx, gy + sy, z + h), P(gx + sx, gy + sy, z), P(gx + sx, gy, z)], opc.dir || escurecer(cor, 0.66));
    poligono([P(gx, gy, z + h), P(gx + sx, gy, z + h), P(gx + sx, gy + sy, z + h), P(gx, gy + sy, z + h)], topo);
    if (opc.contorno !== false) {
      const k = escurecer(cor.startsWith("#") ? cor : "#777777", 0.45);
      const a = P(gx, gy + sy, z + h), c = P(gx + sx, gy + sy, z + h), d = P(gx + sx, gy, z + h);
      linha(a[0], a[1], c[0], c[1], k); linha(c[0], c[1], d[0], d[1], k);
      const e = P(gx + sx, gy + sy, z); linha(c[0], c[1], e[0], e[1], k);
    }
  }

  // ── Planta do prédio ────────────────────────────────────────────────────────────────────────
  // Salas: (x0,y0,x1,y1) inclusive
  const SALAS = [
    { nome: "Sua sala", x0: 0, y0: 0, x1: 6, y1: 6, piso: C.pisoSala },
    { nome: "Reunião", x0: 8, y0: 0, x1: 15, y1: 6, piso: C.pisoReuniao },
    { nome: "Copa", x0: 17, y0: 0, x1: 23, y1: 6, piso: C.pisoCopa },
    { nome: "Recepção", x0: 0, y0: 8, x1: 6, y1: 17, piso: C.pisoRecep },
    { nome: "Estúdio", x0: 8, y0: 8, x1: 23, y1: 17, piso: C.pisoOpen },
    { nome: "Mídia", x0: 25, y0: 0, x1: 29, y1: 8, piso: ["#3D3A5C", "#383552"] },
    { nome: "Loja", x0: 25, y0: 10, x1: 29, y1: 17, piso: ["#E4CDA4", "#DBC398"] },
    { nome: "Trade", x0: 0, y0: 19, x1: 29, y1: 23, piso: ["#26353F", "#22313A"] },
  ];
  const PORTAS = new Set(["3,7", "12,7", "20,7", "7,3", "7,12", "16,3", "7,7", "24,4", "24,13", "27,9", "16,18", "27,18", "3,18"]);
  const horiz = (x, y) => (y === 7 && x < 24) || (y === 9 && x > 24) || y === 18;
  const vert = (x, y) => !horiz(x, y) && y < 18 && (x === 7 || x === 24 || (x === 16 && y < 7));
  const parede = (x, y) => !PORTAS.has(`${x},${y}`) && (horiz(x, y) || vert(x, y));
  function pisoDe(x, y) {
    for (const s of SALAS) if (x >= s.x0 && x <= s.x1 && y >= s.y0 && y <= s.y1) return s.piso;
    return C.pisoOpen;                       // corredores/portas
  }

  // Móveis fixos: {x,y,sx,sy,desenhar, bloqueia}
  function moveisFixos() {
    const m = [];
    const add = (o) => (m.push(o), o);
    // Sua sala: mesa de frente para a câmera, estante, planta, poltrona
    add({ x: 2, y: 2, sx: 2, sy: 1, tipo: "mesaChefe" });
    add({ x: 0, y: 0, sx: 2, sy: 0.6, tipo: "estante", rota: "skills", nome: "Skills" });
    add({ x: 5, y: 0, sx: 1, sy: 1, tipo: "cofre", rota: "financeiro", nome: "Financeiro" });
    add({ x: 2.3, y: 0, sx: 2.4, sy: 0.1, tipo: "tv", parede: "y", z: 30, h: 26, rota: "painel", nome: "Painel" });
    add({ x: 0, y: 2.1, sx: 0.1, sy: 1.8, tipo: "calendario", parede: "x", z: 28, h: 28, rota: "agenda", nome: "Agenda" });
    add({ x: 0, y: 5, sx: 1, sy: 1, tipo: "planta" });
    add({ x: 5, y: 5, sx: 1, sy: 1, tipo: "poltrona" });
    // Reunião: mesa longa, cadeiras, quadro na parede do fundo
    add({ x: 10, y: 2, sx: 4, sy: 2, tipo: "mesaReuniao" });
    for (const [cx, cy] of [[10, 1.25], [12, 1.25], [10, 4.15], [12, 4.15], [11, 4.15], [13, 4.15], [11, 1.25], [13, 1.25]])
      add({ x: cx + 0.2, y: cy, sx: 0.6, sy: 0.6, tipo: "cadeirinha", bloqueia: false });
    add({ x: 8, y: 0, sx: 1, sy: 1, tipo: "planta" });
    add({ x: 9.2, y: 0, sx: 3.6, sy: 0.1, tipo: "quadroProjetos", parede: "y", z: 24, h: 38, rota: "escritorio", nome: "Projetos e equipe" });
    add({ x: 13.2, y: 0, sx: 2.4, sy: 0.1, tipo: "cortica", parede: "y", z: 24, h: 34, rota: "tarefas", nome: "Tarefas" });
    add({ x: 15, y: 5, sx: 1, sy: 1, tipo: "flip", rota: "pipeline", nome: "Pipeline" });
    // Copa: sofá, mesinha, balcão com café, geladeira, plantas
    add({ x: 18, y: 1, sx: 3, sy: 1, tipo: "sofa" });
    add({ x: 18.5, y: 3, sx: 2, sy: 1, tipo: "mesinha" });
    add({ x: 22, y: 0, sx: 1, sy: 3, tipo: "balcaoCafe" });
    add({ x: 17, y: 0, sx: 1, sy: 0.8, tipo: "geladeira" });
    add({ x: 23, y: 5, sx: 1, sy: 1, tipo: "planta" });
    // Recepção: balcão do Atlas, letreiro, sofá de espera, plantas
    add({ x: 2, y: 11, sx: 3, sy: 1, tipo: "balcao" });
    add({ x: 0, y: 14, sx: 1, sy: 3, tipo: "sofaEspera" });
    add({ x: 6, y: 9, sx: 1, sy: 1, tipo: "planta" });
    add({ x: 6, y: 17, sx: 1, sy: 1, tipo: "planta" });
    add({ x: 3, y: 16.2, sx: 2, sy: 0.8, tipo: "arquivo", rota: "clientes", nome: "Clientes" });
    add({ x: 5.9, y: 14, sx: 1, sy: 1, tipo: "orelhao", rota: "whatsapp", nome: "WhatsApp" });
    // Estúdio: plantas e bebedouro
    add({ x: 23, y: 8, sx: 1, sy: 1, tipo: "rack", rota: "uso", nome: "Uso do Claude" });
    add({ x: 8, y: 17, sx: 1, sy: 1, tipo: "planta" });
    add({ x: 8.1, y: 14.6, sx: 0.7, sy: 0.7, tipo: "totem", rota: "agentes", nome: "Agentes" });
    add({ x: 23, y: 17, sx: 1, sy: 1, tipo: "bebedouro" });
    // Mídia: telão de tráfego, mesa do Google Ads, cantinho do social (luz e câmera)
    add({ x: 25.3, y: 0, sx: 3.6, sy: 0.1, tipo: "telao", parede: "y", z: 22, h: 40, rota: "trafego", nome: "Tráfego (Meta Ads)" });
    add({ x: 25.4, y: 4.4, sx: 2, sy: 1, tipo: "mesaAds", rota: "googleads", nome: "Google Ads" });
    add({ x: 28.2, y: 6.6, sx: 1, sy: 1, tipo: "estudioSocial", rota: "social", nome: "Social" });
    add({ x: 29, y: 1, sx: 0.9, sy: 0.9, tipo: "planta" });
    // Loja: prateleira de produtos, caixa e encomendas
    add({ x: 25.2, y: 10, sx: 3.4, sy: 0.7, tipo: "prateleira", rota: "ecommerce", nome: "E-commerce" });
    add({ x: 26.4, y: 14, sx: 2, sy: 1, tipo: "caixaLoja", rota: "ecommerce", nome: "E-commerce" });
    add({ x: 28.6, y: 16.2, sx: 1.2, sy: 1.2, tipo: "encomendas", rota: "ecommerce", nome: "E-commerce" });
    // Trade: parede de telas com gráficos, letreiro de cotações na parede, mesas dos operadores
    add({ x: 8.5, y: 19.05, sx: 9, sy: 0.35, tipo: "videowall", rota: "daytrade", nome: "Day trade ao vivo" });
    add({ x: 0, y: 19.4, sx: 0.1, sy: 4.2, tipo: "ticker", parede: "x", z: 40, h: 12, rota: "trade", nome: "Sala de Trade" });
    add({ x: 21.5, y: 19.3, sx: 2.2, sy: 1, tipo: "mesaRisco", rota: "trade", nome: "Sala de Trade" });
    add({ x: 0, y: 19, sx: 1, sy: 1, tipo: "planta" });
    add({ x: 29, y: 23, sx: 0.9, sy: 0.9, tipo: "planta" });
    add({ x: 26, y: 19.2, sx: 3, sy: 1, tipo: "sofa" });
    add({ x: 22.6, y: 23.2, sx: 6.6, sy: 0.12, tipo: "placaMesa", nome: "Mesa de operações", rota: "daytrade" });
    return m;
  }

  // Lugares das mesas do estúdio (5 por fileira, 3 fileiras)
  const MESAS = [];
  for (const y of [9, 12, 15]) for (const x of [9, 12, 15, 18, 21]) MESAS.push({ x, y });
  const ESPERA_VOCE = [[2, 4], [3, 4], [1, 4], [4, 4], [2, 5], [3, 5], [1, 5], [4, 5], [5, 3], [5, 4]];
  const COPA = [[18, 2.2], [19, 2.2], [20, 2.2], [21, 4], [17.6, 4], [21, 5], [19, 5.2], [18, 5.2], [20, 5.6], [17.4, 5.6]];
  const REUNIAO_GERENTE = [12, 5.3];
  // Trade: uma mesa por pessoa da equipe (técnico, fundamentos, macro, risco, operador)
  // + duas mesas da mesa de operações do day trade (os traders robôs)
  const MESAS_TRADE = [{ x: 3, y: 21.4 }, { x: 7, y: 21.4 }, { x: 11, y: 21.4 }, { x: 15, y: 21.4 }, { x: 19, y: 21.4 },
                       { x: 23, y: 21.6 }, { x: 26.4, y: 21.6 }];
  const TRADE_LIVRE = [[10, 20.4], [12.5, 20.5], [15, 20.4], [24.5, 21.2], [26.5, 20.9], [25.5, 22.6]];

  // ── Desenho dos móveis ──────────────────────────────────────────────────────────────────────
  function desenharMovel(o, t, estado) {
    const { x, y, sx, sy } = o;
    switch (o.tipo) {
      case "mesa":
      case "mesaChefe": {
        caixa(x, y, sx, sy, 13, 0, o.tipo === "mesaChefe" ? C.mesaEscura : C.mesa);
        if (o.tipo === "mesa") {             // monitor virado para a cadeira (e para a câmera)
          const on = o.ligado;
          caixa(x + 0.55, y + 0.25, 0.9, 0.14, 13, 13, C.monitor, { esq: on ? (Math.floor(t / 300) % 2 ? C.telaOn : C.tela) : "#24343A", contorno: false });
          caixa(x + 0.95, y + 0.3, 0.12, 0.12, 2, 13, C.metal, { contorno: false });
          if (o.extra === "2tela") caixa(x + 0.08, y + 0.3, 0.45, 0.14, 11, 13, C.monitor, { esq: on ? C.tela : "#24343A", contorno: false });
          if (o.extra === "mesa-digital") caixa(x + 0.15, y + 0.5, 0.4, 0.3, 1, 13, "#30363A", { contorno: false });
          if (o.extra === "calculadora") caixa(x + 1.55, y + 0.55, 0.25, 0.25, 2, 13, "#DDDDDD", { contorno: false });
          if (o.extra === "celular") caixa(x + 1.6, y + 0.5, 0.18, 0.28, 1, 13, "#222222", { contorno: false });
          if (o.extra === "claquete") caixa(x + 1.5, y + 0.45, 0.35, 0.3, 4, 13, "#222222", { topo: "#FFFFFF", contorno: false });
          for (let i = 0; i < Math.min(o.papeis || 0, 6); i++)   // trabalhos na fila desta mesa
            caixa(x + 1.45, y + 0.15, 0.4, 0.3, 1, 13 + i * 2, C.papel, { contorno: false, esq: "#DADADA", dir: "#C8C8C8" });
          caixa(x + 0.62, y + 1.3, 0.5, 0.5, 6, 0, C.cadeira, { contorno: false });       // cadeira (assento)
        } else {
          caixa(x + 0.4, y + 0.2, 0.6, 0.12, 10, 13, C.monitor, { contorno: false });    // monitor de costas p/ câmera
          for (let i = 0; i < Math.min(o.pastas || 0, 8); i++)
            caixa(x + 1.2, y + 0.4, 0.5, 0.35, 2, 13 + i * 3, C.pasta, { contorno: false });
          caixa(x + 0.7, y - 0.55, 0.6, 0.5, 6, 0, "#3B2A1F", { contorno: false });       // cadeira do chefe
          caixa(x + 0.7, y - 0.6, 0.6, 0.12, 16, 6, "#3B2A1F", { contorno: false });
        }
        break;
      }
      case "videowall": {
        caixa(x, y, sx, sy, 50, 0, "#11181C", { esq: "#0B1114", contorno: false });
        const fy = y + sy;
        for (let k = 0; k < 3; k++) {                       // três telas, cada uma com um gráfico de velas
          const a0 = 0.03 + k * 0.325, a1 = a0 + 0.3;
          const pt = (a, z) => P(x + sx * a, fy, z);
          poligono([pt(a0, 46), pt(a1, 46), pt(a1, 14), pt(a0, 14)], "#0D2430");
          for (let i = 0; i < 9; i++) {
            const a = a0 + (i + 0.5) / 9 * (a1 - a0);
            const base = 22 + 12 * Math.sin(i * 0.8 + k * 2 + t / 2600) + i * 0.6;
            const sobe = Math.sin(i * 1.7 + k + t / 1900) > -0.2;
            const [m0, m1] = [pt(a, base - 4), pt(a, base + 9)];
            linha(m0[0], m0[1], m1[0], m1[1], sobe ? "#6FD08C" : "#F0675B");
            const c0 = pt(a, base + (sobe ? 0 : 5)), c1 = pt(a, base + (sobe ? 6 : 1));
            px(c0[0] - 1, Math.min(c0[1], c1[1]), 3, Math.max(2, Math.abs(c1[1] - c0[1])), sobe ? "#6FD08C" : "#F0675B");
          }
        }
        const [ba, bb] = [P(x + sx * 0.03, fy, 8), P(x + sx * 0.97, fy, 8)];
        linha(ba[0], ba[1], bb[0], bb[1], "#9BC53D");
        break;
      }
      case "placaMesa": {                                   // faixa no chão: MESA DE OPERAÇÕES
        poligono([P(x, y), P(x + sx, y), P(x + sx, y + sy), P(x, y + sy)], "#9BC53D");
        break;
      }
      case "mesaRisco":
        caixa(x, y, sx, sy, 13, 0, "#3B2A2A", { topo: "#5A3B3B" });
        caixa(x + 0.3, y + 0.2, 0.9, 0.14, 13, 13, C.monitor, { esq: "#C2483B", contorno: false });
        caixa(x + 1.3, y + 0.25, 0.6, 0.14, 10, 13, C.monitor, { esq: "#E8B23A", contorno: false });
        break;
      case "estante":
        caixa(x, y, sx, sy, 40, 0, C.madeira);
        for (let i = 0; i < 3; i++) for (let k = 0; k < 4; k++)
          caixa(x + 0.15 + k * 0.42, y + sy - 0.05, 0.25, 0.05, 8, 6 + i * 12, ["#C2483B", "#2F7F94", "#E8B23A", "#9BC53D"][(i + k) % 4], { contorno: false });
        break;
      case "planta":
        caixa(x + 0.3, y + 0.3, 0.4, 0.4, 8, 0, C.vaso);
        caixa(x + 0.18, y + 0.18, 0.64, 0.64, 10, 9, C.planta, { topo: C.plantaClara, contorno: false });
        caixa(x + 0.3, y + 0.3, 0.4, 0.4, 7, 19, C.planta, { topo: C.plantaClara, contorno: false });
        break;
      case "poltrona":
        caixa(x + 0.1, y + 0.1, 0.8, 0.8, 7, 0, "#7A4FA3");
        caixa(x + 0.1, y + 0.1, 0.8, 0.2, 14, 7, "#7A4FA3");
        break;
      case "mesaReuniao":
        caixa(x, y, sx, sy, 12, 0, C.madeira, { topo: "#A97A4A" });
        caixa(x + 1.6, y + 0.8, 0.5, 0.4, 3, 12, "#DDDDDD", { contorno: false });       // notebook
        break;
      case "cadeirinha":
        caixa(x, y, sx, sy, 7, 0, C.cadeira, { contorno: false });
        break;
      case "sofa":
        caixa(x, y, sx, sy, 8, 0, C.sofa);
        caixa(x, y, sx, 0.25, 16, 8, C.sofa);
        caixa(x, y, 0.25, sy, 6, 8, C.sofa); caixa(x + sx - 0.25, y, 0.25, sy, 6, 8, C.sofa);
        break;
      case "mesinha":
        caixa(x, y, sx, sy, 7, 0, "#F2F5F4");
        caixa(x + 0.5, y + 0.3, 0.25, 0.25, 4, 7, "#FFFFFF", { contorno: false });        // xícara
        break;
      case "balcaoCafe":
        caixa(x, y, sx, sy, 16, 0, "#F2F5F4", { topo: "#C9D3D2" });
        caixa(x + 0.2, y + 0.5, 0.6, 0.7, 12, 16, "#2B2B2B");                            // máquina de café
        caixa(x + 0.2, y + 1.6, 0.5, 0.5, 4, 16, "#E8B23A", { contorno: false });
        break;
      case "geladeira":
        caixa(x, y, sx, sy, 44, 0, "#E6ECEC");
        break;
      case "balcao":
        caixa(x, y, sx, sy, 18, 0, C.balcao, { topo: C.balcaoTopo });
        caixa(x + 0.3, y + 0.1, 0.7, 0.12, 9, 18, C.monitor, { contorno: false });
        for (let i = 0; i < Math.min(o.fila || 0, 8); i++)                                  // fila: papéis no balcão
          caixa(x + 1.7, y + 0.2, 0.5, 0.4, 1, 18 + i * 2, C.papel, { contorno: false, esq: "#DADADA", dir: "#C8C8C8" });
        break;
      case "sofaEspera":
        caixa(x, y, sx, sy, 8, 0, "#2F7F94");
        caixa(x, y, 0.25, sy, 16, 8, "#2F7F94");
        break;
      case "cofre":
        caixa(x + 0.1, y + 0.15, 0.8, 0.75, 26, 0, "#4A5558", { topo: "#5E6B6E" });
        caixa(x + 0.35, y + 0.88, 0.3, 0.04, 8, 9, "#9BC53D", { contorno: false });          // segredo
        break;
      case "arquivo":
        caixa(x, y, sx, sy, 30, 0, "#8C9A98", { topo: "#A7B3B1" });
        for (let i = 0; i < 3; i++) caixa(x + 0.15, y + sy, 0.7, 0.02, 1, 6 + i * 8, "#3A4446", { contorno: false });
        for (let i = 0; i < 3; i++) caixa(x + 1.15, y + sy, 0.7, 0.02, 1, 6 + i * 8, "#3A4446", { contorno: false });
        caixa(x + 0.3, y + 0.2, 0.5, 0.4, 3, 30, C.pasta, { contorno: false });
        break;
      case "orelhao":
        caixa(x + 0.15, y + 0.15, 0.7, 0.7, 44, 0, "#2F7F94", { topo: "#3FA7C0", esq: "rgba(190,228,236,0.55)" });
        caixa(x + 0.35, y + 0.8, 0.3, 0.06, 10, 20, "#1C1C1C", { contorno: false });         // telefone
        caixa(x + 0.1, y + 0.1, 0.8, 0.8, 3, 44, "#9BC53D", { contorno: false });
        break;
      case "flip":
        caixa(x + 0.25, y + 0.45, 0.06, 0.06, 26, 0, "#5A4630", { contorno: false });
        caixa(x + 0.75, y + 0.45, 0.06, 0.06, 26, 0, "#5A4630", { contorno: false });
        caixa(x + 0.15, y + 0.4, 0.8, 0.06, 22, 14, "#FFFFFF", { contorno: false, esq: "#FFFFFF" });
        { const a = P(x + 0.3, y + 0.46, 32), c = P(x + 0.8, y + 0.46, 32), d = P(x + 0.6, y + 0.46, 22), e = P(x + 0.5, y + 0.46, 22);
          poligono([a, c, d, e], "#C2483B"); poligono([P(x + 0.5, y + 0.46, 22), P(x + 0.6, y + 0.46, 22), P(x + 0.58, y + 0.46, 17), P(x + 0.52, y + 0.46, 17)], "#C2483B"); }
        break;
      case "rack": {
        caixa(x + 0.15, y + 0.15, 0.7, 0.7, 50, 0, "#1E2528", { topo: "#2B3438" });
        for (let i = 0; i < 6; i++) {
          const on = (Math.floor(t / 250) + i * 3) % 5 !== 0;
          const a = P(x + 0.25, y + 0.85, 8 + i * 7);
          px(a[0], a[1], 2, 1, on ? (i % 2 ? "#9BC53D" : "#3FA7C0") : "#25302F");
          px(a[0] + 4, a[1] + 2, 2, 1, (Math.floor(t / 400) + i) % 3 ? "#E8B23A" : "#25302F");
        }
        break;
      }
      case "totem":
        caixa(x + 0.1, y + 0.1, 0.5, 0.5, 34, 0, "#16323B", { topo: "#2A5562" });
        caixa(x + 0.12, y + 0.58, 0.46, 0.03, 14, 14, "#9BC53D", { contorno: false });
        break;
      case "mesaAds":
        caixa(x, y, sx, sy, 13, 0, C.mesa);
        caixa(x + 0.55, y + 0.25, 0.9, 0.14, 13, 13, C.monitor, { esq: "#F2F5F4", contorno: false });
        { const cores = ["#4285F4", "#EA4335", "#FBBC05", "#34A853"];
          for (let i = 0; i < 4; i++) { const h = 3 + ((Math.floor(t / 600) + i) % 4) * 2, a = P(x + 0.7 + i * 0.16, y + 0.39, 15); px(a[0], a[1] - h, 3, h, cores[i]); } }
        caixa(x + 0.62, y + 1.3, 0.5, 0.5, 6, 0, C.cadeira, { contorno: false });
        break;
      case "estudioSocial": {
        // tripé com celular e o anel de luz
        caixa(x + 0.45, y + 0.45, 0.06, 0.06, 30, 0, "#2B2B2B", { contorno: false });
        const c = P(x + 0.48, y + 0.48, 40);
        for (let a = 0; a < 24; a++) { const ang = a / 24 * Math.PI * 2; px(c[0] + Math.cos(ang) * 7, c[1] + Math.sin(ang) * 9, 2, 2, "#FFF6D8"); }
        px(c[0] - 2, c[1] - 3, 4, 7, "#1C1C1C");
        break;
      }
      case "prateleira":
        caixa(x, y, sx, sy, 38, 0, "#C9A26A", { topo: "#D9B47C" });
        for (let i = 0; i < 3; i++) for (let k = 0; k < 5; k++)
          caixa(x + 0.15 + k * 0.64, y + sy - 0.05, 0.4, 0.05, 7, 5 + i * 11, ["#C2483B", "#2F7F94", "#E8B23A", "#9BC53D", "#7A4FA3"][(i * 2 + k) % 5], { contorno: false });
        break;
      case "caixaLoja":
        caixa(x, y, sx, sy, 16, 0, "#16323B", { topo: "#9BC53D" });
        caixa(x + 0.3, y + 0.2, 0.6, 0.5, 8, 16, "#2B3438");
        caixa(x + 1.2, y + 0.25, 0.5, 0.4, 2, 16, "#FFFFFF", { contorno: false });
        break;
      case "encomendas":
        caixa(x, y, 0.6, 0.6, 12, 0, "#B98A52", { topo: "#C99A63" });
        caixa(x + 0.6, y + 0.1, 0.5, 0.5, 10, 0, "#B98A52", { topo: "#C99A63" });
        caixa(x + 0.15, y + 0.1, 0.45, 0.45, 9, 12, "#B98A52", { topo: "#D3A974" });
        break;
      case "bebedouro":
        caixa(x + 0.3, y + 0.3, 0.4, 0.4, 22, 0, "#E6ECEC");
        caixa(x + 0.35, y + 0.35, 0.3, 0.3, 10, 22, "rgba(120,190,230,0.75)");
        break;
    }
  }

  // Objetos presos na parede (plano y = 0 ou x = 0): quadros, TV, calendário, telão.
  function quadNaParede(o, z0, z1, a0 = 0, a1 = 1) {
    if (o.parede === "y") return [P(o.x + o.sx * a0, 0, z1), P(o.x + o.sx * a1, 0, z1), P(o.x + o.sx * a1, 0, z0), P(o.x + o.sx * a0, 0, z0)];
    return [P(0, o.y + o.sy * a0, z1), P(0, o.y + o.sy * a1, z1), P(0, o.y + o.sy * a1, z0), P(0, o.y + o.sy * a0, z0)];
  }
  function desenharNaParede(o, t) {
    const z0 = o.z, z1 = o.z + o.h;
    const moldura = (cor, fundo) => { poligono(quadNaParede(o, z0 - 2, z1 + 2, -0.02, 1.02), cor); poligono(quadNaParede(o, z0, z1), fundo); };
    switch (o.tipo) {
      case "tv": {
        moldura("#111417", "#16323B");
        for (let i = 0; i < 6; i++) {                       // barras do painel, mexendo devagar
          const alt = 4 + ((Math.floor(t / 900) + i * 3) % 5) * 3;
          poligono(quadNaParede(o, z0 + 3, z0 + 3 + alt, 0.1 + i * 0.13, 0.19 + i * 0.13), i % 2 ? "#9BC53D" : "#3FA7C0");
        }
        break;
      }
      case "ticker": {                                      // letreiro de cotações correndo
        moldura("#0E1114", "#05090B");
        const n = 14, passo = (Math.floor(t / 90) % 40) / 40;
        for (let i = 0; i < n; i++) {
          const a = ((i / n + passo) % 1) * 0.94 + 0.03, larg = 0.035;
          poligono(quadNaParede(o, z0 + 3, z1 - 3, a, Math.min(0.97, a + larg)), i % 3 === 1 ? "#F0675B" : i % 4 === 0 ? "#E8B23A" : "#6FD08C");
        }
        break;
      }
      case "calendario":
        moldura("#C9D3D2", "#FFFFFF");
        poligono(quadNaParede(o, z1 - 7, z1), "#C2483B");
        for (let i = 0; i < 3; i++) for (let k = 0; k < 4; k++)
          poligono(quadNaParede(o, z0 + 3 + i * 6, z0 + 6 + i * 6, 0.1 + k * 0.22, 0.24 + k * 0.22), (i * 4 + k) % 5 ? "#DCE3E2" : "#9BC53D");
        break;
      case "quadroProjetos":
        moldura("#8C9A98", C.quadro);
        break;
      case "cortica": {
        moldura("#7A5230", "#C9A06B");
        const cores = ["#FFE27A", "#9BE3F2", "#FFB3C1", "#C9F29B"];
        for (let i = 0; i < 3; i++) for (let k = 0; k < 4; k++)
          poligono(quadNaParede(o, z0 + 4 + i * 9, z0 + 10 + i * 9, 0.06 + k * 0.235, 0.22 + k * 0.235), cores[(i + k * 2) % 4]);
        break;
      }
      case "telao": {
        moldura("#0E1114", "#0B1D23");
        const pts = [];                                      // linha de desempenho, andando
        for (let i = 0; i <= 12; i++) {
          const v = 0.35 + 0.25 * Math.sin(i * 0.9 + t / 1400) + i * 0.025;
          pts.push([i / 12, v]);
        }
        for (let i = 0; i < 12; i++) {
          const [a0, v0] = pts[i], [a1, v1] = pts[i + 1];
          const p0 = P(o.x + o.sx * (0.06 + a0 * 0.88), 0, z0 + 4 + v0 * (o.h - 10));
          const p1 = P(o.x + o.sx * (0.06 + a1 * 0.88), 0, z0 + 4 + v1 * (o.h - 10));
          linha(p0[0], p0[1], p1[0], p1[1], "#9BC53D");
          linha(p0[0], p0[1] + 1, p1[0], p1[1] + 1, "#9BC53D");
        }
        poligono(quadNaParede(o, z1 - 7, z1 - 3, 0.06, 0.3), "#3FA7C0");
        poligono(quadNaParede(o, z1 - 7, z1 - 3, 0.36, 0.5), "#E8B23A");
        break;
      }
    }
  }

  // ── Paredes externas (fundo) e divisórias de vidro ─────────────────────────────────────────
  function desenharParedes() {
    for (let x = 0; x < W; x++) {           // parede do fundo (ao longo de x, em y = 0)
      caixa(x, -0.3, 1, 0.3, ALT_PAREDE, 0, C.parede, { topo: C.paredeTopo, contorno: false, esq: (x % 2 ? "#1F414C" : "#204550") });
      const j = x % 3 === 1 && !((x >= 2 && x <= 4) || (x >= 9 && x <= 15) || (x >= 25 && x <= 28));
      if (j) {
        const a = P(x + 0.15, 0, 26), c = P(x + 0.85, 0, 26), d = P(x + 0.85, 0, 62), e = P(x + 0.15, 0, 62);
        poligono([e, d, c, a], C.janela);
        linha(e[0] + 2, e[1] + 3, e[0] + 6, e[1] + 9, C.janelaBrilho);
      }
      const f1 = P(x, 0, 10), f2 = P(x + 1, 0, 10);
      linha(f1[0], f1[1], f2[0], f2[1], C.faixa);
    }
    for (let y = 0; y < H; y++) {           // parede da esquerda (ao longo de y, em x = 0)
      caixa(-0.3, y, 0.3, 1, ALT_PAREDE, 0, C.parede, { topo: C.paredeTopo, contorno: false, dir: (y % 2 ? "#18353F" : "#1A3843") });
      if (y % 3 === 1 && !(y >= 9 && y <= 12) && !(y >= 2 && y <= 3)) {
        const a = P(0, y + 0.15, 26), c = P(0, y + 0.85, 26), d = P(0, y + 0.85, 62), e = P(0, y + 0.15, 62);
        poligono([e, d, c, a], C.janela);
      }
      const f1 = P(0, y, 10), f2 = P(0, y + 1, 10);
      linha(f1[0], f1[1], f2[0], f2[1], C.faixa);
    }
    // Letreiro ATLAS na parede da recepção
    const a = P(0, 9.3, 30), c = P(0, 12.7, 30), d = P(0, 12.7, 58), e = P(0, 9.3, 58);
    poligono([e, d, c, a], "#0B1D23");
    linha(e[0], e[1], d[0], d[1], C.faixa);
  }

  function pecasDivisoria() {
    const pecas = [];
    for (let x = 0; x < W; x++) for (let y = 0; y < H; y++) {
      if (!parede(x, y)) continue;
      const v = vert(x, y), gx = x + (v ? 0.4 : 0), gy = y + (v ? 0 : 0.4), sx = v ? 0.2 : 1, sy = v ? 1 : 0.2;
      pecas.push({ chave: x + y + 0.5, desenhar() {
        caixa(gx, gy, sx, sy, 4, 0, C.vidroAro, { contorno: false });
        caixa(gx, gy, sx, sy, 26, 4, C.vidro);
        caixa(gx, gy, sx, sy, 2, 30, C.vidroAro, { contorno: false });
      } });
    }
    return pecas;
  }

  function desenharPiso() {
    for (let x = 0; x < W; x++) for (let y = 0; y < H; y++) {
      const tons = pisoDe(x, y);
      poligono([P(x, y), P(x + 1, y), P(x + 1, y + 1), P(x, y + 1)], tons[(x + y) % 2]);
    }
    // borda frontal do piso (espessura do prédio)
    for (let x = 0; x < W; x++) poligono([P(x, H), P(x + 1, H), P(x + 1, H, -6), P(x, H, -6)], "#9AA6A4");
    for (let y = 0; y < H; y++) poligono([P(W, y), P(W, y + 1), P(W, y + 1, -6), P(W, y, -6)], "#7E8B89");
  }

  // ── Hora do dia e temas da época ────────────────────────────────────────────────────────────
  function periodo(agora = new Date()) {
    const h = agora.getHours() + agora.getMinutes() / 60;
    return h >= 19 || h < 5.5 ? "noite" : (h >= 17.5 || h < 7) ? "entardecer" : "dia";
  }
  function pascoa(ano) {                  // algoritmo de Meeus (domingo de Páscoa)
    const a = ano % 19, b = Math.floor(ano / 100), c = ano % 100, d = Math.floor(b / 4), e = b % 4;
    const f = Math.floor((b + 8) / 25), g = Math.floor((b - f + 1) / 3), h = (19 * a + b - d - g + 15) % 30;
    const i = Math.floor(c / 4), k = c % 4, l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451);
    const mes = Math.floor((h + l - 7 * m + 114) / 31), dia = ((h + l - 7 * m + 114) % 31) + 1;
    return new Date(ano, mes - 1, dia);
  }
  function temaDaEpoca(agora = new Date()) {
    const m = agora.getMonth() + 1, d = agora.getDate();
    if (m === 12 || (m === 1 && d <= 6)) return "natal";
    if (m === 6) return "junina";
    const cinzas = pascoa(agora.getFullYear()); cinzas.setDate(cinzas.getDate() - 46);
    const dias = (cinzas - new Date(agora.getFullYear(), agora.getMonth(), agora.getDate())) / 86400000;
    if (dias >= 0 && dias <= 12) return "carnaval";          // nos 12 dias até a Quarta de Cinzas
    return "";
  }
  function seed(n) { let x = Math.sin(n * 99.13) * 10000; return x - Math.floor(x); }

  function desenharTemaFundo(tema) {        // o que é fixo do tema (vai no fundo, desenhado uma vez)
    if (tema === "carnaval") {               // confete no chão
      const cores = ["#C2483B", "#E8B23A", "#2F7F94", "#9BC53D", "#7A4FA3", "#E86FA8"];
      for (let i = 0; i < 520; i++) {
        const [x, y] = P(seed(i) * W, seed(i + 1000) * H);
        px(x, y, 2, 1, cores[i % cores.length]);
      }
    }
    if (tema === "junina") {                 // bandeirinhas cruzando o estúdio e a recepção
      const cores = ["#C2483B", "#E8B23A", "#2F7F94", "#9BC53D", "#7A4FA3"];
      const fios = [[[8, 8], [23.8, 8]], [[8, 12.5], [23.8, 12.5]], [[8, 16.5], [23.8, 16.5]], [[0, 9], [6.8, 16]]];
      for (const [a, c] of fios) {
        const pa = P(a[0], a[1], 60), pc = P(c[0], c[1], 60);
        linha(pa[0], pa[1], pc[0], pc[1], "#5A4630");
        for (let k = 0; k < 18; k++) {
          const t = (k + 0.5) / 18, x = pa[0] + (pc[0] - pa[0]) * t, y = pa[1] + (pc[1] - pa[1]) * t;
          poligono([[x - 3, y], [x + 3, y], [x, y + 6]], cores[k % cores.length]);
        }
      }
    }
  }
  function desenharTemaVivo(tema, t) {       // o que pisca (luzes de Natal)
    if (tema !== "natal") return;
    const cores = ["#FF5A4E", "#FFD24A", "#58C6FF", "#9BE36A"];
    for (let x = 0; x <= W; x += 0.5) {
      const [a, b2] = P(x, -0.3, ALT_PAREDE - 6 + Math.sin(x * 2.2) * 3);
      px(a, b2, 2, 2, (Math.floor(t / 500) + x * 2) % 3 ? cores[(x * 2) % 4] : "#2A3A3E");
    }
    for (let y = 0; y <= H; y += 0.5) {
      const [a, b2] = P(-0.3, y, ALT_PAREDE - 6 + Math.sin(y * 2.2) * 3);
      px(a, b2, 2, 2, (Math.floor(t / 500) + y * 2 + 1) % 3 ? cores[(y * 2 + 1) % 4] : "#2A3A3E");
    }
  }
  function arvoreDeNatal(x, y, t) {
    caixa(x + 0.38, y + 0.38, 0.24, 0.24, 6, 0, "#6B4423", { contorno: false });
    const camadas = [[0.05, 14, 6], [0.15, 12, 18], [0.25, 10, 28], [0.35, 8, 36]];
    for (const [m, h, z] of camadas) caixa(x + m, y + m, 1 - 2 * m, 1 - 2 * m, h, z, "#2F7D3A", { topo: "#3E9A48", contorno: false });
    const [sx, sy] = P(x + 0.5, y + 0.5, 50);
    px(sx - 2, sy - 3, 5, 5, Math.floor(t / 400) % 2 ? "#FFE27A" : "#FFC83D");
    const bolas = ["#FF5A4E", "#58C6FF", "#FFD24A"];
    for (let i = 0; i < 9; i++) {
      const [bx, by] = P(x + 0.2 + seed(i) * 0.6, y + 0.2 + seed(i + 7) * 0.6, 10 + seed(i + 3) * 30);
      px(bx, by, 2, 2, bolas[i % 3]);
    }
  }

  // ── Bonequinhos ─────────────────────────────────────────────────────────────────────────────
  function hash(s) { let h = 7; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h; }
  function aparencia(nome, cor) {
    const h = hash(nome);
    return {
      pele: C.pele[h % C.pele.length], cabelo: C.cabelo[(h >> 3) % C.cabelo.length],
      calca: C.calca[(h >> 6) % C.calca.length], camisa: cor || "#2F7F94",
      estilo: ["curto", "longo", "coque", "curto", "topete"][(h >> 9) % 5],
      acessorio: { video: "fone", revisor: "oculos", dev: "capuz", social: "bone", designer: "boina", gerente: "gravata" }[nome] || "",
    };
  }

  // Desenha com os pés em (fx, fy). dir: "f" frente / "c" costas; esp: espelha; pose: "anda"|"senta"|"digita"|"parado"
  function boneco(fx, fy, ap, dir, esp, pose, t, fase) {
    fx = Math.round(fx); fy = Math.round(fy);
    const s = esp ? -1 : 1;
    const r = (x, y, w, h, cor) => px(esp ? fx - x - w : fx + x, fy + y, w, h, cor);
    // sombra
    b.fillStyle = "rgba(0,0,0,0.18)"; b.fillRect(fx - 6, fy - 1, 12, 3); b.fillRect(fx - 4, fy - 2, 8, 5);
    const senta = pose === "senta" || pose === "digita";
    const passo = pose === "anda" ? (Math.floor((t + fase) / 160) % 2 ? 1 : -1) : 0;
    const bob = pose === "parado" ? (Math.floor((t + fase) / 700) % 2) : 0;
    const dy = senta ? 5 : 0;
    // pernas e sapatos
    if (!senta) {
      r(-4, -8 + (passo > 0 ? -1 : 0), 3, 7, ap.calca); r(1, -8 + (passo < 0 ? -1 : 0), 3, 7, ap.calca);
      r(-4, -2 + (passo > 0 ? -1 : 0), 3, 2, "#1C1C1C"); r(1, -2 + (passo < 0 ? -1 : 0), 3, 2, "#1C1C1C");
    } else {
      r(-4, -8 + dy, 8, 3, ap.calca);
    }
    const y0 = dy - bob;
    // tronco
    r(-5, -17 + y0, 10, 9, ap.camisa);
    r(-5, -17 + y0, 10, 1, escurecer(ap.camisa.startsWith("#") ? ap.camisa : "#2F7F94", 1.15 > 1 ? 1 : 1));
    if (ap.acessorio === "gravata" && dir === "f") { r(-1, -16 + y0, 2, 6, "#C2483B"); }
    if (ap.acessorio === "capuz") r(-5, -17 + y0, 10, 2, escurecer(ap.camisa, 0.7));
    // braços
    const bracoCor = escurecer(ap.camisa, 0.85);
    if (pose === "digita") {
      const k = Math.floor((t + fase) / 120) % 2;
      r(-7, -15 + y0 + k, 2, 6, bracoCor); r(5, -15 + y0 + (1 - k), 2, 6, bracoCor);
      r(-7, -10 + y0 + k, 2, 2, ap.pele); r(5, -10 + y0 + (1 - k), 2, 2, ap.pele);
    } else {
      const bb = pose === "anda" ? passo : 0;
      r(-7, -16 + y0 - bb, 2, 7, bracoCor); r(5, -16 + y0 + bb, 2, 7, bracoCor);
      r(-7, -9 + y0 - bb, 2, 2, ap.pele); r(5, -9 + y0 + bb, 2, 2, ap.pele);
    }
    // cabeça
    r(-4, -26 + y0, 8, 9, ap.pele);
    if (dir === "f") {
      r(1, -22 + y0, 1, 2, "#1A1A1A"); r(-2 + (esp ? 0 : 0), -22 + y0, 1, 2, "#1A1A1A");
      r(-1, -19 + y0, 3, 1, escurecer(ap.pele, 0.7));
      if (ap.acessorio === "oculos") { r(-3, -22 + y0, 3, 2, "rgba(30,30,30,0.85)"); r(1, -22 + y0, 3, 2, "rgba(30,30,30,0.85)"); }
    }
    // cabelo
    const cab = ap.cabelo;
    if (dir === "c") r(-4, -26 + y0, 8, 7, cab); else r(-4, -27 + y0, 8, 3, cab);
    r(-5, -26 + y0, 1, 4, cab); r(4, -26 + y0, 1, 4, cab);
    if (ap.estilo === "longo") { r(-5, -24 + y0, 1, 8, cab); r(4, -24 + y0, 1, 8, cab); if (dir === "c") r(-4, -19 + y0, 8, 3, cab); }
    if (ap.estilo === "coque") r(-2, -30 + y0, 4, 3, cab);
    if (ap.estilo === "topete") r(-3, -29 + y0, 6, 2, cab);
    // acessórios na cabeça
    if (ap.acessorio === "fone") { r(-5, -28 + y0, 10, 1, "#222"); r(-6, -24 + y0, 2, 4, "#222"); r(4, -24 + y0, 2, 4, "#222"); }
    if (ap.acessorio === "bone") { r(-4, -28 + y0, 8, 3, "#C2483B"); if (dir === "f") r(-4 + 2 * s * 0, -26 + y0, 9, 1, "#A33A2F"); }
    if (ap.acessorio === "boina") r(-5, -29 + y0, 9, 3, "#2B2B2B");
  }

  // ── Caminhos (BFS no piso) ─────────────────────────────────────────────────────────────────
  let BLOQ = null;
  function montarBloqueios(moveis) {
    BLOQ = Array.from({ length: W }, () => new Array(H).fill(false));
    for (let x = 0; x < W; x++) for (let y = 0; y < H; y++) if (parede(x, y)) BLOQ[x][y] = true;
    for (const o of moveis) {
      if (o.bloqueia === false || o.parede) continue;
      for (let x = Math.floor(o.x); x < Math.ceil(o.x + o.sx); x++)
        for (let y = Math.floor(o.y); y < Math.ceil(o.y + o.sy); y++) if (x >= 0 && y >= 0 && x < W && y < H) BLOQ[x][y] = true;
    }
  }
  function caminho(de, ate) {
    const ini = [Math.max(0, Math.min(W - 1, Math.round(de[0]))), Math.max(0, Math.min(H - 1, Math.round(de[1])))];
    const fim = [Math.max(0, Math.min(W - 1, Math.round(ate[0]))), Math.max(0, Math.min(H - 1, Math.round(ate[1])))];
    const k = (p) => p[0] * 100 + p[1];
    const veio = new Map([[k(ini), null]]);
    const fila = [ini];
    while (fila.length) {
      const p = fila.shift();
      if (p[0] === fim[0] && p[1] === fim[1]) break;
      for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
        const q = [p[0] + dx, p[1] + dy];
        if (q[0] < 0 || q[1] < 0 || q[0] >= W || q[1] >= H || veio.has(k(q))) continue;
        if (BLOQ[q[0]][q[1]] && !(q[0] === fim[0] && q[1] === fim[1])) continue;
        veio.set(k(q), p); fila.push(q);
      }
    }
    if (!veio.has(k(fim))) return [ate];
    const out = [];
    for (let p = fim; p; p = veio.get(k(p))) out.unshift(p);
    out.shift();
    out.push(ate);                            // termina no ponto exato (pode ser fracionado)
    return out;
  }

  // ── Motor ──────────────────────────────────────────────────────────────────────────────────
  const ROTULO = { trabalhando: "trabalhando", esperando_voce: "aguardando você", erro: "com erro", na_fila: "na fila", livre: "livre" };
  const COR_ESTADO = { trabalhando: "#9BC53D", esperando_voce: "#E8B23A", erro: "#C2483B", na_fila: "#2F7F94", livre: "#9AA6A4" };
  const EXTRA = { video: "claquete", dev: "2tela", designer: "mesa-digital", criativos: "mesa-digital", financeiro: "calculadora", social: "celular" };

  function criar(canvas, cb = {}) {
    const tela = canvas.getContext("2d");
    const FONTE = cb.fonte || "system-ui, sans-serif";
    const buf = document.createElement("canvas");
    buf.width = BW; buf.height = BH;
    b = buf.getContext("2d");
    const fixos = moveisFixos();
    const divisorias = pecasDivisoria();
    const fundo = document.createElement("canvas");          // piso + paredes: desenha uma vez
    fundo.width = BW; fundo.height = BH;
    let dados = null, mesas = new Map(), pessoas = new Map(), hover = null, hoverArea = null, selos = {};
    let reuniao = null, revisando = "";
    let zoom = 0, panX = 0, panY = 0, ajustado = false, rodando = true, ultimo = 0;
    const chefe = fixos.find((o) => o.tipo === "mesaChefe");
    const balcao = fixos.find((o) => o.tipo === "balcao");

    let fundoDe = "";
    function prepararFundo() {               // refeito quando muda a noite ou o tema
      const tema = cb.temas?.() === false ? "" : temaDaEpoca(), noite = periodo() === "noite";
      const chave = `${tema}|${noite}`;
      if (chave === fundoDe) return;
      fundoDe = chave;
      const salvo = b; b = fundo.getContext("2d");
      b.clearRect(0, 0, BW, BH);
      const janela = C.janela, brilho = C.janelaBrilho;
      if (noite) { C.janela = "#F4D98A"; C.janelaBrilho = "#FFF3C4"; }
      desenharPiso(); desenharParedes(); desenharTemaFundo(tema);
      C.janela = janela; C.janelaBrilho = brilho;
      b = salvo;
    }
    prepararFundo();

    function tamanho() {
      const r = canvas.getBoundingClientRect(), dpr = Math.min(2, window.devicePixelRatio || 1);
      canvas.width = Math.max(1, Math.round(r.width * dpr)); canvas.height = Math.max(1, Math.round(r.height * dpr));
      if (!ajustado || !zoom) {
        // o prédio ocupa ~ x 10..890 e y 40..545 do buffer: enquadra isso no espaço livre
        // (descontando painéis e barras que ficam por cima do canvas, se quem chama informar)
        const f = canvas.width / Math.max(1, r.width);
        const m = Object.assign({ esq: 0, dir: 0, topo: 0, baixo: 0 }, cb.margem?.() || {});
        const lw = Math.max(200, canvas.width - (m.esq + m.dir) * f), lh = Math.max(160, canvas.height - (m.topo + m.baixo) * f);
        const caber = Math.min(lw / 880, lh / 505);
        zoom = Math.max(0.5, Math.min(4, Math.floor((caber + 0.02) * 4) / 4));
        panX = Math.round(m.esq * f + lw / 2 - 450 * zoom); panY = Math.round(m.topo * f + lh / 2 - 292 * zoom);
      }
    }

    function pessoa(id, ap, nome, rotulo) {
      if (!pessoas.has(id)) pessoas.set(id, { id, ap, nome, rotulo, x: 3, y: 16.5, rota: [], alvo: null, pose: "parado", dir: "f", esp: false, fase: hash(id) % 1000 });
      const p = pessoas.get(id); p.ap = ap; p.rotulo = rotulo; return p;
    }
    function irPara(p, alvo, poseFinal, dirFinal, espFinal) {
      p.poseFinal = poseFinal; p.dirFinal = dirFinal; p.espFinal = espFinal;
      if (p.alvo && Math.abs(p.alvo[0] - alvo[0]) < 0.01 && Math.abs(p.alvo[1] - alvo[1]) < 0.01) return;
      p.alvo = alvo;
      if (!p.colocado) { p.x = alvo[0]; p.y = alvo[1]; p.rota = []; p.colocado = true; return; }
      p.rota = caminho([p.x, p.y], alvo);
    }

    function atualizar(d) {
      dados = d;
      const ag = (d.agentes || []).filter((a) => a.nome !== "revisor" || true);
      // mesas: uma por agente, na ordem de sempre (gerente perto da reunião)
      const ordem = [...ag].sort((a, c) => (a.nome === "gerente" ? -1 : c.nome === "gerente" ? 1 : a.nome.localeCompare(c.nome)));
      const vistos = new Set();
      ordem.forEach((a, i) => {
        const lugar = MESAS[i % MESAS.length];
        if (!mesas.has(a.nome)) mesas.set(a.nome, { x: lugar.x, y: lugar.y, sx: 2, sy: 1, tipo: "mesa", extra: EXTRA[a.nome] });
        const m = mesas.get(a.nome);
        m.ligado = a.estado === "trabalhando"; m.papeis = a.fila || 0; m.dono = a.nome;
        vistos.add(a.nome);
      });
      // Sala de Trade: equipe própria (não é agente da fila), uma mesa para cada
      const equipeTrade = (d.trade?.equipe || []).slice(0, MESAS_TRADE.length);
      equipeTrade.forEach((a, i) => {
        const id = `trade:${a.nome}`, lugar = MESAS_TRADE[i];
        if (!mesas.has(id)) mesas.set(id, { x: lugar.x, y: lugar.y, sx: 2, sy: 1, tipo: "mesa", extra: "2tela" });
        const m = mesas.get(id);
        m.ligado = a.estado === "trabalhando" || a.estado === "esperando_voce" || (a.estado === "na_fila" && !!a.atividade); m.papeis = 0; m.dono = id;
        vistos.add(id);
      });
      for (const k of [...mesas.keys()]) if (!vistos.has(k)) mesas.delete(k);
      montarBloqueios([...fixos, ...mesas.values()]);
      chefe.pastas = ag.reduce((s, a) => s + (a.aprovar || []).length, 0);
      balcao.fila = ag.reduce((s, a) => s + (a.fila || 0), 0);
      // onde cada um deve estar
      let iVoce = 0, iCopa = 0;
      const projetoAtivo = (d.projetos || []).some((p) => p.status !== "concluido" && p.progresso && p.progresso[0] < p.progresso[1]);
      // Reunião de abertura: projeto criado há menos de 20 min junta a equipe dele na sala de reunião
      const agoraS = Date.now() / 1000;
      const novo = (d.projetos || []).filter((p) => p.criado_em && agoraS - p.criado_em < 1200).sort((a, c) => c.criado_em - a.criado_em)[0];
      reuniao = novo ? { titulo: novo.titulo, quem: new Set([...(novo.etapas || []).map((e) => e.agente), "gerente"]) } : null;
      const CADEIRAS = [[10.5, 1.55, "f"], [11.5, 1.55, "f"], [12.5, 1.55, "f"], [13.5, 1.55, "f"],
                        [10.5, 4.45, "c"], [11.5, 4.45, "c"], [12.5, 4.45, "c"], [13.5, 4.45, "c"]];
      let iCad = 0;
      // Revisão de qualidade: o revisor vai até a mesa de quem está sendo conferido
      const conferido = ag.find((a) => a.estado === "trabalhando" && /revisão de qualidade|conferindo/.test(a.atual?.atividade || ""));
      revisando = conferido ? conferido.titulo || conferido.nome : "";
      for (const a of ordem) {
        const p = pessoa(a.nome, aparencia(a.nome, a.cor), a.nome, a.titulo || a.nome);
        p.dado = a;
        const m = mesas.get(a.nome), cadeira = [m.x + 0.85, m.y + 1.55];
        if (a.nome === "revisor" && conferido && mesas.has(conferido.nome)) {
          const mc = mesas.get(conferido.nome);
          irPara(p, [mc.x + 1.95, mc.y + 1.55], "parado", "c", true); continue;
        }
        if (reuniao && reuniao.quem.has(a.nome) && !["trabalhando", "esperando_voce", "erro"].includes(a.estado)) {
          if (a.nome === "gerente") { irPara(p, [9.45, 3.05], "parado", "f", false); continue; }
          const c = CADEIRAS[iCad++ % CADEIRAS.length];
          irPara(p, [c[0], c[1]], "senta", c[2], c[2] === "c"); continue;
        }
        if (a.estado === "trabalhando") irPara(p, cadeira, "digita", "c", false);
        else if (a.estado === "esperando_voce") { const s = ESPERA_VOCE[iVoce++ % ESPERA_VOCE.length]; irPara(p, [s[0] + 0.5, s[1] + 0.5], "parado", "c", true); }
        else if (a.estado === "erro") irPara(p, [m.x + 0.85, m.y + 1.9], "parado", "f", false);
        else if (a.estado === "na_fila") irPara(p, cadeira, "senta", "c", false);
        else if (a.nome === "gerente" && projetoAtivo) irPara(p, REUNIAO_GERENTE, "parado", "c", true);
        else { const s = COPA[iCopa++ % COPA.length]; irPara(p, [s[0] + 0.5, s[1] + 0.5], "parado", iCopa % 2 ? "f" : "c", iCopa % 3 === 0); }
      }
      let iLivre = 0;
      for (const a of equipeTrade) {
        const id = `trade:${a.nome}`;
        const p = pessoa(id, aparencia(a.nome + "-trade", a.cor), id, a.titulo);
        p.dado = { ...a, nome: id, sala: "trade", atual: a.atividade ? { atividade: a.atividade, titulo: "Sala de Trade" } : null };
        const m = mesas.get(id), cadeira = [m.x + 0.85, m.y + 1.55];
        if (a.estado === "trabalhando") irPara(p, cadeira, "digita", "c", false);
        else if (a.estado === "na_fila" || a.estado === "esperando_voce") irPara(p, cadeira, "senta", "c", false);
        else if (a.estado === "erro") irPara(p, [m.x + 0.85, m.y + 1.9], "parado", "f", false);
        else { const s = TRADE_LIVRE[iLivre++ % TRADE_LIVRE.length]; irPara(p, s, "parado", iLivre % 2 ? "c" : "f", iLivre % 2 === 0); }
      }
      for (const k of [...pessoas.keys()]) if (k !== "_voce" && k !== "_atlas" && !vistos.has(k)) pessoas.delete(k);
      const voce = pessoa("_voce", { pele: C.pele[1], cabelo: C.cabelo[3], calca: C.calca[1], camisa: "#0B1D23", estilo: "curto", acessorio: "" }, "_voce", "Você");
      irPara(voce, [chefe.x + 1, chefe.y - 0.25], "senta", "f", false);
      const atlas = pessoa("_atlas", { pele: "#CFE7EE", cabelo: "#9BC53D", calca: "#16323B", camisa: "#16323B", estilo: "topete", acessorio: "fone" }, "_atlas", "Atlas");
      irPara(atlas, [balcao.x + 1.5, balcao.y - 0.3], "parado", "f", false);
    }

    // ── Laço de animação ──
    function passo(t) {
      if (!rodando) return;
      if (!canvas.isConnected) { destruir(); return; }
      requestAnimationFrame(passo);
      if (t - ultimo < 33) return;                       // ~30 quadros por segundo
      const dt = Math.min(0.1, (t - ultimo) / 1000); ultimo = t;
      for (const p of pessoas.values()) {
        if (p.rota.length) {
          const [tx, ty] = p.rota[0];
          const dx = tx - p.x, dy = ty - p.y, dist = Math.hypot(dx, dy), v = 2.6 * dt;
          if (dist <= v) { p.x = tx; p.y = ty; p.rota.shift(); } else { p.x += dx / dist * v; p.y += dy / dist * v; }
          if (Math.abs(dx) > Math.abs(dy)) { p.dir = dx > 0 ? "f" : "c"; p.esp = dx < 0; }
          else { p.dir = dy > 0 ? "f" : "c"; p.esp = dy > 0; }
          p.pose = "anda";
        } else { p.pose = p.poseFinal || "parado"; p.dir = p.dirFinal || "f"; p.esp = !!p.espFinal; }
      }
      desenhar(t);
    }

    function desenhar(t) {
      prepararFundo();
      b.clearRect(0, 0, BW, BH);
      b.drawImage(fundo, 0, 0);
      const tema = cb.temas?.() === false ? "" : temaDaEpoca();
      desenharTemaVivo(tema, t);
      const itens = [];
      if (tema === "natal") itens.push({ chave: 0.2 + 12.2 + 0.5, desenhar: () => arvoreDeNatal(0.2, 12.2, t) });
      for (const o of fixos) if (o.parede) desenharNaParede(o, t);
      for (const o of fixos) if (!o.parede) itens.push({ chave: o.x + o.sx / 2 + o.y + o.sy / 2, desenhar: () => desenharMovel(o, t) });
      for (const o of mesas.values()) {
        itens.push({ chave: o.x + 1 + o.y + 0.5, desenhar: () => desenharMovel(o, t) });
        itens.push({ chave: o.x + 0.85 + o.y + 1.8, desenhar: () => caixa(o.x + 0.62, o.y + 1.78, 0.5, 0.1, 11, 6, C.cadeira, { contorno: false }) });
      }
      for (const d of divisorias) itens.push(d);
      for (const p of pessoas.values()) itens.push({ chave: p.x + p.y + 0.05, pessoa: p, desenhar() {
        const [sx, sy] = P(p.x, p.y);
        boneco(sx, sy, p.ap, p.dir, p.esp, p.pose, t, p.fase);
      } });
      itens.sort((a, c) => a.chave - c.chave);
      for (const i of itens) i.desenhar();
      // luz: noite e entardecer pelo relógio; fila pausada = luzes apagadas
      const per = periodo(), pausada = !!dados?.fila_pausada;
      const tinta = pausada ? "rgba(6,12,30,0.55)" : per === "noite" ? "rgba(14,24,64,0.38)" : per === "entardecer" ? "rgba(255,140,60,0.12)" : "";
      if (tinta) {
        b.save(); b.globalCompositeOperation = "source-atop"; b.fillStyle = tinta; b.fillRect(0, 0, BW, BH); b.restore();
        if (!pausada) for (const o of mesas.values()) if (o.ligado) {        // telas acesas brilham no escuro
          const [gx, gy] = P(o.x + 1, o.y + 0.4, 20);
          b.fillStyle = "rgba(155,227,242,0.35)"; b.fillRect(Math.round(gx) - 7, Math.round(gy) - 4, 14, 8);
        }
      }

      tela.setTransform(1, 0, 0, 1, 0, 0);
      tela.fillStyle = "#0E2229"; tela.fillRect(0, 0, canvas.width, canvas.height);
      tela.imageSmoothingEnabled = false;
      tela.drawImage(buf, panX, panY, BW * zoom, BH * zoom);
      desenharQuadro();
      desenharLetreiro();
      desenharRotulos(t);
    }

    const naTela = (bx, by) => [panX + bx * zoom, panY + by * zoom];
    const dpr = () => canvas.width / Math.max(1, canvas.getBoundingClientRect().width);
    // tamanho dos rótulos: acompanha o zoom (afastado, letras menores e balão de uma linha)
    const esc = () => dpr() * Math.max(0.86, Math.min(1.05, zoom / dpr() / 1.5));
    const compacto = () => zoom / dpr() < 1.4;

    // Quadro de projetos na parede da reunião (texto inclinado no plano da parede)
    function desenharQuadro() {
      const projs = (dados?.projetos || []).filter((p) => p.progresso).slice(0, 3);
      const [x0, y0] = naTela(...P(9.2, 0, 62));
      const u = 16 * zoom, f = dpr();
      tela.save();
      tela.setTransform(u / 16, u / 32, 0, zoom, x0, y0);
      tela.fillStyle = "#0B1D23"; tela.font = "bold 4.6px sans-serif"; tela.fillText("PROJETOS", 3, 6.5);
      projs.forEach((p, i) => {
        const [feito, total] = p.progresso, y = 12 + i * 8.5;
        tela.fillStyle = "#33464B"; tela.font = "3.2px sans-serif";
        tela.fillText(String(p.titulo || "").slice(0, 24), 3, y);
        tela.fillStyle = "#DCE3E2"; tela.fillRect(3, y + 1.3, 42, 2.4);
        tela.fillStyle = "#9BC53D"; tela.fillRect(3, y + 1.3, total ? 42 * feito / total : 0, 2.4);
        tela.fillStyle = "#33464B"; tela.fillText(`${feito}/${total}`, 47, y + 3.6);
      });
      if (!projs.length) { tela.fillStyle = "#8C9A98"; tela.font = "3.2px sans-serif"; tela.fillText("Nenhum projeto agora", 3, 15); }
      tela.restore();
      void f;
    }

    let ocupados = [];
    function livre(rx, ry, w, h) {             // sobe o retângulo até não cobrir outro rótulo
      for (let n = 0; n < 30; n++) {
        const bate = ocupados.find((o) => rx < o[0] + o[2] + 2 && rx + w + 2 > o[0] && ry < o[1] + o[3] + 2 && ry + h + 2 > o[1]);
        if (!bate) break;
        ry = bate[1] - h - 3;
      }
      ocupados.push([rx, ry, w, h]);
      return ry;
    }
    function desenharLetreiro() {             // "ATLAS" na parede da recepção (plano x = 0)
      const [x0, y0] = naTela(...P(0, 12.5, 37));
      tela.save();
      tela.setTransform(zoom, -zoom / 2, 0, zoom, x0, y0);
      tela.fillStyle = "#F2F5F4"; tela.font = "bold 15px system-ui, sans-serif";
      tela.fillText("ATLAS", 9, 6);
      tela.fillStyle = "#9BC53D"; tela.fillRect(9, 9, 12, 1.5);
      tela.restore();
    }
    function pilula(x, y, texto, cor, forte) {
      const f = esc();
      tela.font = `${forte ? 600 : 500} ${Math.round(11 * f)}px ${FONTE}`;
      const w = tela.measureText(texto).width + 20 * f, h = 18 * f;
      const rx = Math.round(x - w / 2), ry = livre(Math.round(x - w / 2), Math.round(y - h), w, h);
      tela.fillStyle = "rgba(11,29,35,0.86)"; tela.beginPath(); tela.roundRect(rx, ry, w, h, 9 * f); tela.fill();
      tela.fillStyle = cor; tela.beginPath(); tela.arc(rx + 9 * f, ry + h / 2, 3.2 * f, 0, Math.PI * 2); tela.fill();
      tela.fillStyle = "#F2F5F4"; tela.fillText(texto, rx + 15 * f, ry + h - 5.5 * f);
      return [rx, ry, w, h];
    }
    function balao(x, y, linhas, cor) {
      const f = esc();
      tela.font = `${Math.round(11 * f)}px ${FONTE}`;
      const w = Math.min(300 * f, Math.max(...linhas.map((l) => tela.measureText(l).width)) + 16 * f), h = (linhas.length * 14 + 10) * f;
      const rx = Math.round(x - w / 2), y0 = Math.round(y - h - 8 * f), ry = livre(rx, y0, w, h);
      if (ry < y0) { tela.strokeStyle = cor; tela.lineWidth = 1.2 * f; tela.beginPath(); tela.moveTo(x, ry + h); tela.lineTo(x, y); tela.stroke(); }
      tela.fillStyle = "#FFFFFF"; tela.strokeStyle = cor; tela.lineWidth = 1.5 * f;
      tela.beginPath(); tela.roundRect(rx, ry, w, h, 7 * f); tela.fill(); tela.stroke();
      if (ry === y0) { tela.beginPath(); tela.moveTo(x - 5 * f, ry + h); tela.lineTo(x, ry + h + 7 * f); tela.lineTo(x + 5 * f, ry + h); tela.fill(); }
      linhas.forEach((l, i) => {
        tela.fillStyle = i === 0 ? "#0E1A1E" : "#5E6E72";
        tela.font = `${i === 0 ? 600 : 400} ${Math.round(11 * f)}px ${FONTE}`;
        let s = l; while (tela.measureText(s).width > w - 14 * f && s.length > 4) s = s.slice(0, -2);
        tela.fillText(s === l ? s : s + "…", rx + 8 * f, ry + (16 + i * 14) * f);
      });
    }

    function desenharRotulos(t) {
      const f = esc();
      ocupados = [];
      // nomes das salas
      tela.font = `600 ${Math.round(10 * f)}px ${FONTE}`;
      for (const s of SALAS) {
        const [sx, sy] = naTela(...P(s.x0 + 0.3, s.y1 + 0.85));
        tela.fillStyle = "rgba(14,26,30,0.55)"; tela.fillText(s.nome.toUpperCase(), sx, sy + 12 * f);
      }

      // selos (aprovações pendentes) sobre o objeto da área, e o nome de quem está sob o mouse
      const feitos = new Set();
      for (const o of fixos) {
        if (!o.rota || feitos.has(o.rota)) continue;
        const n = selos[o.rota] || 0;
        if (!n) continue;
        feitos.add(o.rota);
        const [x0, y0, x1] = areaDe(o), cx = (x0 + x1) / 2, r = 9 * f;
        tela.fillStyle = "#C2483B"; tela.strokeStyle = "#FFFFFF"; tela.lineWidth = 2 * f;
        tela.beginPath(); tela.arc(cx, y0 - r, r, 0, Math.PI * 2); tela.fill(); tela.stroke();
        tela.fillStyle = "#FFFFFF"; tela.font = `700 ${Math.round(11 * f)}px ${FONTE}`; tela.textAlign = "center";
        tela.fillText(String(n), cx, y0 - r + 4 * f); tela.textAlign = "left";
        ocupados.push([cx - r, y0 - 2 * r, 2 * r, 2 * r]);
      }
      if (hoverArea) {
        const [x0, y0, x1] = areaDe(hoverArea);
        pilula((x0 + x1) / 2, y0 - 6 * f, hoverArea.nome, "#9BC53D", true);
      }
      // de frente para trás: quem está mais perto da câmera fica com o lugar natural do rótulo
      const lista = [...pessoas.values()].sort((a, c) => (c.x + c.y) - (a.x + a.y));
      for (const p of lista) {
        const [sx, sy] = naTela(...P(p.x, p.y));
        const topo = sy - (p.pose === "senta" || p.pose === "digita" ? 23 : 28) * zoom;
        const a = p.dado;
        if (p.id === "_voce") {
          const n = chefe.pastas || 0;
          pilula(sx, topo - 4 * f, n ? `Você · ${n} para aprovar` : "Você", n ? COR_ESTADO.esperando_voce : "#9AA6A4", true);
          continue;
        }
        if (p.id === "_atlas") {
          if (dados?.fila_pausada) balao(sx, topo - 4 * f, ["Atlas · fila pausada", "Retome em Agentes quando quiser"], "#2F7F94");
          else pilula(sx, topo - 4 * f, balcao.fila ? `Atlas · ${balcao.fila} na fila` : "Atlas · recepção", "#9BC53D", true);
          continue;
        }
        if (!a) continue;
        if (!p.rota.length && a.nome === "gerente" && reuniao) {
          balao(sx, topo - 2 * f, [`${p.rotulo} · reunião de abertura`, reuniao.titulo], "#2F7F94"); continue;
        }
        if (!p.rota.length && a.nome === "revisor" && revisando) {
          balao(sx, topo - 2 * f, [`${p.rotulo} · conferindo a peça`, `de ${revisando}`], "#7A4FA3"); continue;
        }
        if (a.sala === "trade") {
          if (a.estado === "esperando_voce" && !p.rota.length) balao(sx, topo - 2 * f, [`${p.rotulo} · ${a.atividade}`], COR_ESTADO.esperando_voce);
          else if (a.estado === "trabalhando" && !p.rota.length) balao(sx, topo - 2 * f, [`${p.rotulo} · ${a.atividade}…`], "#9BC53D");
          else if (a.estado === "erro" && !p.rota.length) balao(sx, topo - 2 * f, [`${p.rotulo} · ${a.atividade}`], COR_ESTADO.erro);
          else if (hover === p.id || zoom >= 2.5 || p.rota.length)
            pilula(sx, topo - 2 * f, `${p.rotulo} · ${a.atividade || "livre"}`, a.estado === "na_fila" ? "#2F7F94" : "#9AA6A4", hover === p.id);
          continue;
        }
        const ativo = a.estado === "trabalhando" || a.estado === "erro" || a.estado === "esperando_voce";
        if (ativo && !p.rota.length) {
          const linhas = a.estado === "trabalhando" ? [`${p.rotulo} · ${a.atual?.atividade || "trabalhando"}…`, a.atual?.titulo || a.atual?.pedido || ""]
            : a.estado === "erro" ? [`${p.rotulo} · deu erro, preciso de ajuda`, a.erro?.titulo || ""]
            : [`${p.rotulo} · entrega pronta para você`, a.aprovar?.[0]?.titulo || ""];
          balao(sx, topo - 2 * f, linhas.filter(Boolean).slice(0, compacto() ? 1 : 2), COR_ESTADO[a.estado]);
        } else if (hover === p.id || zoom >= 2.5 || p.rota.length) {
          pilula(sx, topo - 2 * f, `${p.rotulo} · ${ROTULO[a.estado] || a.estado}`, COR_ESTADO[a.estado] || "#9AA6A4", hover === p.id);
        }
      }
    }
    const cap = (s) => String(s).charAt(0).toUpperCase() + String(s).slice(1);

    // ── Interação: arrastar, zoom, clique ──
    function areaDe(o) {                     // retângulo (na tela) de um objeto com rota
      let pts;
      if (o.parede) pts = quadNaParede(o, o.z, o.z + o.h);
      else {
        const h = { videowall: 50, mesaRisco: 24, cofre: 28, arquivo: 32, orelhao: 46, flip: 38, rack: 52, totem: 36, mesaAds: 30, estudioSocial: 52, prateleira: 40, caixaLoja: 26, encomendas: 22, estante: 42 }[o.tipo] || 24;
        pts = [P(o.x, o.y, 0), P(o.x + o.sx, o.y, 0), P(o.x + o.sx, o.y + o.sy, 0), P(o.x, o.y + o.sy, 0), P(o.x, o.y, h), P(o.x + o.sx, o.y, h)];
      }
      const t = pts.map((q) => naTela(q[0], q[1]));
      const xs = t.map((q) => q[0]), ys = t.map((q) => q[1]);
      return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
    }
    function emQuem(ex, ey) {
      const lista = [...pessoas.values()].sort((a, c) => (c.x + c.y) - (a.x + a.y));
      for (const p of lista) {
        const [sx, sy] = naTela(...P(p.x, p.y));
        if (ex > sx - 8 * zoom && ex < sx + 8 * zoom && ey > sy - 30 * zoom && ey < sy + 2 * zoom) return { tipo: "pessoa", p };
      }
      for (const o of fixos) {                 // objetos que abrem uma área do sistema (os da frente primeiro)
        if (!o.rota) continue;
        const [x0, y0, x1, y1] = areaDe(o);
        if (ex >= x0 && ex <= x1 && ey >= y0 && ey <= y1 && !o.parede) return { tipo: "area", o };
      }
      for (const o of fixos) {
        if (!o.rota || !o.parede) continue;
        const [x0, y0, x1, y1] = areaDe(o);
        if (ex >= x0 && ex <= x1 && ey >= y0 && ey <= y1) return { tipo: "area", o };
      }
      const alvos = [{ tipo: "voce", o: chefe }, { tipo: "atlas", o: balcao }];
      for (const m of mesas.values()) alvos.push({ tipo: "mesa", o: m });
      for (const a of alvos) {
        const o = a.o, hh = o.h || 30;
        const pts = [P(o.x, o.y, 0), P(o.x + o.sx, o.y, 0), P(o.x + o.sx, o.y + o.sy, 0), P(o.x, o.y + o.sy, 0)].map((q) => naTela(q[0], q[1]));
        const xs = pts.map((q) => q[0]), ys = pts.map((q) => q[1]);
        if (ex >= Math.min(...xs) && ex <= Math.max(...xs) && ey >= Math.min(...ys) - hh * zoom && ey <= Math.max(...ys)) return a;
      }
      return null;
    }
    function clique(alvo) {
      if (!alvo) return;
      const dono = alvo.tipo === "pessoa" ? alvo.p.id : alvo.tipo === "mesa" ? alvo.o.dono : "";
      if (String(dono).startsWith("trade:")) { cb.aoArea?.(String(dono).startsWith("trade:dt-") ? "daytrade" : "trade"); return; }
      if (alvo.tipo === "pessoa") {
        if (alvo.p.id === "_voce") cb.aoVoce?.();
        else if (alvo.p.id === "_atlas") cb.aoAtlas?.();
        else cb.aoAgente?.(alvo.p.id);
      } else if (alvo.tipo === "voce") cb.aoVoce?.();
      else if (alvo.tipo === "atlas") cb.aoAtlas?.();
      else if (alvo.tipo === "area") (cb.aoArea ? cb.aoArea(alvo.o.rota) : alvo.o.rota === "escritorio" && cb.aoQuadro?.());
      else if (alvo.tipo === "mesa") cb.aoAgente?.(alvo.o.dono);
    }

    let arrasto = null, pinca = null, ultimoToque = null;
    const dedos = new Map();                       // dedos na tela (pinça com dois)
    const pos = (e) => { const r = canvas.getBoundingClientRect(), f = dpr(); return [(e.clientX - r.left) * f, (e.clientY - r.top) * f]; };
    const meioEDistancia = () => {
      const [a, c] = [...dedos.values()];
      return { x: (a[0] + c[0]) / 2, y: (a[1] + c[1]) / 2, d: Math.max(1, Math.hypot(a[0] - c[0], a[1] - c[1])) };
    };
    const onDown = (e) => {
      canvas.setPointerCapture?.(e.pointerId);
      const [x, y] = pos(e);
      dedos.set(e.pointerId, [x, y]);
      if (dedos.size === 2) {                      // começou a pinça: para de arrastar
        const m = meioEDistancia();
        pinca = { ...m, zoom, px: panX, py: panY };
        arrasto = null;
        return;
      }
      if (dedos.size === 1) arrasto = { x, y, px: panX, py: panY, moveu: false };
    };
    const onMove = (e) => {
      const [x, y] = pos(e);
      if (dedos.has(e.pointerId)) dedos.set(e.pointerId, [x, y]);
      if (pinca && dedos.size >= 2) {
        const m = meioEDistancia();
        const novo = Math.max(0.5, Math.min(5, pinca.zoom * m.d / pinca.d));
        // o ponto do prédio que estava entre os dedos continua entre os dedos (e acompanha se eles andarem)
        panX = Math.round(m.x - (pinca.x - pinca.px) * novo / pinca.zoom);
        panY = Math.round(m.y - (pinca.y - pinca.py) * novo / pinca.zoom);
        zoom = novo; ajustado = true;
        return;
      }
      if (arrasto) {
        if (Math.abs(x - arrasto.x) + Math.abs(y - arrasto.y) > 6) arrasto.moveu = true;
        if (arrasto.moveu) { panX = arrasto.px + x - arrasto.x; panY = arrasto.py + y - arrasto.y; ajustado = true; }
        return;
      }
      if (e.pointerType === "touch") return;
      const a = emQuem(x, y);
      hover = a?.tipo === "pessoa" ? a.p.id : a?.tipo === "mesa" ? a.o.dono : null;
      hoverArea = a?.tipo === "area" ? a.o : null;
      canvas.style.cursor = a ? "pointer" : "grab";
    };
    const onUp = (e) => {
      const tinha = dedos.size;
      dedos.delete(e.pointerId);
      if (pinca) {
        if (dedos.size < 2) pinca = null;
        if (dedos.size === 1) {                    // sobrou um dedo: continua arrastando dali, sem virar clique
          const [x, y] = [...dedos.values()][0];
          arrasto = { x, y, px: panX, py: panY, moveu: true };
        }
        return;
      }
      if (e.type === "pointerup" && tinha === 1 && arrasto && !arrasto.moveu) {
        const [x, y] = pos(e);
        const alvo = emQuem(x, y);
        // toque duplo no chão: aproxima ali
        const agora = performance.now();
        if (!alvo && e.pointerType === "touch" && ultimoToque && agora - ultimoToque.t < 320 &&
            Math.hypot(x - ultimoToque.x, y - ultimoToque.y) < 40 * dpr()) {
          if (zoom >= 3) { ajustado = false; zoom = 0; tamanho(); } else mudarZoom(1, x, y);
          ultimoToque = null;
        } else {
          ultimoToque = { t: agora, x, y };
          clique(alvo);
        }
      }
      arrasto = null;
    };
    const onWheel = (e) => { e.preventDefault(); const [x, y] = pos(e); mudarZoom(e.deltaY < 0 ? 0.5 : -0.5, x, y); };
    function mudarZoom(delta, cx = canvas.width / 2, cy = canvas.height / 2) {
      const novo = Math.max(0.5, Math.min(5, zoom + delta));
      if (novo === zoom) return;
      panX = cx - (cx - panX) * novo / zoom; panY = cy - (cy - panY) * novo / zoom;
      panX = Math.round(panX); panY = Math.round(panY);
      zoom = novo; ajustado = true;
    }
    canvas.addEventListener("pointerdown", onDown);
    canvas.addEventListener("pointermove", onMove);
    canvas.addEventListener("pointerup", onUp);
    canvas.addEventListener("pointercancel", onUp);
    canvas.addEventListener("wheel", onWheel, { passive: false });
    const ro = new ResizeObserver(() => tamanho());
    ro.observe(canvas);
    tamanho();
    requestAnimationFrame(passo);

    function destruir() {
      rodando = false; ro.disconnect();
      canvas.removeEventListener("pointerdown", onDown); canvas.removeEventListener("pointermove", onMove);
      canvas.removeEventListener("pointerup", onUp); canvas.removeEventListener("pointercancel", onUp);
      canvas.removeEventListener("wheel", onWheel);
    }
    return {
      atualizar, destruir,
      selos: (m) => { selos = { ...(m || {}) }; },
      redesenharFundo: () => { fundoDe = ""; },
      areas: () => fixos.filter((o) => o.rota).map((o) => ({ rota: o.rota, nome: o.nome })),
      pontoDaArea: (rota) => {                 // para testes: centro (px de CSS) do objeto de uma área
        const o = fixos.find((x) => x.rota === rota); if (!o) return null;
        const [x0, y0, x1, y1] = areaDe(o), f = dpr();
        return [(x0 + x1) / 2 / f, (y0 * 0.4 + y1 * 0.6) / f];
      },
      zoom: (d) => mudarZoom(d),
      centralizar: () => { ajustado = false; zoom = 0; tamanho(); },
      quadro: (t) => desenhar(t || 0),       // para testes: desenha um quadro já
      pontoDe: (id) => {                      // onde (em px de CSS) está o corpo de alguém na tela
        const p = pessoas.get(id); if (!p) return null;
        const [x, y] = naTela(...P(p.x, p.y)), f = dpr();
        return [x / f, (y - 12 * zoom) / f];
      },
      _pessoas: pessoas,
    };
  }

  window.EscritorioIso = { criar, ROTULO, COR_ESTADO, temaDaEpoca, periodo };
})();
