"""Structure DECIMER -> identité probable (PubChem) -> spécialités BDPM.

Recherche documentaire exploratoire : une structure reconnue par OCR doit être
vérifiée sur son dessin. Un match BDPM par dénomination de substance active n'est
pas une preuve automatique d'équivalence pharmaceutique ou thérapeutique.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from identity import identify, fetch_json, KNOWN, PUG
from chemistry import canonical
import french_rcp as fr

router = APIRouter(prefix='/api/ocr', tags=['DECIMER — identification'])


def _clean_pubchem_label(candidate: str) -> bool:
    """Keep plausible chemical names, not registry IDs, HTML, or free text."""
    if not isinstance(candidate, str) or not 2 <= len(candidate) <= 95:
        return False
    if not any(ch.isalpha() for ch in candidate):
        return False
    if candidate.count(' ') > 8 or '<' in candidate or '>' in candidate:
        return False
    import re
    if re.fullmatch(r'[0-9\-\s\.]+', candidate):
        return False
    if re.match(r'^(CAS|CHEBI|CID|SCHEMBL|NSC|DB|UNII)[-:\s]', candidate, re.I):
        return False
    return True


def _pubchem_descriptions(cid: int) -> tuple[str | None, list[str]]:
    """Name and synonyms of the CID whose 3D/stereo identity was checked earlier."""
    title = None
    synonyms: list[str] = []
    data = fetch_json(f'{PUG}/compound/cid/{cid}/description/JSON', timeout=7)
    rows = ((data or {}).get('InformationList') or {}).get('Information') or []
    if rows:
        title = next((s for s in (row.get('Title') for row in rows)
                      if _clean_pubchem_label(s)), None)
    data = fetch_json(f'{PUG}/compound/cid/{cid}/synonyms/JSON', timeout=7)
    records = ((data or {}).get('InformationList') or {}).get('Information') or []
    for item in records[:1]:
        for synonym in (item.get('Synonym') or [])[:450]:
            if _clean_pubchem_label(synonym):
                synonyms.append(synonym)
    return title, list(dict.fromkeys(synonyms))[:120]


def _known_label(smiles: str) -> str | None:
    for name, structure in KNOWN.values():
        try:
            if canonical(structure) == smiles:
                return name
        except ValueError:
            pass
    return None


def _source_date():
    """Date imported, NOT claimed to be publication date of the BDPM content."""
    try:
        import json
        with fr.OFFICIAL_CATALOG_FILE.open(encoding='utf-8') as f:
            meta = json.load(f)
        stamp = meta.get('downloaded_at')
        if stamp:
            return datetime.fromisoformat(stamp.replace('Z','+00:00')).date().isoformat()
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return None


def _match_specialities(names: list[str], catalogue: list[dict]) -> list[dict]:
    """Match only explicitly documented mono-active compositions. Not co-formulations."""
    norm_names = fr.normalized_names(names[0], names[1:]) if names else []
    # Synonyms are taken from one exact PubChem CID; canonical presence checked upstream.
    results = []
    for item in catalogue:
        if not isinstance(item, dict) or not item.get('cis'):
            continue
        parts = fr.components(item)
        if len(parts) != 1 or not fr._same_single_ingredient(parts[0], norm_names):
            continue
        results.append({
            'cis': str(item['cis']),
            'name': str(item.get('elementPharmaceutique') or '').strip(),
            'substance_bdpm': parts[0],
            'forme': str(item.get('formePharmaceutique') or '').strip(),
            'voies': item.get('voiesAdministration') or [],
            'autorisation': str(item.get('statusAutorisation') or '').strip(),
            'commercialisation': str(item.get('etatComercialisation') or '').strip(),
            'rcp_url': f"https://base-donnees-publique.medicaments.gouv.fr/medicament/{item['cis']}/extrait",
        })
    def _priority(row):
        state = fr.norm(row['autorisation'])
        commercial = fr.norm(row['commercialisation'])
        return (0 if ('active' in state or 'valide' in state) else 1,
                0 if 'commercialis' in commercial and 'non commercialis' not in commercial else 1,
                row['name'])
    return sorted(results, key=_priority)


def resolve_ocr_smiles(smiles: str, online=True) -> dict[str, Any]:
    try:
        smiles = canonical(smiles)
    except (ValueError, TypeError) as exc:
        raise ValueError('SMILES non reconnu comme structure chimique valide.') from exc
    # The name lookup must never take PubChem's nearest *similar* structure.
    res = identify(smiles, online=online)
    cid = res.get('cid')
    exact_pubchem = cid is not None and 'identité exacte' in (res.get('source') or '')
    title, synonyms = (None, [])
    if exact_pubchem and online:
        title, synonyms = _pubchem_descriptions(int(cid))
    known = _known_label(smiles)
    reported = res.get('name')
    if reported in ('Nouvelle molécule (nom non documenté)', '', None):
        reported = None
    name = known or title or reported
    # A systematic PubChem IUPAC name is a possible identity, not a validated DCI.
    if not name:
        name = None
    names = list(dict.fromkeys(x for x in [known, title, reported, *synonyms] if _clean_pubchem_label(x)))
    catalogue = fr._official_catalog()
    date = _source_date() if catalogue else None
    result = {
        'smiles': smiles,
        'identity': {
            'name': name,
            'status': ('pubchem_exact' if exact_pubchem else 'local' if known else 'unknown'),
            'confidence': ('PubChem : correspondance de structure exacte' if exact_pubchem
                           else 'Correspondance exacte dans un petit lexique local (non certifiée DCI)' if known
                           else 'Identité non déterminée ; aucune structure approchante utilisée'),
            'cid': int(cid) if exact_pubchem else None,
            'pubchem_url': f'https://pubchem.ncbi.nlm.nih.gov/compound/{int(cid)}' if exact_pubchem else None,
            'ocr_warning': 'Résultat fondé sur le SMILES issu de DECIMER : vérifier les atomes, liaisons, charges et stéréochimie sur l’image.'
        },
        'specialities': {
            'status': 'unavailable', 'count': None, 'examples': [],
            'catalog_imported': date,
            'catalog_source': 'https://base-donnees-publique.medicaments.gouv.fr/telechargement',
            'message': 'Catalogue BDPM local non importé : impossible de vérifier les spécialités françaises.',
        },
    }
    if catalogue is None:
        return result
    if not names:
        result['specialities']['status'] = 'identity_unknown'
        result['specialities']['message'] = 'Nom de substance non identifié : recherche des spécialités impossible, même si le catalogue BDPM est présent.'
        return result
    matched = _match_specialities(names, catalogue)
    if matched:
        result['specialities'].update({
            'status':'found', 'count':len(matched), 'examples':matched[:6],
            'message':f"{len(matched)} spécialité(s) contenant une substance de même dénomination retrouvée(s) dans la BDPM importée. Vérifier sel, forme, dosage et voie ; équivalence thérapeutique non établie.",
        })
    else:
        result['specialities'].update({
            'status':'not_found', 'count':0,
            'message':'Aucune spécialité équivalente retrouvée dans le catalogue BDPM consulté à partir des noms disponibles. Cela ne prouve pas qu’aucun médicament n’existe en France ou ailleurs.',
        })
    return result


@router.get('/identity')
def ocr_identity(smiles: str = Query(min_length=1,max_length=1500)):
    try:
        from app import ONLINE  # Same runtime flag as original name resolution.
        return resolve_ocr_smiles(smiles, online=ONLINE)
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.get('/candidates')
def ocr_candidates(smiles: str = Query(min_length=1, max_length=1500)):
    from app import ONLINE
    from ocr_candidate_search import search_candidates
    try:
        return search_candidates(smiles, online=ONLINE, limit=5)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
