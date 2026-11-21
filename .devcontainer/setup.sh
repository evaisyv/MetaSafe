#!/usr/bin/env bash
set -uo pipefail

cd "$(dirname "$0")/.."

echo "=== Installation scientifique de MetaSafe pour Codespaces ==="
echo "Ceci peut durer plusieurs minutes selon les modèles et le réseau."

if ! python3 -m pip install --no-cache-dir -r requirements.txt; then
  echo "ECHEC : dépendances principales non installées."
  exit 1
fi

# SyGMa 1.1.0 utilise pkg_resources et vérifie le support InChI de RDKit.
if ! python3 -m pip install --no-cache-dir 'setuptools<81' wheel; then
  echo "ECHEC : outils de construction Python."
  exit 1
fi

# Version CPU pour limiter l'espace disque de la machine de démonstration.
if ! python3 -m pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu; then
  echo "AVERTISSEMENT : installation PyTorch CPU incomplète."
fi

failed=0

echo "=== ADMET-AI ==="
if ! python3 -m pip install --no-cache-dir admet-ai; then
  echo "ECHEC : ADMET-AI (à diagnostiquer avant de partager le lien)."
  failed=1
fi

echo "=== DECIMER ==="
if ! python3 -m pip install --no-cache-dir DECIMER; then
  echo "ECHEC : DECIMER (à diagnostiquer avant de partager le lien)."
  failed=1
fi

echo "=== SyGMa (avec RDKit/InChI déjà installé) ==="
if ! python3 -m pip install --no-cache-dir --no-build-isolation SyGMa; then
  echo "ECHEC : SyGMa (à diagnostiquer avant de partager le lien)."
  failed=1
fi

echo "=== Vérification des installations ==="
if ! python3 .devcontainer/check_ready.py; then
  failed=1
fi

if [ "$failed" -ne 0 ]; then
  echo "ATTENTION : installation scientifique incomplète. Ne pas ouvrir le lien public."
  exit 1
fi

echo "Dépendances installées. Les calculs réels et API distantes restent à tester."
