# Atlas HAIZEN no servidor (Hostinger VPS)

O Atlas roda 24 h num VPS Ubuntu 24.04, abre em `https://seu-dominio` de qualquer lugar (PC,
notebook, celular) e só entra quem fizer login com o e-mail Google autorizado. As pastas dos
clientes continuam no seu Google Drive (o servidor monta o Drive em `/srv/drive`).

## 1. Antes: VPS, domínio e DNS

1. Hostinger → VPS **KVM 2** (mínimo) ou **KVM 4** (recomendado), **Ubuntu 24.04 LTS**, sem painel.
2. No DNS do domínio, crie um registro **A**: nome `jarvis` (ou o subdomínio que escolher) →
   IP do VPS. Espere alguns minutos.

## 2. Login do Google (cliente OAuth "Aplicativo da Web")

1. [console.cloud.google.com](https://console.cloud.google.com) → o mesmo projeto do Google Ads
   (ou um novo) → **APIs e serviços → Credenciais → Criar credenciais → ID do cliente OAuth**.
2. Tipo: **Aplicativo da Web**. Nome: `Atlas servidor`.
3. **URIs de redirecionamento autorizados**, adicione os três:
   - `https://SEU-DOMINIO/auth/google/retorno`  (login no Atlas)
   - `https://SEU-DOMINIO/oauth/google-ads`      (reconectar o Google Ads pelo servidor, se precisar)
   - `https://SEU-DOMINIO/oauth/gmail`           (tela E-mail)
4. Copie o **ID do cliente** e a **Chave secreta**.
5. Se a tela de consentimento estiver em "Teste", adicione o seu e-mail em **Usuários de teste**.

## 2a. Gmail na tela E-mail

No mesmo projeto do login:
1. **APIs e serviços → Biblioteca → Gmail API → Ativar**.
2. No cliente do login, acrescente o retorno `https://SEU-DOMINIO/oauth/gmail`.
3. **Google Auth Platform → Público-alvo**: publique o app (**Em produção**). Em "Teste", o Google derruba a
   autorização a cada 7 dias. Em uso pessoal ele mostra "app não verificado": Avançado → Acessar.
4. No Atlas, tela **E-mail → Conectar Gmail** e marque a permissão do e-mail.

O Atlas lê, organiza, escreve e envia. Não apaga para sempre: excluir vai para a lixeira do Gmail. Nenhum
agente envia sozinho: você toca em Enviar ou confirma na tela.

## 2b. Cliente próprio para o Drive (recomendado)

O cliente compartilhado do rclone está sendo desativado pelo Google. No mesmo projeto:
1. **APIs e serviços → Biblioteca → Google Drive API → Ativar**.
2. **Credenciais → Criar credenciais → ID do cliente OAuth → App para computador**, nome `rclone Drive`.
3. Guarde o ID e a chave; use-os em `rclone authorize "drive" "ID" "CHAVE"` e no `sudo jarvis drive`.

## 3. Instalar (no terminal do VPS: painel da Hostinger → Terminal do navegador)

```bash
curl -fsSL https://raw.githubusercontent.com/Hiago-lc/jarvisGPT/main/servidor/instalar.sh -o instalar.sh
sudo bash instalar.sh
```

Ele pergunta o domínio e o seu e-mail, e instala tudo (Python, ffmpeg, navegador, HTTPS, Claude
Code, serviço que reinicia sozinho). Pode rodar de novo sem problema.

## 4. Os 4 passos de uma vez só

```bash
sudo jarvis drive          # conecta o Google Drive (usa o rclone no seu PC para autorizar)
sudo nano /etc/jarvis/jarvis.env   # cole HAIZEN_GOOGLE_LOGIN_ID e HAIZEN_GOOGLE_LOGIN_SEGREDO; Ctrl+O, Enter, Ctrl+X
sudo jarvis claude         # login do Claude Code com a sua assinatura (/login)
sudo jarvis importar       # traz os dados do PC: usa o .jarvispack mais novo de "Meu Drive/JARVIS - migracao"
sudo jarvis iniciar
```

Abra `https://SEU-DOMINIO` e entre com o Google.

Depois de importar, **desligue o início automático do Atlas no PC** (ou deixe o PC só com a
janela de voz ligada ao servidor): dois Atlas com o mesmo banco rodariam as rotinas em dobro.

## Dia a dia

| Comando | Para quê |
|---|---|
| `sudo jarvis status` | ver se está rodando (Atlas, Drive e HTTPS) |
| `sudo jarvis logs` | últimas linhas do registro |
| `sudo jarvis reiniciar` | reiniciar |
| `sudo jarvis atualizar` | baixar a versão nova do GitHub e reiniciar |

Também dá para atualizar pela própria central: **Sistema → Atualizar Atlas**.

## Onde fica cada coisa

- Código: `/opt/jarvis` · Dados (banco, configurações): `/var/lib/jarvis/dados`
- Configuração e chave dos segredos: `/etc/jarvis` (só o usuário `jarvis` lê)
- Drive: `/srv/drive` (CLIENTES, JARVIS - backups, JARVIS - migracao)
- O backup diário do banco continua indo para `Meu Drive/JARVIS - backups`.

## Fotos e imagens por IA para os criativos (opcional)

Os agentes de criação usam fundos fotográficos de verdade em vez de ilustração desenhada. Configure
quantas fontes quiser: o Atlas usa a que estiver disponível no momento e troca sozinho se uma falhar
(sem crédito, limite, chave recusada). Em `sudo nano /etc/jarvis/jarvis.env`:

```
CLOUDFLARE_ACCOUNT_ID=id       # IA grátis (cota diária): dash.cloudflare.com → Workers AI
CLOUDFLARE_API_TOKEN=token     # token com permissão "Workers AI: Read"
PIXABAY_API_KEY=chave          # grátis: https://pixabay.com/api/docs/ (a chave aparece logado)
PEXELS_API_KEY=chave           # grátis: https://www.pexels.com/api/
UNSPLASH_ACCESS_KEY=chave      # grátis: https://unsplash.com/developers (Access Key)
GEMINI_API_KEY=chave           # pago por imagem: https://aistudio.google.com/apikey
OPENAI_API_KEY=chave           # pago por imagem: https://platform.openai.com/api-keys
HAIZEN_QA_RODADAS=2           # quantas vezes a peça reprovada volta para correção (0 a 4)
HAIZEN_IMAGENS_IA_MES=150      # teto de imagens geradas por IA por mês
HAIZEN_IMAGENS_ORDEM=cloudflare,gemini,openai
```

Depois `sudo jarvis reiniciar` e confira com `sudo jarvis diagnostico imagens` (não gasta crédito).
As chaves só vão para as ferramentas de produção: nunca para o agente nem para a pasta do cliente.
Fotos de banco e imagens geradas nunca substituem produto, prato, loja ou equipe do cliente.

## Nero: chamada de voz e chat rápido

O Nero aparece em todas as telas. O chat e a chamada ao vivo usam a API do Gemini (voz com voz). Em
`sudo nano /etc/jarvis/jarvis.env`:

```
NERO_GEMINI_API_KEY=chave      # https://aistudio.google.com/apikey (sem ela, usa GEMINI_API_KEY se houver)
NERO_VOZ=Charon                # opcional: outra voz pronta do Gemini
NERO_MODELO_VOZ=gemini-live-1  # opcional
```

Depois `sudo jarvis reiniciar`. Use uma chave de projeto com cobrança ativa: no plano gratuito o Google
pode usar o que é dito e lido para melhorar os produtos dele. A chave nunca vai para o navegador, que
recebe só um token de poucos minutos. Sem chave nenhuma, o chat vai direto para o Claude e a chamada usa
a voz simples (mais lenta).

## Narração com ElevenLabs (opcional)

Os vídeos com narração usam as vozes da sua conta ElevenLabs quando a chave está configurada
(sem ela, uma voz simples). Em `sudo nano /etc/jarvis/jarvis.env`, acrescente:

```
ELEVENLABS_API_KEY=sua-chave
ELEVENLABS_VOZ_MASCULINA=nome ou id da voz masculina preferida
ELEVENLABS_VOZ_FEMININA=nome ou id da voz feminina preferida
```

Depois `sudo jarvis reiniciar`. A chave só vai para a ferramenta de narração: nunca para a pasta do
cliente nem para o agente. Cada narração gasta créditos da conta (~1 crédito por caractere).
