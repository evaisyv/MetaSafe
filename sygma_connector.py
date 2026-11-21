"""SyGMa local via sous-processus borné, sans transmission réseau.
Les données produites ne sont pas des données cliniques validées.
"""
from __future__ import annotations
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix='/api/sygma', tags=['SyGMa — métabolites exploratoires'])
PROJECT_DIR = Path(__file__).resolve().parent


class Request(BaseModel):
    smiles: str = Field(min_length=1, max_length=1000)


@router.get('/status')
def status():
    return {
        'installe': importlib.util.find_spec('sygma') is not None,
        'methode': 'exécution locale, aucun transfert réseau',
        'scenario': '1 cycle phase I puis 1 cycle phase II',
        'source': 'https://github.com/3D-e-Chem/sygma',
    }


@router.post('/predict')
def predict(body: Request):
    if importlib.util.find_spec('sygma') is None:
        raise HTTPException(status_code=503, detail='SyGMa non installé. Dans le terminal .venv : python -m pip install SyGMa==1.1.0')
    try:
        result = subprocess.run(
            [sys.executable, '-m', 'sygma_worker'],
            input=body.smiles + '\n', capture_output=True, text=True,
            timeout=35, cwd=str(PROJECT_DIR), check=False,
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail='SyGMa a dépassé 35 secondes pour cette structure. Le calcul a été arrêté.')
    except OSError as exc:
        raise HTTPException(status_code=503, detail='Impossible de lancer le moteur SyGMa : ' + type(exc).__name__)
    try:
        payload = json.loads(result.stdout)
    except (ValueError, TypeError):
        raise HTTPException(status_code=503, detail='SyGMa n’a pas renvoyé de JSON exploitable (compatibilité avec Python/RDKit à vérifier).')
    if result.returncode != 0:
        msg = str(payload.get('message') or payload.get('error') or 'Erreur du moteur')[:240] if isinstance(payload, dict) else 'Erreur du moteur'
        raise HTTPException(status_code=503, detail='Échec de SyGMa : ' + msg)
    if not isinstance(payload, dict) or not isinstance(payload.get('metabolites'), list):
        raise HTTPException(status_code=503, detail='Format de réponse SyGMa inattendu')
    payload['source'] = 'SyGMa — 3D-e-Chem'
    payload['utilisation'] = 'Criblage exploratoire uniquement, aucune interprétation clinique automatique'
    return payload
