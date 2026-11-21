"""Conservative parsing of explicitly categorized interaction entries in RCP 4.5.

Only a matching `+ Substance or class` under a named regulatory section
may be assigned a formal level. An arbitrary class mention elsewhere cannot.
"""
from __future__ import annotations
import re
from ddi_engine_v3 import clean, exact_in, CLASSES, normalized_substances

HEADINGS = (
    (r'^associations? contre[ -]?indiquees?(?:\b|\s)', 'contre_indication'),
    (r'^associations? deconseillees?(?:\b|\s)', 'deconseillee'),
    (r'^associations? faisant l objet de precautions? d emploi(?:\b|\s)', 'precaution'),
    (r'^associations? faisant l objet d une precaution d emploi(?:\b|\s)', 'precaution'),
    (r'^associations? a prendre en compte(?:\b|\s)', 'prise_en_compte'),
)


def recognized_category(line):
    t = clean(line)
    for pattern, level in HEADINGS:
        if re.match(pattern, t):
            return level
    return None



def _restore_rcp_lines(text):
    """Best-effort recover section and +entry breaks lost by HTML flattening.

    Conservative: a formal category AND a literal + heading are still required
    before classified_from_rcp can return any level. This is not a full RCP parser.
    """
    import html
    raw=html.unescape(str(text or ''))
    if len(raw)>100_000:
        raw=raw[:100_000]
    raw=re.sub(r'(?i)<br\s*/?>', '\n', raw)
    raw=re.sub(r'(?i)</(?:p|div|li|h[1-6])>', '\n', raw)
    raw=re.sub(r'<[^>]+>', ' ', raw)
    # Preserve genuine line breaks; restore headings when they were flattened.
    category=(r"associations?\s+(?:contre[ -]?indiqu[eé]es?"
              r"|d[eé]conseill[eé]es?"
              r"|faisant\s+l[’']objet\s+de\s+pr[eé]cautions?\s+d[’']emploi"
              r"|[àa]\s+prendre\s+en\s+compte)")
    raw=re.sub(r'(?i)(?<![\w])('+category+r')(?=\s|[+:]|$)', r'\n\1',raw)
    # A plus-prefixed heading is a specific RCP convention; avoid splitting A+B.
    raw=re.sub(r'(?m)[ \t]+\+[ \t]+(?=[A-Za-zÀ-ÿ])', '\n+ ', raw)
    return raw.splitlines()


def entries(text):
    """Yield only explicit category + intervention blocks, not generic prose."""
    level = None
    heading = None
    data = []
    for raw in _restore_rcp_lines(text):
        line=raw.strip()
        if not line:
            continue
        category=recognized_category(line)
        if category:
            if heading is not None and data and level:
                yield level, heading, ' '.join(data)
            elif heading is not None and level and len(clean(heading).split())>=8:
                yield level, heading, heading
            level=category;heading=None;data=[]
            continue
        # A RCP may contain unrelated sections between category blocks.
        # Only standalone plus-prefixed drug/class headings are accepted.
        if re.match(r'^\+\s+\S',line):
            if heading is not None and data and level:
                yield level,heading,' '.join(data)
            elif heading is not None and level and len(clean(heading).split())>=8:
                yield level,heading,heading
            heading=line[1:].strip();data=[]
        elif heading is not None:
            data.append(line)
    if heading is not None and data and level:
        yield level,heading,' '.join(data)
    elif heading is not None and level and len(clean(heading).split())>=8:
        yield level,heading,heading


def _heading_matches(header, target_aliases, target_classes):
    # Prefer a drug-specific entry, otherwise only a *validated* class dictionary.
    for sub in normalized_substances(target_aliases):
        if (len(sub)>=5 or sub in {'fer','zinc'}) and exact_in(header, sub):
            return 'substance : '+sub
    for cls in target_classes:
        spec=CLASSES.get(cls)
        if not spec:
            continue
        for label in spec['terms']:
            if len(clean(label))>=4 and exact_in(header,label):
                return 'classe : '+spec['label']
    return None


def classified_from_rcp(medicines, identities, documents):
    """Return matching RCP categorization, no interpolation of contraindications."""
    out=[]
    for from_idx,to_idx in ((0,1),(1,0)):
        rcp=documents[from_idx]
        if not rcp:
            continue
        text=(((rcp.get('sections') or {}).get('4.5') or {}).get('text') or '')
        if not text:
            continue
        # Do not infer class from a brand name without confirmed active ingredient;
        # recognize explicit canonical DCI names if the input itself is such a DCI.
        identity=identities[to_idx]
        if identity['mode']=='ambigue':
            continue
        aliases=identity.get('termes') or []
        classes=identity.get('classes') or set()
        for level,heading,detail in entries(text):
            found=_heading_matches(heading,aliases,classes)
            if not found:
                continue
            # Flattened RCP: a matched substance must be at the START of the +entry.
            if detail == heading:
                prefixes = [clean(x) for x in normalized_substances(aliases)]
                prefixes += [clean(term) for cls in classes for term in CLASSES.get(cls,{}).get('terms',())]
                h = clean(heading)
                if not any(h == v or h.startswith(v + ' ') for v in prefixes if v):
                    continue
            # A category heading plus a drug name and actual associated passage
            # is stronger evidence than an arbitrary mention in prose.
            if len(clean(detail))<15:
                continue
            out.append({'niveau':level,
                        'titre':'Association classée dans le RCP : '+heading[:140],
                        'detail':detail[:700],
                        'mecanisme':'Consulter les rubriques 4.4 et 4.5 et le contexte clinique.',
                        'preuve':'Classification explicite sous la catégorie « '+level.replace('_',' ')+' » du RCP de '+str(rcp.get('drug') or medicines[from_idx].nom),
                        'sources':[{'nom':'BDPM · RCP '+str(rcp.get('drug') or medicines[from_idx].nom),
                                    'url':rcp.get('url')}],
                        'mode_verification':('Texte RCP aplati, segmentation heuristique : CONFIRMER dans le RCP officiel' if detail == heading else 'Sous-rubrique 4.5 structurée ; vérifier la version officielle et la voie'),
                        'entree_source':heading, 'correspondance':found})
    priority={'contre_indication':0,'deconseillee':1,'precaution':2,'prise_en_compte':3}
    return min(out,key=lambda x:priority[x['niveau']]) if out else None
