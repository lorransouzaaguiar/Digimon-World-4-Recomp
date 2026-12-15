#!/usr/bin/env bash
# Grava um roteiro jogando: ABRE A JANELA DO JOGO. Tudo o que voce fizer no
# controle (ou no teclado) vai para tests/local/<nome>/input.rec, preso ao
# numero do quadro, e pode ser reproduzido sem janela:
#
#   scripts/record_scenario.sh central_area          # jogue ate o lugar, fique parado ~30 s, feche
#   scripts/soak.py --replay tests/local/central_area
#
# O save usado e uma COPIA do seu (o do launcher, ~/.local/share/dw4-recomp/save_data,
# ou o diretorio dado como segundo argumento): o original nao e tocado, e a copia de
# partida fica em tests/local/<nome>/save0 para a reproducao comecar igual.
# tests/local/ fica fora do git (tem o seu save).
#
# Feche com o atalho de sempre (Ctrl+Q, ou Back+Start segurados 1 s).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NAME="${1:?uso: scripts/record_scenario.sh <nome> [diretorio do save]}"
SRC="${2:-$HOME/.local/share/dw4-recomp/save_data}"
[ -d "$SRC" ] || SRC="$ROOT/save_data"
[ -d "$SRC" ] || { echo "save nao encontrado: $SRC" >&2; exit 1; }
OUT="$ROOT/tests/local/$NAME"

if [ -e "$OUT/input.rec" ]; then
    echo "ja existe $OUT/input.rec; apague a pasta $OUT ou use outro nome" >&2
    exit 1
fi
mkdir -p "$OUT"
rm -rf "$OUT/save0" "$OUT/save_work"
# As imagens de particao sao esparsas (GB de tamanho aparente, KB em disco).
cp -a --sparse=always "$SRC" "$OUT/save0"
cp -a --sparse=always "$OUT/save0" "$OUT/save_work"
echo "save de partida: copia de $SRC"
echo "gravando em $OUT/input.rec"

cd "$ROOT"
export RECOMP_SAVE_DIR="$OUT/save_work"
export DW4_INPUT_RECORD="$OUT/input.rec"
export RECOMP_KEYBOARD="${RECOMP_KEYBOARD:-1}"
export DW4_FPS_LIMIT="${DW4_FPS_LIMIT:-60}"
export DW4_QUIT_PAD="${DW4_QUIT_PAD:-back+start}"
export DW4_GL_STATS=1
"$ROOT/build/dw4_recomp" "$ROOT/game_data" 2> >(tee "$OUT/record.log" >&2) || true
rm -rf "$OUT/save_work"
echo
echo "gravado: $(grep -vc '^#' "$OUT/input.rec") mudancas de entrada, ultimo flip $(tail -n 1 "$OUT/input.rec" | cut -d' ' -f1)"
echo "reproduzir sem janela: scripts/soak.py --replay tests/local/$NAME"
