"""Exploratory chemical identity candidates after DECIMER.

Important: a Tanimoto 2D fingerprint score is structural similarity, NOT
probability that DECIMER read the drawing correctly and NOT drug identity.
No near-match is substituted without an explicit user click.
"""
from __future__ import annotations

from typing import Any

from chemistry import canonical
from identity import KNOWN
from similarity import LOCAL, analogs
from ocr_identity import resolve_ocr_smiles, _match_specialities, _clean_pubchem_label
import french_rcp as fr

MAX_ROWS = 7
MIN_SCORE = 50.0


def _local_names() -> dict[str, str]:
    names: dict[str, str] = {}
    for name, structure in [*KNOWN.values(), *LOCAL]:
        try:
            canon = canonical(structure)
        except (ValueError, TypeError):
            continue
        # Curated local names are a convenience; not authoritative drug labels.
        names.setdefault(canon, name)
    return names


def _read_synonyms(cids: list[int], *, online: bool) -> dict[int, list[str]]:
    """One bounded PubChem batch request for short-listed CIDs, not 7 serial calls."""
    if not online or not cids:
        return {}
    from identity import fetch_json, PUG
    safe = sorted({int(cid) for cid in cids if cid and int(cid) > 0})[:10]
    if not safe:
        return {}
    res = fetch_json(f'{PUG}/compound/cid/{",".join(map(str,safe))}/synonyms/JSON', timeout=8)
    items = ((res or {}).get('InformationList') or {}).get('Information') or []
    out: dict[int, list[str]] = {}
    for item in items:
        try:
            cid = int(item.get('CID'))
        except (TypeError, ValueError):
            continue
        if cid not in safe:
            continue
        out[cid] = list(dict.fromkeys(s for s in item.get('Synonym', [])[:150] if _clean_pubchem_label(s)))[:60]
    return out


def _catalog_candidates(names: list[str], catalogue: list[dict] | None):
    if catalogue is None:
        return 'unavailable', [], 'Catalogue BDPM indisponible.'
    if not names:
        return 'unknown', [], 'Dénomination de substance non vérifiée.'
    # The previous V6 module matches only mono-active BDPM composition. It
    # deliberately does not claim therapeutic equivalence from shared names.
    matches = _match_specialities(list(dict.fromkeys(names[:35])), catalogue)
    if matches:
        return 'possible_match', matches[:2], f'{len(matches)} spécialité(s) rapprochée(s) par dénomination (à vérifier).'
    return 'not_found', [], 'Aucune correspondance par nom dans le catalogue consulté (non exhaustif).'


def search_candidates(smiles: str, *, online=True, limit: int = 5) -> dict[str, Any]:
    """Exact identity, then structural neighbours, without blocking ADMET.

    If PubChem fails, return locally scored molecules and an explicit warning.
    No numerical confidence of chemical identification is invented.
    """
    if not 2 <= limit <= MAX_ROWS:
        raise ValueError('Nombre de candidats hors limites (2 à 7).')
    query = canonical(smiles)
    exact = resolve_ocr_smiles(query, online=online)
    local_names = _local_names()
    exact_identity = exact.get('identity') or {}
    if exact_identity.get('status') == 'unknown' and query in local_names:
        # An illustrative structure can suggest a name offline, without
        # pretending to be an authenticated PubChem / DCI identity.
        exact_identity = {
            **exact_identity,
            'name': local_names[query],
            'status': 'local_reference',
            'confidence': 'Structure identique à un exemple local illustratif ; identité médicamenteuse non confirmée par PubChem',
        }

    # Existing MetaSafe engine already obtains real PubChem 2D candidate
    # structures, computes uniformly RDKit Morgan/Tanimoto and sorts results.
    # PubChem search threshold uses PubChem fingerprints; displayed scores are
    # explicitly recalculated RDKit Morgan, so these metrics are not conflated.
    try:
        neighborhood = analogs(query, online=online, threshold=60, limit=40)
    except (ValueError, RuntimeError, TypeError) as exc:
        neighborhood = {'resultats': [], 'avertissement': 'Analogues indisponibles : '+str(exc)[:90]}
    raw = neighborhood.get('resultats') or []
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()

    if exact_identity.get('name'):
        rows.append({
            'smiles': query,
            'name': exact_identity['name'],
            'cid': exact_identity.get('cid'),
            'pubchem_url': exact_identity.get('pubchem_url'),
            'similarity_pct': 100.0,
            'exact_structure': True,
            'origin': exact_identity.get('confidence') or 'Identité trouvée',
            'kind': 'same_structure',
        })
        seen.add(query)

    for row in raw:
        other = row.get('smiles')
        try:
            canon = canonical(other)
            score = float(row.get('similarite_pct'))
        except (ValueError, TypeError):
            continue
        if canon == query or canon in seen or score < MIN_SCORE or score > 100:
            continue
        seen.add(canon)
        cid = row.get('cid')
        label = local_names.get(canon) or row.get('nom') or 'Composé PubChem'
        rows.append({
            'smiles': canon,
            'name': label,
            'cid': int(cid) if cid else None,
            'pubchem_url': f'https://pubchem.ncbi.nlm.nih.gov/compound/{int(cid)}' if cid else None,
            'similarity_pct': round(score, 1),
            'exact_structure': False,
            'origin': row.get('source') or 'Référence locale',
            'kind': 'neighbor',
        })

    rows.sort(key=lambda x: (not x['exact_structure'], -x['similarity_pct'], x['name']))
    # Prepare a few more hits than shown to allow a drug-name match to be
    # favored among close structural analogues, but keep network work bounded.
    selected = rows[:min(max(limit+10, 15), 24)]
    synonym_map = _read_synonyms([r['cid'] for r in selected if r['cid']], online=online)
    catalogue = fr._official_catalog()
    for item in selected:
        name = item['name']
        aliases = synonym_map.get(item['cid'], []) if item['cid'] else []
        local = local_names.get(item['smiles'])
        labels = list(dict.fromkeys(s for s in [local, name, *aliases] if _clean_pubchem_label(s)))
        status, specs, comment = _catalog_candidates(labels, catalogue)
        item['bdpm_status'] = status
        item['bdpm_examples'] = [{'name': r['name'], 'cis': r['cis'], 'rcp_url': r['rcp_url']} for r in specs]
        item['bdpm_message'] = comment
        # Prefer a well-understood name only when evidenced by a matching
        # local structure or BDPM ingredient. Generic PubChem labels may be IUPAC.
        if local:
            item['name'] = local
            item['name_type'] = 'Dénomination locale illustrative (non certifiée DCI)'
        elif specs:
            # Prefer a synonym matching the BDPM active substance, not a
            # brand name or a random PubChem synonym.
            bname = fr.norm(specs[0].get('substance_bdpm') or '')
            matching = next((s for s in labels if fr.norm(s) == bname), None)
            if matching:
                item['name'] = matching
            item['name_type'] = 'Dénomination rapprochée de la BDPM (vérifier forme / sel)'
        else:
            item['name_type'] = 'Nom chimique PubChem ; statut médicament non confirmé'

    # Order primarily by score. On equal scores, documented ingredient match
    # is more useful than a generic compound. Never re-rank weak compounds
    # above stronger chemically similar molecules without disclosing it.
    selected.sort(key=lambda x: (not x['exact_structure'], -x['similarity_pct'], x['bdpm_status'] != 'possible_match'))
    # Include structurally close medicine *candidates* when available, not only
    # generic PubChem records, while always exposing their numerical score.
    selected_top = selected[:min(2,limit)]
    for candidate in selected:
        if len(selected_top) >= limit:
            break
        if candidate in selected_top:
            continue
        if candidate['bdpm_status'] == 'possible_match' or candidate['smiles'] in local_names:
            selected_top.append(candidate)
    for candidate in selected:
        if len(selected_top) >= limit:
            break
        if candidate not in selected_top:
            selected_top.append(candidate)
    rows = sorted(selected_top, key=lambda x: (not x['exact_structure'], -x['similarity_pct']))
    status = exact_identity.get('status', 'unknown')
    return {
        'smiles': query,
        'identity': exact_identity,
        'specialities': exact.get('specialities') or {},
        'candidates': rows,
        'mode': 'exact' if status in ('pubchem_exact', 'local') else ('local_example' if status == 'local_reference' else ('similarity' if rows else 'unknown')),
        'similarity_method': 'Tanimoto RDKit · empreintes Morgan, rayon 2, 2 048 bits (similarité de structure uniquement)',
        'pubchem_coverage': 'disabled' if not online else 'partial' if neighborhood.get('avertissement') else 'searched',
        'warning': neighborhood.get('avertissement'),
        'notice': ('Les pourcentages ne sont ni des probabilités d’identification ni des scores de confiance de DECIMER. '
                   'Une similarité de 100 % peut exister entre stéréoisomères : seule la comparaison explicite du SMILES canonique indique une identité de structure. '
                   'Vérifie toujours l’image, les liaisons, la stéréochimie et les sels. '
                   'Les candidats proches ne remplacent jamais le SMILES reconnu sans ton choix.'),
        'analysis_smiles': query,
    }
