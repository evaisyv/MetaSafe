"""DDInter local research signals. Separate from regulatory clinical classifications."""
from __future__ import annotations

import sqlite3
from functools import lru_cache
from pathlib import Path

from ddi_engine_v3 import ALIASES, clean

DATABASE = Path(__file__).resolve().parent / 'data' / 'ddinter' / 'ddinter.sqlite'
LEVEL_FR = {'Major': 'Majeure (DDInter)', 'Moderate': 'Modérée (DDInter)', 'Minor': 'Mineure (DDInter)'}

# Existing app aliases represent strictly lexical equivalents, NOT therapeutic class equivalence.
@lru_cache(maxsize=1)
def _alias_groups():
    graph = {}
    for a, b in ALIASES.items():
        a, b = clean(a), clean(b)
        graph.setdefault(a, set()).add(b)
        graph.setdefault(b, set()).add(a)
    return graph


def _candidates(names):
    groups = _alias_groups()
    result = set()
    for raw in names:
        key = clean(raw)
        if not key:
            continue
        result.add(key)
        result.update(groups.get(key, ()))
    return sorted(result)


def database_status():
    if not DATABASE.is_file():
        return {'disponible': False, 'motif': 'Base DDInter absente : data/ddinter/ddinter.sqlite'}
    try:
        with sqlite3.connect(f'file:{DATABASE.as_posix()}?mode=ro', uri=True, timeout=2) as conn:
            conn.execute('SELECT id_a, drug_a, id_b, drug_b, level, sources FROM ddinter_pairs LIMIT 1').fetchone()
        return {'disponible': True, 'chemin': str(DATABASE)}
    except sqlite3.Error as exc:
        return {'disponible': False, 'motif': f'Base DDInter illisible : {type(exc).__name__}'}


def lookup_pair(names_a, names_b, limit=20):
    """Match exact DDInter substance labels only. No substring/class/SMILES inference."""
    a_names = _candidates(names_a)
    b_names = _candidates(names_b)
    if not a_names or not b_names or not DATABASE.is_file():
        return []
    a, b = set(a_names), set(b_names)
    union = sorted(a | b)
    placeholders = ','.join('?' for _ in union)
    sql = f'''SELECT id_a, drug_a, id_b, drug_b, level, levels_observed, sources
              FROM ddinter_pairs
              WHERE drug_a COLLATE NOCASE IN ({placeholders})
                 OR drug_b COLLATE NOCASE IN ({placeholders})'''
    signals = []
    try:
        with sqlite3.connect(f'file:{DATABASE.as_posix()}?mode=ro', uri=True, timeout=3) as conn:
            for ia, na, ib, nb, level, observed, sources in conn.execute(sql, union + union):
                x, y = clean(na), clean(nb)
                if not ((x in a and y in b) or (x in b and y in a)):
                    continue
                signals.append({
                    'substances': [na, nb],
                    'identifiants': [ia, ib],
                    'niveau_ddinter': level,
                    'libelle_gravite': LEVEL_FR.get(level, 'Non renseignée'),
                    'gravites_observees': observed.split('|') if observed else [],
                    'fichiers_source': sources.split('|') if sources else [],
                    'source': 'DDInter (base CSV locale)',
                    'interpretation': 'Signal issu de DDInter, à vérifier dans les RCP pertinents. La gravité DDInter ne constitue pas une classification réglementaire française.',
                })
    except sqlite3.Error:
        return []
    priority = {'Major': 0, 'Moderate': 1, 'Minor': 2}
    signals.sort(key=lambda x: (priority.get(x['niveau_ddinter'], 9), x['substances']))
    return signals[:limit]
