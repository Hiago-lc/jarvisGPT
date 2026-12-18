#!/usr/bin/env bash
# Atalhos para cuidar do Atlas no servidor:  sudo jarvis <comando>
set -euo pipefail
APP=/opt/jarvis
ENVF=/etc/jarvis/jarvis.env
comando="${1:-ajuda}"
comoJarvis() { sudo -u jarvis -H bash -c 'cd /var/lib/jarvis; set -a; . /etc/jarvis/jarvis.env; set +a; exec "$@"' _ "$@"; }

# Fontes que os vídeos e artes usam e que o Ubuntu não traz (no Windows elas já existiam).
# Sem elas o navegador troca a letra, o texto muda de tamanho e quebra o layout.
VERSAO_FONTES=2
VERSAO_HYPERFRAMES=0.10.29
instalarFontes() {
  [ "$(cat /usr/local/share/fonts/haizen/.versao 2>/dev/null)" = "$VERSAO_FONTES" ] && return 0
  echo "Instalando fontes (1 a 3 minutos)..."
  echo "ttf-mscorefonts-installer msttcorefonts/accept-mscorefonts-eula select true" | debconf-set-selections
  for pacote in fonts-montserrat fonts-roboto fonts-open-sans fonts-lato fonts-inter fonts-dejavu \
                fonts-firacode fonts-noto-core ttf-mscorefonts-installer; do
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "$pacote" >/dev/null 2>&1 || echo "  (sem $pacote)"
  done
  local dir=/usr/local/share/fonts/haizen base=https://github.com/google/fonts/raw/main/ofl
  mkdir -p "$dir"
  for f in poppins/Poppins-{Thin,Light,Regular,Medium,SemiBold,Bold,ExtraBold,Black}.ttf \
           poppins/Poppins-{Italic,BoldItalic}.ttf \
           bebasneue/BebasNeue-Regular.ttf anton/Anton-Regular.ttf \
           'oswald/Oswald[wght].ttf' 'raleway/Raleway[wght].ttf' 'nunito/Nunito[wght].ttf' \
           'playfairdisplay/PlayfairDisplay[wght].ttf' 'dmsans/DMSans[opsz,wght].ttf' \
           'worksans/WorkSans[wght].ttf' 'manrope/Manrope[wght].ttf' 'outfit/Outfit[wght].ttf' \
           'sora/Sora[wght].ttf' 'urbanist/Urbanist[wght].ttf' 'kanit/Kanit-Bold.ttf' \
           'kanit/Kanit-Regular.ttf' 'archivo/Archivo[wdth,wght].ttf' 'barlow/Barlow-Regular.ttf' \
           'barlow/Barlow-Bold.ttf' 'barlow/Barlow-ExtraBold.ttf' 'rubik/Rubik[wght].ttf' \
           'plusjakartasans/PlusJakartaSans[wght].ttf' 'lexend/Lexend[wght].ttf' \
           'spacegrotesk/SpaceGrotesk[wght].ttf' 'dancingscript/DancingScript[wght].ttf' \
           'greatvibes/GreatVibes-Regular.ttf' 'lora/Lora[wght].ttf' 'merriweather/Merriweather[opsz,wdth,wght].ttf'; do
    nome=$(basename "$f")
    [ -s "$dir/$nome" ] || curl -fsSL "$base/$(printf '%s' "$f" | sed 's/\[/%5B/g; s/\]/%5D/g; s/,/%2C/g')" -o "$dir/$nome" \
      || { rm -f "$dir/$nome"; echo "  (sem $nome)"; }
  done
  fc-cache -f >/dev/null 2>&1 || true
  echo "$VERSAO_FONTES" > "$dir/.versao"
  echo "Fontes prontas."
}

case "$comando" in
  fontes) instalarFontes ;;
  skills)
    echo "Instalando o que as skills precisam (Node, Pandoc, LibreOffice, Poppler). Leva alguns minutos..."
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq pandoc poppler-utils curl ca-certificates \
      libreoffice-writer libreoffice-calc libreoffice-impress >/dev/null
    # Node 22+ (o HyperFrames exige; o do Ubuntu 24.04 é o 18). O nodejs do NodeSource já traz o npm.
    if [ "$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)" -lt 22 ]; then
      echo "Atualizando o Node para a versão 22..."
      DEBIAN_FRONTEND=noninteractive apt-get remove -y -qq npm >/dev/null 2>&1 || true
      curl -fsSL https://deb.nodesource.com/setup_22.x | bash - >/dev/null
      DEBIAN_FRONTEND=noninteractive apt-get install -y -qq nodejs >/dev/null
    fi
    echo "Node $(node --version)"
    sudo -u jarvis "$APP/.venv/bin/pip" install -q python-docx python-pptx openpyxl pypdf pdfplumber "reportlab>=4,<5" markitdown
    sudo -u jarvis -H bash -c 'mkdir -p ~/.npm-global && npm config set prefix ~/.npm-global >/dev/null && npm install -g -s docx pptxgenjs >/dev/null 2>&1' || true
    # os pacotes do Node instalados acima ficam visíveis para os scripts das skills
    grep -q '^NODE_PATH=' "$ENVF" || echo "NODE_PATH=/var/lib/jarvis/.npm-global/lib/node_modules" >> "$ENVF"
    grep -q 'npm-global/bin' "$ENVF" || sed -i 's#^PATH=#PATH=/var/lib/jarvis/.npm-global/bin:#' "$ENVF"
    comoJarvis env PYTHONPATH="$APP" "$APP/.venv/bin/python" -c "from haizen import skills; print(skills.instalar()['mensagem'])"
    echo "Preparando o Remotion (motion graphics), uma vez só..."
    sudo -u jarvis -H bash -c 'set -e; mkdir -p ~/remotion; cd ~/remotion
      [ -f base/package.json ] || npx --yes create-video@latest --yes --blank --no-tailwind base >/dev/null
      cd base && npm install --silent >/dev/null && npx remotion browser ensure >/dev/null 2>&1 || true' \
      && echo "Remotion pronto." || echo "AVISO: o Remotion não instalou; os vídeos seguem pelo animar."
    echo "Preparando o HyperFrames (motion de marca em HTML + GSAP)..."
    sudo -u jarvis -H bash -c 'set -e; mkdir -p ~/hyperframes/trabalhos; cd ~/hyperframes
      [ -f package.json ] || echo "{\"private\": true}" > package.json
      npm install --silent hyperframes@'"$VERSAO_HYPERFRAMES"' >/dev/null
      HYPERFRAMES_NO_TELEMETRY=1 DO_NOT_TRACK=1 ./node_modules/.bin/hyperframes browser ensure >/dev/null 2>&1 || true
      HYPERFRAMES_NO_TELEMETRY=1 DO_NOT_TRACK=1 ./node_modules/.bin/hyperframes doctor >/dev/null 2>&1 || true' \
      && echo "HyperFrames pronto." || echo "AVISO: o HyperFrames não instalou; os vídeos seguem pelo Remotion/animar."
    systemctl restart jarvis.service; echo "Skills prontas. Veja na central: Skills."
    ;;
  drive)
    cat <<'EOF'
Conectar o Google Drive (uma vez):
  1. No seu PC (Windows), abra o PowerShell e rode:   winget install Rclone.Rclone
  2. Feche e abra o PowerShell de novo e rode:
       rclone authorize "drive" "SEU_ID_DO_CLIENTE" "SUA_CHAVE_SECRETA"
     (o cliente OAuth "App para computador" do seu Google Cloud; veja servidor/LEIA-ME.md.
      Sem cliente próprio: rclone authorize "drive"  — funciona, mas o Google vai desativar.)
     O navegador abre: entre com a conta Google do Drive da HAIZEN e autorize.
  3. O PowerShell mostra um texto entre ---> e <---End paste. Copie esse texto (começa com {).
  4. Responda as perguntas abaixo.
EOF
    read -r -p "ID do cliente do Drive (Enter se não usou): " cid </dev/tty
    cseg=""
    [ -n "$cid" ] && read -r -p "Chave secreta do cliente do Drive: " cseg </dev/tty
    read -r -p "Cole o texto do rclone: " token </dev/tty
    case "$token" in \{*\}) ;; *) echo "Isso não parece o texto completo do rclone (começa com { e termina com })."; exit 1;; esac
    umask 077
    {
      printf '[drive]\ntype = drive\nscope = drive\n'
      [ -n "$cid" ] && printf 'client_id = %s\nclient_secret = %s\n' "$cid" "$cseg"
      printf 'token = %s\n' "$token"
    } > /etc/jarvis/rclone.conf
    chown jarvis:jarvis /etc/jarvis/rclone.conf
    systemctl restart rclone-drive.service
    # O Drive é montado pelo usuário jarvis: só ele enxerga a pasta.
    for _ in $(seq 1 15); do
      [ -n "$(sudo -u jarvis ls -A /srv/drive 2>/dev/null)" ] && break
      sleep 2
    done
    if [ -n "$(sudo -u jarvis ls -A /srv/drive 2>/dev/null)" ]; then
      echo "Drive conectado. Pastas:"; sudo -u jarvis ls /srv/drive | head -20
    else
      echo "O Drive não montou. Veja: sudo journalctl -u rclone-drive -n 30"
    fi
    ;;
  pastas)
    sudo -u jarvis ls /srv/drive | head -40
    ;;
  claude)
    echo "O Claude Code vai abrir. Digite /login, escolha a conta Claude com assinatura,"
    echo "abra o link no navegador do seu PC, autorize e cole o código aqui. Depois digite /exit."
    comoJarvis /var/lib/jarvis/.local/bin/claude
    ;;
  importar)
    systemctl stop jarvis.service || true
    comoJarvis "$APP/.venv/bin/python" "$APP/migrar.py" importar ${2:+"$2"}
    echo "Agora: sudo jarvis iniciar"
    ;;
  iniciar)   systemctl start rclone-drive.service jarvis.service; systemctl --no-pager status jarvis.service | head -5 ;;
  reiniciar) systemctl restart jarvis.service; echo "Reiniciado." ;;
  parar)     systemctl stop jarvis.service; echo "Parado." ;;
  status)    systemctl --no-pager status jarvis.service rclone-drive.service caddy | grep -E "●|Active:" ;;
  logs)      journalctl -u jarvis.service -n "${2:-80}" --no-pager ;;
  atualizar)
    sudo -u jarvis git -C "$APP" pull --ff-only
    sudo -u jarvis "$APP/.venv/bin/pip" install -q -r "$APP/servidor/requirements-servidor.txt"
    install -m 755 "$APP/servidor/jarvis-admin.sh" /usr/local/bin/jarvis
    instalarFontes
    mudou=""
    for u in jarvis.service rclone-drive.service; do
      if ! cmp -s "$APP/servidor/$u" "/etc/systemd/system/$u"; then
        install -m 644 "$APP/servidor/$u" "/etc/systemd/system/$u"; mudou="$mudou $u"
      fi
    done
    if [ -n "$mudou" ]; then
      systemctl daemon-reload
      case "$mudou" in *rclone-drive*) systemctl stop jarvis.service; systemctl restart rclone-drive.service; sleep 3;; esac
    fi
    systemctl restart jarvis.service; echo "Atualizado e reiniciado."
    ;;
  diagnostico)
    # Confere Drive (e o link "Abrir pasta"), motion (render de teste de 2 s), Claude e saúde.
    # Partes: sudo jarvis diagnostico drive | motion | claude | imagens | saude   (motion --rapido pula o render)
    shift || true
    comoJarvis env PYTHONPATH="$APP" "$APP/.venv/bin/python" -c "import sys; from haizen import diagnostico; sys.exit(diagnostico.main(sys.argv[1:]))" "$@"
    ;;
  *)
    echo "Uso: sudo jarvis drive | pastas | fontes | skills | claude | importar [arquivo] | diagnostico [drive|motion|claude|imagens|saude] | iniciar | reiniciar | parar | status | logs | atualizar"
    ;;
esac
