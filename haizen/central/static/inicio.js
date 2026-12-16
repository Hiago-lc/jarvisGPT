// Roda antes do resto da página: liga o visual novo já no primeiro quadro, para não piscar a tela antiga.
(function () {
  var q = new URLSearchParams(location.search), b = document.body;
  if (q.has("embutido")) b.classList.add("embutido");
  if (q.has("app")) b.classList.add("app");
  if (!q.has("app") && !q.has("exportar")) {
    b.classList.add("tema-pixel");
    if (!q.has("embutido")) b.classList.add("sede", "carregando");
  }
})();
