"""Termos de uso e política de privacidade do Atlas (públicas): o TikTok exige as duas para aprovar o app.

O texto descreve só o que o Atlas faz de verdade com as contas da HAIZEN. O contato vem da configuração
do TikTok (e-mail ou WhatsApp da HAIZEN)."""
from __future__ import annotations



def _contato() -> str:
    try:
        from haizen.social import tiktok
        return tiktok.situacao().get("contato") or ""
    except Exception:  # noqa: BLE001
        return ""


def html(qual: str) -> str:  # noqa: F811 - nome curto de propósito
    import html as h
    contato = _contato()
    fale = f"pelo contato {h.escape(contato)}" if contato else "pelos canais oficiais da HAIZEN"
    if qual == "termos":
        titulo = "Termos de uso — Atlas (HAIZEN)"
        corpo = f"""
<p>O Atlas é o sistema interno da agência HAIZEN para planejar, produzir e publicar o conteúdo das contas da própria
HAIZEN nas redes sociais. Ele não é vendido nem oferecido ao público.</p>
<h2>Uso</h2>
<ul><li>Só pessoas da HAIZEN acessam o Atlas, com login.</li>
<li>As contas conectadas (Instagram e TikTok) são da HAIZEN e foram autorizadas por quem as administra.</li>
<li>Nada é publicado sem a aprovação de uma pessoa da HAIZEN. No TikTok, os vídeos vão como rascunho para a
caixa de entrada da conta e são publicados no próprio aplicativo.</li>
<li>O Atlas não curte, não comenta e não segue automaticamente perfis de terceiros no TikTok.</li></ul>
<h2>Responsabilidade</h2>
<p>O conteúdo publicado é de responsabilidade da HAIZEN, que segue as Diretrizes da Comunidade e os Termos de
Serviço de cada rede.</p>
<h2>Contato</h2><p>Dúvidas sobre estes termos: {fale}.</p>"""
    else:
        titulo = "Política de privacidade — Atlas (HAIZEN)"
        corpo = f"""
<p>Esta política explica quais dados o Atlas, sistema interno da agência HAIZEN, acessa das redes sociais e o que faz
com eles.</p>
<h2>Dados acessados</h2>
<ul><li><b>TikTok</b>: informações básicas do perfil da HAIZEN (identificador, nome e foto) e a permissão de enviar
vídeos como rascunho para a própria conta.</li>
<li><b>Instagram</b>: perfil, publicações, métricas e comentários das publicações da HAIZEN, e dados públicos de contas
profissionais usadas como referência.</li></ul>
<h2>Uso dos dados</h2>
<ul><li>Planejar e publicar o conteúdo da HAIZEN, responder comentários nas publicações da HAIZEN e acompanhar resultados.</li>
<li>Os dados não são vendidos, não são compartilhados com terceiros e não são usados para publicidade.</li></ul>
<h2>Armazenamento e segurança</h2>
<ul><li>Os dados ficam no servidor da HAIZEN. As chaves de acesso são guardadas criptografadas.</li>
<li>O acesso ao sistema exige login.</li></ul>
<h2>Exclusão</h2>
<p>A HAIZEN pode desconectar a conta a qualquer momento no Atlas, o que apaga as chaves de acesso guardadas. Também é
possível remover o acesso nas configurações de cada rede social. Para pedir a exclusão de qualquer dado, fale conosco
{fale}.</p>"""
    return (f"<!doctype html><html lang=pt-BR><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{h.escape(titulo)}</title><body style='font:17px/1.6 system-ui,sans-serif;max-width:760px;margin:48px auto;"
            f"padding:0 20px;color:#16323B'><h1>{h.escape(titulo)}</h1>{corpo}"
            f"<p style='color:#667'>Última atualização: dezembro de 2026.</p></body></html>")
