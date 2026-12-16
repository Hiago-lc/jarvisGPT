# "Hey Atlas" — palavra de ativação

O detector de voz roda no seu computador (openWakeWord, sem internet). Ele já vem
com o modelo pronto **"Hey Jarvis"**. Não existe modelo pronto de "Hey Atlas", então
ele é treinado uma vez, de graça, e o Atlas passa a usar sozinho.

Enquanto o modelo não existir, diga **"Hey Jarvis"** — continua funcionando.

## Treinar o modelo (uma vez, ~1 hora, sem gravar sua voz)

1. Abra o README do openWakeWord (github.com/dscripka/openWakeWord) e, na seção
   **Training New Models**, abra o notebook do Google Colab.
2. Em *target word*, escreva `hey atlas` (pode testar a pronúncia no próprio
   notebook; se soar estranho, tente `hey átlas`).
3. Rode o notebook até o fim (Runtime → Run all). Ele gera vozes sintéticas,
   treina e baixa um arquivo `hey_atlas.onnx` (ou `.tflite`).
4. Copie o arquivo para a pasta do Atlas no seu PC: `config/wake/hey_atlas.onnx`
   (crie a pasta `wake` se não existir).
5. Feche e abra o Atlas. No log aparece `Wake word: listening for 'Hey Atlas'.`

Se quiser apontar outro caminho, defina a variável `ATLAS_WAKE_MODEL` com o
caminho completo do arquivo.

Se o modelo disparar sem você chamar, ou não ouvir, ajuste a sensibilidade
(threshold, padrão 0.5) ou rode o notebook de novo com mais passos de treino.
