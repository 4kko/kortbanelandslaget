#!/bin/bash
# Installation UNE FOIS sur le Mac (par toi, pas par l'utilisateur final), dans le Terminal :
#
#   Dépôt public :
#     curl -fsSL https://raw.githubusercontent.com/PROPRIO/DEPOT/main/lanceur/installer_mac.sh | bash -s -- PROPRIO/DEPOT
#   Dépôt privé (jeton GitHub « fine-grained », lecture seule du contenu de ce seul dépôt) :
#     curl -fsSL -H "Authorization: Bearer JETON" https://raw.githubusercontent.com/PROPRIO/DEPOT/main/lanceur/installer_mac.sh | bash -s -- PROPRIO/DEPOT JETON
#
# Crée ~/Short track (Python, paquets, Chromium, code) et l'app « Short track » sur le Bureau.
# Relancer la commande répare une installation (les données de data/ ne sont jamais touchées).
set -euo pipefail

# Tout est dans main() : bash lit le script en entier avant de l'exécuter
# (sinon, avec « curl | bash », une commande pourrait avaler la suite du script).
main() {
DEPOT="${1:?Usage : installer_mac.sh proprietaire/depot [jeton]}"
JETON="${2:-}"
BRANCHE="${3:-main}"
RACINE="$HOME/Short track"
AUTH=()
[ -n "$JETON" ] && AUTH=(-H "Authorization: Bearer $JETON")

etape() { printf '\n\033[1m==> %s\033[0m\n' "$1"; }

mkdir -p "$RACINE/data"
cd "$RACINE"

etape "uv (installe Python)"
if [ ! -x "$RACINE/uv/uv" ]; then
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$RACINE/uv" UV_NO_MODIFY_PATH=1 sh
fi
export UV_PYTHON_INSTALL_DIR="$RACINE/uv/pythons"
if [ ! -x "$RACINE/python/bin/python3" ]; then
  "$RACINE/uv/uv" venv --seed --python 3.14 "$RACINE/python"
fi
PY="$RACINE/python/bin/python3"

etape "Code depuis GitHub ($DEPOT)"
SHA=$(curl -fsSL ${AUTH[@]+"${AUTH[@]}"} "https://api.github.com/repos/$DEPOT/commits/$BRANCHE" \
      | "$PY" -c 'import json,sys; print(json.load(sys.stdin)["sha"])')
TMP=$(mktemp -d)
curl -fsSL ${AUTH[@]+"${AUTH[@]}"} -o "$TMP/code.zip" "https://api.github.com/repos/$DEPOT/zipball/$SHA"
unzip -q "$TMP/code.zip" -d "$TMP/code"
rm -rf "$RACINE/app"
mv "$TMP/code/"*/ "$RACINE/app"
rm -rf "$TMP"
echo "$SHA" > "$RACINE/app/.version"
cp "$RACINE/app/lanceur/demarrer.py" "$RACINE/demarrer.py"
cp "$RACINE/app/lanceur/LISEZ-MOI.txt" "$RACINE/READ ME.txt"
DEPOT="$DEPOT" BRANCHE="$BRANCHE" JETON="$JETON" "$PY" -c '
import json, os
json.dump({"depot": os.environ["DEPOT"], "branche": os.environ["BRANCHE"],
           "jeton": os.environ["JETON"]}, open("mise_a_jour.json", "w"), indent=2)'

etape "Paquets Python et Chromium (quelques minutes)"
export PLAYWRIGHT_BROWSERS_PATH=0
"$PY" -m pip install --disable-pip-version-check -q -r "$RACINE/app/requirements.txt"
"$PY" -m playwright install chromium
shasum -a 256 "$RACINE/app/requirements.txt" | cut -d' ' -f1 > "$RACINE/python/.requirements_installes"

etape "Vérification de Tkinter (petite fenêtre du lanceur)"
"$PY" -c "import tkinter; print('Tk', tkinter.TkVersion)"

etape "App « Short track » sur le Bureau"
APPLI="$HOME/Desktop/Short track.app"
rm -rf "$APPLI"
CHEMIN_AS=${RACINE//\"/\\\"}
osacompile -o "$APPLI" -e "do shell script \"cd \" & quoted form of \"$CHEMIN_AS\" & \" && ./python/bin/python3 demarrer.py > /dev/null 2>&1 &\""
mkdir -p "$HOME/Applications"
rm -rf "$HOME/Applications/Short track.app"
cp -R "$APPLI" "$HOME/Applications/"

etape "Terminé"
echo "Copie maintenant tes données dans : $RACINE/data"
echo "(SAUF olympiatoppen_session.json : la personne se connecte avec son propre compte)."
echo "Puis double-clique sur « Short track » sur le Bureau pour tester."
}

main "$@"
