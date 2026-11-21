"""Client GLORYx/NERDD : vrais jobs API, pagination et cache local.

Les résultats sont des hypothèses in silico, non des métabolites mesurés.
Le service n'est appelé que lorsque USE_GLORYX=1.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
import re
import threading
import time
from typing import Any

import requests

LOG = logging.getLogger(__name__)
BASE = 'https://nerdd.univie.ac.at/api'
DOCS = 'https://nerdd.univie.ac.at/gloryx/api'
_LOCK = threading.Lock()


class GloryxError(RuntimeError):
    pass


def _dir() -> Path:
    """Répertoire de cache interne au projet VIDAL (modifiable)."""
    return Path(os.getenv('GLORYX_CACHE_DIR', str(Path(__file__).resolve().parent / '.gloryx_cache')))


def _key(smiles: str) -> str:
    return hashlib.sha256(smiles.encode('utf-8')).hexdigest()


def _job_file(smiles: str) -> Path:
    return _dir() / (_key(smiles) + '.job.json')


def _result_file(smiles: str) -> Path:
    return _dir() / (_key(smiles) + '.result.json')


def _load(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(path: Path, payload: dict) -> None:
    # Les structures SMILES sont conservées uniquement dans les résultats de métabolites;
    # les fichiers sont dans le dossier de projet et ne doivent pas être publiés.
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + '.tmp')
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
        tmp.replace(path)


def _api(client: Any, method: str, path: str, **kwargs) -> dict:
    url = BASE + path
    try:
        response = client.request(method, url, timeout=(10, 35), **kwargs)
        if response.status_code == 429:
            raise GloryxError('GLORYx limite les requêtes (HTTP 429). Attendre avant de réessayer.')
        if not response.ok:
            raise GloryxError(f'GLORYx HTTP {response.status_code} : {response.text[:180]}')
        payload = response.json()
    except requests.RequestException as exc:
        raise GloryxError(f'Service GLORYx inaccessible ({type(exc).__name__})') from exc
    except ValueError as exc:
        raise GloryxError('Réponse GLORYx non JSON') from exc
    if not isinstance(payload, dict):
        raise GloryxError(f'Réponse GLORYx inattendue : {type(payload).__name__}')
    return payload


def parse_metabolites(rows: list, input_smiles: str, max_results: int = 100) -> list[dict]:
    """Lire les clés réellement observées : metabolite_smiles, priority_score, rank, reaction_type.

    Ne pas traiter priority_score comme probabilité clinique ou fréquence de formation.
    """
    metabolites = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        smiles = str(row.get('metabolite_smiles') or '').strip()
        if not smiles or smiles in seen:
            continue
        if smiles == input_smiles:
            # N'affiche pas la structure inchangée comme métabolite.
            continue
        seen.add(smiles)
        score = row.get('priority_score')
        try:
            score = float(score)
            if not 0 <= score <= 1:
                score = None
        except (TypeError, ValueError):
            score = None
        rank = row.get('rank')
        try:
            rank = int(rank)
        except (ValueError, TypeError):
            rank = None
        transformation = str(row.get('reaction_type') or 'Transformation non précisée')[:140]
        metabolites.append({
            'name': str(row.get('name') or 'Métabolite prédit')[:110] or 'Métabolite prédit',
            'smiles': smiles[:1200],
            'reaction': transformation,
            'reaction_type': transformation,
            'score': score,
            'rank': rank,
            'source': 'GLORYx',
            'evidence': 'Prédiction in silico ; structure, quantité et activité non confirmées expérimentalement',
        })
        if len(metabolites) >= max_results:
            break
    return metabolites


def gloryx(smiles: str, *, session: Any | None = None, time_limit: int | None = None,
           sleep: Any = time.sleep, now: Any = time.time) -> list[dict]:
    if os.getenv('USE_GLORYX', '0') != '1':
        raise GloryxError('Désactivé : ajouter USE_GLORYX=1 dans .env')
    if not 1 <= len(smiles) <= 1500 or any(ord(ch) < 32 for ch in smiles):
        raise GloryxError('SMILES invalide pour la requête GLORYx')
    # Ne pas créer de job si la réponse a déjà été sauvegardée récemment.
    previous = _load(_result_file(smiles))
    ttl = min(30 * 86400, max(3600, int(os.getenv('GLORYX_CACHE_SECONDS', '604800'))))
    if previous.get('saved_at') and now() - previous['saved_at'] < ttl and isinstance(previous.get('metabolites'), list):
        return previous['metabolites']

    client = session or requests.Session()
    stored = _load(_job_file(smiles))
    job_id = stored.get('job_id')
    # Réutilise le job de tester_gloryx.py (aspirine), uniquement si le SMILES correspond.
    # Cela évite de lancer un nouveau calcul juste après le test déjà réussi.
    if not job_id:
        earlier = _load(Path(__file__).resolve().parent / '.gloryx_test_job.json')
        if earlier.get('smiles') == smiles and isinstance(earlier.get('job_id'), str):
            job_id = earlier['job_id']
            if re.fullmatch(r'[\w-]{8,140}', job_id):
                _save(_job_file(smiles), {'job_id':job_id, 'created_at':now()})
                stored = _load(_job_file(smiles))
    if not isinstance(job_id, str) or not re.fullmatch(r'[\w-]{8,140}', job_id) or now() - stored.get('created_at', 0) > 2 * 86400:
        task = _api(client, 'POST', '/gloryx/jobs', data={'inputs': smiles})
        job_id = task.get('id')
        if not isinstance(job_id, str) or not re.fullmatch(r'[\w-]{8,140}', job_id):
            raise GloryxError('Le serveur GLORYx n’a pas fourni d’identifiant de calcul valide')
        _save(_job_file(smiles), {'job_id': job_id, 'created_at': now()})

    deadline = time.monotonic() + (min(120, max(1, time_limit)) if time_limit is not None else min(120, max(10, int(os.getenv('GLORYX_WAIT_SECONDS', '75')))))
    state = 'inconnu'
    while True:
        payload = _api(client, 'GET', '/jobs/' + job_id)
        state = str(payload.get('status') or 'inconnu').lower()
        if state in ('completed', 'finished', 'success', 'succeeded'):
            break
        if state in ('failed', 'error', 'canceled', 'cancelled'):
            raise GloryxError(f'Le serveur GLORYx signale un échec du calcul : {state}')
        if time.monotonic() >= deadline:
            raise GloryxError('Calcul GLORYx encore en cours ; identifiant conservé. Relancer plus tard sans nouvelle soumission.')
        sleep(min(5, max(0, deadline - time.monotonic())))

    # Pagination : num_pages_total est fourni par le statut NERDD. On impose un plafond.
    total_pages = payload.get('num_pages_total')
    try:
        total_pages = int(total_pages)
    except (ValueError, TypeError):
        total_pages = 1
    total_pages = max(1, min(total_pages, 12))
    all_rows = []
    page = 1
    while page <= total_pages:
        result = _api(client, 'GET', '/jobs/' + job_id + '/results', params={'page': page})
        rows = result.get('data')
        if not isinstance(rows, list):
            raise GloryxError('GLORYx a répondu sans liste de métabolites dans le champ data')
        all_rows.extend(rows)
        if len(all_rows) >= 250:
            break
        # Le champ pagination peut indiquer plus de pages que le statut initial.
        if page == 1 and total_pages == 1 and isinstance(result.get('pagination'), dict):
            p = result['pagination']
            for field in ('total_pages', 'num_pages_total', 'pages'):
                try:
                    total_pages = max(1, min(int(p[field]), 12))
                    break
                except (KeyError, ValueError, TypeError):
                    pass
        page += 1
    mets = parse_metabolites(all_rows, smiles, max_results=100)
    # Une liste vide est une exécution valide si le moteur a achevé sans structure.
    _save(_result_file(smiles), {'saved_at': now(), 'job_id': job_id, 'metabolites': mets, 'rows_returned': len(all_rows)})
    return mets
