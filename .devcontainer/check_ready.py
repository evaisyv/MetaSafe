"""Vérifie les dépendances, pas l'exactitude clinique des prédictions."""

import importlib.util
import sys

missing = []

for label, module in (
    ("FastAPI", "fastapi"),
    ("RDKit", "rdkit"),
    ("SyGMa", "sygma"),
    ("DECIMER", "DECIMER"),
):
    print(f"{'OK' if installed else 'MANQUANT'} : {label}")
    if not installed:
        missing.append(label)

    from rdkit import Chem
    from rdkit.Chem import inchi

    _ = inchi.MolToInchi(Chem.MolFromSmiles("CCO"))
    print("OK : RDKit avec support InChI")
except Exception as exc:
    print(f"MANQUANT : RDKit/InChI ({type(exc).__name__})")
    missing.append("RDKit/InChI")

print("À TESTER : Deep-PK, GLORYx, ADMETlab, ChEMBL, DDInter et calculs réels")
if missing:
    sys.exit(1)
