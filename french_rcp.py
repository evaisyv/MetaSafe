"""RCP français : connecteur non officiel à la BDPM, via API déclarée sur data.gouv.fr.

Cette API tierce n'est PAS une API de l'ANSM. Le contenu source est celui de
la Base de données publique des médicaments. Nous ne mélangeons jamais les
RCP de différentes spécialités dans une même affirmation.
"""
from __future__ import annotations
import html
import json
import os
import re
import time
import threading
import unicodedata
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import quote

from services import fetch, SourceError

ROOT = 'https://medicaments-api.giygas.dev/v1/medicaments'
SOURCE_URL = 'https://base-donnees-publique.medicaments.gouv.fr/'
API_URL = 'https://medicaments-api.giygas.dev/'
EXPORT_URL = ROOT + '/export'
CACHE_DIR = Path(__file__).resolve().parent / '.bdpm_cache'
CACHE_FILE = CACHE_DIR / 'catalogue_v1.json'
OFFICIAL_CATALOG_FILE = CACHE_DIR / 'catalogue_officiel.json'
CATALOG_TTL = 24 * 3600
_CATALOG_LOCK = threading.RLock()
_OFFICIAL_MEMORY: tuple[int, int, list[dict]] | None = None
_RCP_CACHE_DIR = CACHE_DIR / 'rcp'
_RCP_TTL = 24 * 3600

# Quelques synonymes usuels FR/EN, sans prétention d'exhaustivité. Le CID et
# le SMILES viennent toujours des autres connecteurs ; aucune identité chimique
# n'est inventée à partir de ces synonymes.
ALIASES = {
    'aspirin': ('aspirine', 'acide acetylsalicylique'),
    'aspirine': ('acide acetylsalicylique', 'aspirin'),
    'acetylsalicylic acid': ('acide acetylsalicylique', 'aspirine'),
    'acetaminophen': ('paracetamol',),
    'paracetamol': ('acetaminophen',),
    'ibuprofen': ('ibuprofene',),
    'ibuprofene': ('ibuprofen',),
    'metformin': ('metformine',),
    'metformine': ('metformin',),
    'tamoxifen': ('tamoxifene',),
    'tamoxifene': ('tamoxifen',),
    'finasteride': ('finasteride',),
    'atorvastatin': ('atorvastatine',),
    'atorvastatine': ('atorvastatin',),
    'atorvastatin calcium': ('atorvastatine',),
}


def normalized_names(name: str, other_names: list[str] | None = None) -> list[str]:
    raw = [name] + list(other_names or [])
    normalized = [norm(x) for x in raw if norm(x)]
    for candidate in list(normalized):
        normalized.extend(norm(alias) for alias in ALIASES.get(candidate, ()))
    return list(dict.fromkeys(normalized))


def _read_cached_catalog() -> list[dict] | None:
    try:
        with CACHE_FILE.open('r', encoding='utf-8') as fh:
            data = json.load(fh)
        if isinstance(data, list) and len(data) > 1000:
            return data
    except (OSError, ValueError, TypeError):
        pass
    return None


def _official_catalog() -> list[dict] | None:
    """Read the optional official BDPM identification catalogue once per version."""
    global _OFFICIAL_MEMORY
    with _CATALOG_LOCK:
        try:
            stat=OFFICIAL_CATALOG_FILE.stat()
            if (_OFFICIAL_MEMORY and _OFFICIAL_MEMORY[0]==stat.st_mtime_ns
                    and _OFFICIAL_MEMORY[1]==stat.st_size):
                return _OFFICIAL_MEMORY[2]
            with OFFICIAL_CATALOG_FILE.open('r', encoding='utf-8') as f:
                record=json.load(f)
            items=record.get('medicaments') if isinstance(record,dict) else None
            if isinstance(items,list) and len(items)>1000:
                _OFFICIAL_MEMORY=(stat.st_mtime_ns,stat.st_size,items)
                return items
        except (OSError, ValueError, TypeError):
            pass
        return None


def fetch_rcp_by_cis(cis: str) -> dict:
    """Load the official-source RCP via the documented third-party API.

    A successful response is cached locally for 24h, never a failure.
    A stale cached document may be shown only with its age explicitly marked.
    """
    if not re.fullmatch(r'\d{8}',str(cis)):
        raise SourceError('CIS invalide')
    target=_RCP_CACHE_DIR/(str(cis)+'.json')
    cached=None
    try:
        with target.open('r',encoding='utf-8') as f: cached=json.load(f)
        if (isinstance(cached,dict) and cached.get('sections')
            and time.time()-target.stat().st_mtime < _RCP_TTL):
            return cached
    except (OSError,ValueError,TypeError):
        cached=None
    try:
        try:
            data=fetch(f'{ROOT}/{cis}/rcp')
            if not isinstance(data,dict) or not isinstance(data.get('sections'),list) or not data['sections']:
                raise SourceError('Réponse RCP du service tiers vide ou mal formée')
        except SourceError as api_error:
            # Official page fallback must verify RCP section 4.5 and CIS.
            # If it fails, preserve the real error; no fabricated RCP.
            try:
                from rcp_officiel_secours import obtenir_rcp_page_officielle
                data=obtenir_rcp_page_officielle(cis)
            except Exception as page_error:
                raise SourceError('API RCP indisponible : '+str(api_error)[:100]+
                                  ' ; page officielle non extractible : '+str(page_error)[:100]) from page_error
        if not isinstance(data,dict) or not isinstance(data.get('sections'),list) or not data['sections']:
            raise SourceError('RCP vide ou réponse inattendue')
        _RCP_CACHE_DIR.mkdir(parents=True,exist_ok=True)
        tmp=target.with_suffix('.tmp')
        tmp.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
        tmp.replace(target)
        return data
    except SourceError:
        if isinstance(cached,dict) and cached.get('sections'):
            return {**cached, '_cache_perime':True}
        raise


def _catalog() -> tuple[list[dict], bool]:
    """Catalogue public de l'API tiers : 1 téléchargement / jour max.

    L'export complet est prévu et documenté par le fournisseur, on le conserve
    dans un cache local plutôt que de contourner sa limite de résultats.
    Le booléen signale l'usage éventuel d'un cache périmé après panne réseau.
    """
    with _CATALOG_LOCK:
        official = _official_catalog()
        if official is not None:
            # The date of the official monthly catalog must be checked by user.
            # Never mislabel an older file as a fresh RCP.
            return official, True
        if CACHE_FILE.exists() and time.time() - CACHE_FILE.stat().st_mtime < CATALOG_TTL:
            hit = _read_cached_catalog()
            if hit is not None:
                return hit, False
        old = _read_cached_catalog()
        try:
            data = fetch(EXPORT_URL)
            if not isinstance(data, list) or not data or len(data) < 1000:
                raise SourceError('Export BDPM invalide ou incomplet')
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            tmp = CACHE_FILE.with_suffix('.tmp')
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
            tmp.replace(CACHE_FILE)
            return data, False
        except SourceError as exc:
            if old:
                return old, True
            raise SourceError('Catalogue BDPM indisponible ; recherche par API impossible : ' + str(exc)[:150]) from exc


def _lookup_by_composition(catalog: list[dict], names: list[str]) -> list[dict]:
    """Match exact d'une unique substance active, jamais coformulation."""
    matched = []
    for drug in catalog:
        if not isinstance(drug, dict) or not drug.get('cis'):
            continue
        if _matching(drug, names):
            matched.append(drug)
    return matched



def norm(text: str) -> str:
    text = unicodedata.normalize('NFKD', str(text or ''))
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9 ]', ' ', text.lower())).strip()


class _HTMLText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.ignored = 0
    def handle_starttag(self, tag, attrs):
        if tag in {'script', 'style'}:
            self.ignored += 1
            return
        if tag in {'p', 'li', 'h1', 'h2', 'h3', 'h4', 'br', 'tr', 'div'}:
            self.parts.append('\n')
    def handle_endtag(self, tag):
        if tag in {'script', 'style'}:
            self.ignored = max(0, self.ignored - 1)
            return
        if tag in {'p', 'li', 'h1', 'h2', 'h3', 'h4', 'tr', 'div'}:
            self.parts.append('\n')
    def handle_data(self, data):
        if not self.ignored:
            self.parts.append(data)


def readable_markup(content: str) -> str:
    reader = _HTMLText()
    reader.feed(str(content or '')[:600000])
    result = html.unescape(''.join(reader.parts))
    return '\n'.join(re.sub(r'\s+', ' ', line).strip() for line in result.splitlines() if line.strip())


def components(drug: dict) -> list[str]:
    entries = drug.get('composition') or drug.get('compositions') or []
    if not isinstance(entries, list):
        return []
    names = []
    for row in entries:
        if not isinstance(row, dict):
            continue
        # BDPM utilise denominationSubstance, certaines sources utilisent substance.
        name = row.get('denominationSubstance') or row.get('substance') or row.get('nomSubstance') or ''
        # Uniquement les substances actives, exclure les excipients si le champ existe.
        nature = str(row.get('natureComposant') or row.get('nature') or '').lower()
        if nature and nature not in {'sa', 'substance active', 'active'}:
            continue
        if name:
            names.append(norm(name))
    return list(dict.fromkeys(names))


# Un principe actif peut figurer comme sel/hydrate dans la composition BDPM.
# L'équivalence ci-dessous ne change PAS l'identité de la formulation et n'est
# acceptée que si la spécialité comporte exactement une seule substance active.
# IMPORTANT : n'autoriser que des suffixes de sel/hydratation documentés, pas
# une correspondance arbitraire de préfixe chimique.
_ALLOWED_SALT_WORDS = {
    'calcique', 'calcium', 'sodique', 'sodium', 'potassique', 'potassium',
    'magnesique', 'magnesium', 'chlorhydrate', 'bromhydrate', 'fumarate',
    'hemifumarate', 'maleate', 'tartrate', 'succinate', 'phosphate',
    'sulfate', 'citrate', 'besilate', 'mesilate', 'tosilate', 'hydrate',
    'monohydrate', 'dihydrate', 'trihydrate', 'trihydratee', 'hemihydrate',
    'monohydratee', 'dihydratee', 'hemihydratee', 'anhydre'
}


def _same_single_ingredient(component: str, query_names: list[str]) -> bool:
    """Vrai seulement pour substance identique ou sel/hydrate explicitement balisé."""
    for query in query_names:
        if component == query:
            return True
        if component == query + " base" or any(component in (query + " " + salt + " de", salt + " de " + query) for salt in _ALLOWED_SALT_WORDS):
            return True
        if not component.startswith(query + ' '):
            continue
        suffix = component[len(query) + 1:].split()
        if suffix and all(word in _ALLOWED_SALT_WORDS for word in suffix):
            return True
    return False


def _matching(drug: dict, names: list[str]) -> bool:
    """Ne jamais accepter un médicament combinant plusieurs principes actifs."""
    parts = components(drug)
    if len(parts) > 1:
        return False
    if len(parts) == 1:
        return _same_single_ingredient(parts[0], names)
    # Attention : composition manquante != monocomposant vérifié. On autorise
    # une recherche par marque/générique pour tenter le RCP, mais le résultat
    # sera retenu uniquement si la rubrique 2 confirme UNE substance active.
    title = str(drug.get('elementPharmaceutique') or '')
    if not title or (' + ' in title) or ('/' in title.split(',')[0]):
        return False
    head = norm(title.split(',')[0])
    return any(head == n or head.startswith(n + ' ') for n in names)


def _verify_rcp_single_ingredient(rcp_sections: dict, names: list[str], drug: dict) -> bool:
    """Vérifier le RCP de référence quand le catalogue n'a pas de composition.

    Pas de conclusion clinique si nous ne pouvons pas établir l'identité.
    """
    parts = components(drug)
    if len(parts) == 1:
        return _same_single_ingredient(parts[0], names)
    if len(parts) > 1:
        return False
    # Si composition absente, seule la dénomination + la rubrique 2 permettent
    # une validation conservatrice. Les combinaisons explicites sont exclues.
    section2 = (rcp_sections.get('2') or {}).get('text') or ''
    head = norm(str(drug.get('elementPharmaceutique') or '').split(',')[0])
    if not section2 or not any(head == n or head.startswith(n + ' ') for n in names):
        return False
    t = norm(section2)
    return any(re.search(r'\b'+re.escape(n)+r'\b', t) for n in names)


def get_rcp(name: str, other_names: list[str] | None = None) -> dict:
    """Choisit UNE spécialité parmi les correspondances contrôlées, puis son RCP.

    Le choix est affiché avec CIS, spécialité et avertissement galénique.
    """
    names = normalized_names(name, other_names)
    if not names:
        raise SourceError('Nom vide pour le RCP')
    # Prefer a locally imported official catalogue: exact composition checks,
    # zero network lookups for the candidate list, stable on repeated analyses.
    official_catalog = _official_catalog()
    candidates = _lookup_by_composition(official_catalog, names) if official_catalog else []
    seen = {str(x['cis']) for x in candidates}
    errors = []
    # Une recherche directe dans les noms des spécialités : peu coûteuse.
    # IMPORTANT : le paramètre pageSize ne contourne PAS la limite de 250
    # résultats du service, qui retourne HTTP 400 pour les termes trop larges.
    for candidate in ([] if candidates else names[:5]):
        try:
            result = fetch(ROOT, {'search': candidate})
        except SourceError as exc:
            errors.append(str(exc))
            continue
        items = result if isinstance(result, list) else result.get('data', []) if isinstance(result, dict) else []
        for drug in items:
            if not isinstance(drug, dict) or not drug.get('cis') or not _matching(drug, names):
                continue
            cis = str(drug['cis'])
            if cis not in seen:
                seen.add(cis)
                candidates.append(drug)
        if len(candidates) >= 8:
            break
    used_catalog = bool(official_catalog and candidates)
    stale_catalog = used_catalog
    # Si aucun produit exact, la requête trop large / le nom de marque ou la
    # substance apparaissant seulement dans le champ composition passent par
    # l'export documenté plutôt que d'échouer sur HTTP 400.
    if not candidates:
        catalog, stale_catalog = _catalog()
        candidates = _lookup_by_composition(catalog, names)
        used_catalog = True
    if not candidates:
        raise SourceError('Correspondance stricte introuvable dans le catalogue interrogé : cela ne signifie PAS que la substance est absente de la BDPM. Vérifier le nom, la forme salifiée et la disponibilité du service.')
    # Produits autorisés en priorité. Le résultat est une spécialité de référence,
    # non un RCP universel qui s'appliquerait à toutes les formulations/doses.
    def priority(drug):
        st = norm(drug.get('statusAutorisation') or '')
        commercial = norm(drug.get('etatComercialisation') or '')
        parts = components(drug)
        return (int('active' not in st and 'valide' not in st),
                int('commercialis' not in commercial),
                int(not parts),
                str(drug.get('elementPharmaceutique') or ''))
    candidates.sort(key=priority)
    failures = []
    for drug in candidates[:8]:
        cis = str(drug['cis'])
        try:
            data = fetch_rcp_by_cis(cis)
            sections = data.get('sections') or []
            if not isinstance(sections, list) or not sections:
                raise SourceError('RCP vide')
            sections_out = {}
            for s in sections:
                if not isinstance(s, dict):
                    continue
                key = str(s.get('id') or '').strip()
                if key:
                    sections_out[key] = {'title': str(s.get('titre') or ''),
                                         'text': readable_markup(s.get('contenu') or '')}
            if not sections_out:
                raise SourceError('RCP sans rubrique utilisable')
            if not _verify_rcp_single_ingredient(sections_out, names, drug):
                raise SourceError('Correspondance principe actif non confirmée par composition/RCP')
            return {
                'source': data.get('source') or 'ANSM – Base de données publique des médicaments',
                'api': ('Page publique BDPM (extraction de secours)' if data.get('_source_officielle_secours') else 'API Médicaments FR (tiers, référencée sur data.gouv.fr)'),
                'date': data.get('miseAJour'),
                'cis': cis,
                'drug': drug.get('elementPharmaceutique'),
                'form': drug.get('formePharmaceutique'),
                'status': drug.get('statusAutorisation'),
                'sections': sections_out,
                'other_candidates': [{'cis':str(x['cis']), 'drug':x.get('elementPharmaceutique')} for x in candidates[:8]],
                'url': f'{SOURCE_URL}medicament/{cis}/extrait',
                'api_url': f'{ROOT}/{cis}/rcp',
                'note': 'RCP d’une spécialité précise : vérifier dose, forme, voie, indication et autres AMM. Pour les sels, correspondance du principe actif vérifiée sur la composition.' + (' Catalogue local/hors ligne : vérifier sa date d’import et l’état actualisé de la BDPM.' if stale_catalog else '') + (' RCP récupéré d’un cache ancien : vérifier sa version officielle.' if data.get('_cache_perime') else ''),
                'catalogue_mode': 'recherche dans le catalogue local (BDPM ou API tiers)' if used_catalog else 'recherche nominative (API tiers)',
                'catalogue_perime': stale_catalog,
                'rcp_cache_perime':bool(data.get('_cache_perime'))
            }
        except SourceError as exc:
            failures.append(str(exc))
    raise SourceError('Spécialité(s) trouvée(s), mais aucun RCP accessible (' + '; '.join(failures[:2])[:125] + ')')


def _choose_snippets(text: str, expressions: list[str], max_rows: int = 2, max_chars: int = 420) -> list[str]:
    """Courts extraits FR littéraux, jamais texte pharmacologique inventé."""
    rows = [r.strip() for r in str(text).splitlines() if len(r.strip()) >= 25]
    # On sépare au mieux les paragraphes, sans découper systématiquement sur
    # un point (risque de couper des doses 0.5 mg ou des décimales).
    regex = re.compile('|'.join(expressions), re.I)
    found = []
    for idx, row in enumerate(rows):
        match = regex.search(norm(row))
        if not match:
            continue
        if len(row) > max_chars:
            # Si le mot recherché arrive loin dans le paragraphe, garder sa zone.
            pos = min(len(row), match.start())
            start = max(0, pos - 65)
            row = ('…' if start else '') + row[start:start+max_chars].rstrip() + ('…' if start+max_chars < len(row) else '')
        if row not in found:
            found.append(row)
        if len(found) >= max_rows:
            break
    return found


PROFILE_RULES = {
    'grossesse': [('4.6',), [r'grossess', r'enceinte', r'embryo', r'foet', r'fetus', r'teratogen']],
    'allaitement': [('4.6',), [r'allait', r'lait maternel']],
    'hepatique': [('4.2','4.4','5.2'), [r'hepat', r'cirrhos', r'foie']],
    'renal': [('4.2','4.4','5.2'), [r'renal', r'rein', r'clairance de la creatinine']],
    'age': [('4.2','4.4','5.2'), [r'sujets? ages?',r'personnes? agees?',r'65 ans',r'75 ans',r'population agee']],
    'enfant': [('4.2','4.4','5.2'), [r'pediatr',r'enfant',r'adolescen',r'moins de \d+ ans']],
}


def profile_extract(rcp: dict) -> dict:
    """Extraits littéraux ciblés, avec code rubrique et spécialité de provenance."""
    sections = rcp.get('sections') or {}
    output = {}
    for key, (codes, keywords) in PROFILE_RULES.items():
        excerpts = []
        for code in codes:
            row = sections.get(code) or {}
            for excerpt in _choose_snippets(row.get('text') or '', keywords, max_rows=2):
                excerpts.append({'text':excerpt, 'section':code, 'title':row.get('title')})
            if len(excerpts) >= 2:
                break
        output[key] = excerpts[:2]
    return output


def safety_extract(rcp: dict) -> list[dict]:
    out = []
    for code, label in [('4.3','Contre-indications du RCP'),('4.4','Mises en garde du RCP')]:
        row = (rcp.get('sections') or {}).get(code)
        if row and row.get('text'):
            snippets = _choose_snippets(row['text'], [r'contre.indic', r'risque', r'grave', r'avert',r'prudence',r'surveillance',r'patient'], 2, 350)
            if not snippets:
                snippets = [row['text'][:350] + ('…' if len(row['text'])>350 else '')]
            out.append({'code':code, 'title':label, 'excerpts':snippets, 'source':'RCP français (BDPM/ANSM)', 'url':rcp.get('url')})
    return out


def cyp_mentions(rcp: dict) -> list[dict]:
    result = []
    for code in ('4.5','5.2'):
        section = (rcp.get('sections') or {}).get(code) or {}
        text = section.get('text') or ''
        snippets = _choose_snippets(text, [r'cyp\s*\d[a-z]?\d?',r'cytochrome\s*p?\s*450',r'enzym'], max_rows=5, max_chars=400)
        for snippet in snippets:
            enzymes = re.findall(r'\bCYP\s*(?:1A2|2C9|2C19|2D6|3A4|2B6|2C8|2E1|3A5)\b', snippet, re.I)
            if not enzymes and 'cytochrome' not in norm(snippet) and 'enzym' not in norm(snippet):
                continue
            result.append({'enzyme':', '.join(sorted({re.sub(r'\s+', '', x.upper()) for x in enzymes})) or 'Cytochromes (non précisés)',
                           'role':'Mention du RCP — rôle à vérifier dans le passage complet',
                           'evidence':'RCP français · rubrique '+code, 'detail':snippet,
                           'kind':'documentation', 'url':rcp.get('url')})
    return result[:8]
