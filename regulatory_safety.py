"""RCP/FDA documentary screening, not a validated clinical decision engine.

Never converts in-silico scores into confirmed ADRs or automatically treats an
adverse event as a contraindication. One authorized product/label at a time.
"""
from __future__ import annotations
import re
import unicodedata


def plain(text):
    val = unicodedata.normalize('NFKD', str(text or ''))
    return ''.join(c for c in val if not unicodedata.combining(c)).casefold()

# Deliberately small, explicit severe risk lexicon. Each trigger is evidence
# screening, not a claim about incidence or patient-specific contraindication.
RISKS = [
    ('idees-suicidaires','Idées suicidaires — signal psychiatrique grave', r'(?:id[ée]es?|pens[ée]es?|comportements?)\s+suicidaires?|suicidal\s+(?:ideation|thoughts|behaviou?r)|suicidality'),
    ('rhabdomyolyse', 'Rhabdomyolyse / atteinte musculaire grave', r'rhabdomyoly\w*'),
    ('myopathie-necrosante', 'Myopathie nécrosante auto-immune', r'myopathies?\s+n[eé]crosantes?|immune.mediated necrotizing myopathy'),
    ('stevens-johnson', 'Syndrome de Stevens-Johnson', r'stevens.johnson'),
    ('lyell', 'Nécrolyse épidermique toxique', r'lyell|n[eé]crolyse\s+[eé]pidermique\s+toxique|toxic epidermal necrolysis'),
    ('torsades', 'Trouble du rythme potentiellement grave', r'torsades?\s+de\s+pointes'),
    ('anaphylaxie', 'Anaphylaxie', r'anaphylax\w*'),
    ('agranulocytose', 'Agranulocytose', r'agranulocytos\w*'),
    ('aplasie', 'Aplasie médullaire', r'aplasie\s+m[eé]dullaire'),
    ('hemorragie', 'Hémorragie intracrânienne', r'h[eé]morragie\s+(?:intra.cr[aâ]nienne|c[eé]r[eé]brale)'),
    ('hepatique', 'Atteinte hépatique grave', r'h[eé]patite\s+fulminante|insuffisance\s+h[eé]patique\s+(?:aigu[eë]|fulminante)'),
    ('pancreatite', 'Pancréatite aiguë', r'pancr[eé]atite\s+aigu[eë]'),
]


def context(text, start, end, limit=390):
    """Short verbatim source span containing the matched trigger."""
    a = max(0, start - 150)
    b = min(len(text), end + 230)
    left = text.rfind('\n', a, start)
    if left >= 0 and start-left < 160:
        a = left + 1
    right = text.find('\n', end, b)
    if right >= 0 and right-end < 240:
        b = right
    out = re.sub(r'\s+', ' ', text[a:b]).strip()
    if len(out) > limit:
        # Keep the trigger in view; no false claim that this is a complete quote.
        anchor = max(0, start-a)
        first = max(0, anchor - 105)
        out = ('…' if first else '') + out[first:first+limit-2] + '…'
    elif a or b<len(text):
        out = ('…' if a else '') + out + ('…' if b<len(text) else '')
    return out


def extract_rcp(rcp):
    sections = rcp.get('sections') or {}
    out = []
    # A true contraindication is established ONLY by the 4.3 section, without
    # converting findings in 4.4/4.8 into blanket contraindications.
    ci = (sections.get('4.3') or {}).get('text') or ''
    if ci.strip():
        out.append(dict(id='ci', categorie='contre_indications', niveau='contre_indication_documentee',
            titre='Contre-indications formelles de cette spécialité',
            resume='Consulter les situations explicitement énumérées à la rubrique 4.3 du RCP.',
            extrait=re.sub(r'\s+', ' ',ci).strip()[:1900],
            rubrique='4.3', source='RCP français · BDPM', url=rcp.get('url')))
    for code in ('4.4','4.8','4.5'):
        text = (sections.get(code) or {}).get('text') or ''
        if not text:
            continue
        for key, label, regex in RISKS:
            match = re.search(regex,text,re.IGNORECASE)
            if not match:
                continue
            # If an explicit negative example precedes the term, do not flag it.
            nearby = plain(text[max(0,match.start()-60):match.start()])
            if re.search(r'(?:aucun cas|no cases|sans risque de)\s*$',nearby):
                continue
            out.append(dict(id=f'{key}:{code}', categorie='effet_grave_documente', niveau='vigilance_majeure',
                titre=label, resume=('Effet grave décrit dans les mises en garde du RCP.' if code=='4.4' else
                         'Effet grave cité dans les effets indésirables du RCP.' if code=='4.8' else
                         'Risque grave signalé dans les interactions du RCP.'),
                extrait=context(text,match.start(),match.end()), rubrique=code,
                source='RCP français · BDPM',url=rcp.get('url')))
    # Important interaction involving a drug; don't call a 4.4 or 4.5
    # recommendation an absolute 4.3 contraindication.
    for code in ('4.4','4.5'):
        text=(sections.get(code) or {}).get('text') or ''
        if not text:
            continue
        for match in re.finditer(r'acide\s+fusidique',text,re.I):
            near=plain(text[max(0,match.start()-260):min(len(text),match.end()+260)])
            if not ('rhabdomyol' in near or 'myopathie' in near or 'ne doit pas' in near or 'interrompu' in near):
                continue
            out.append(dict(id=f'fusidique:{code}', categorie='interaction_a_risque',niveau='interaction_a_verifier',
                titre='Acide fusidique systémique : risque musculaire majoré',
                resume='Association à éviter selon les modalités précises indiquées dans le RCP ; ne pas la transformer automatiquement en contre-indication universelle.',
                extrait=context(text,match.start(),match.end()), rubrique=code,
                source='RCP français · BDPM',url=rcp.get('url')))
            break
    seen=set()
    unique=[]
    for a in out:
        if a['id'] in seen:continue
        seen.add(a['id']);unique.append(a)
    # Show 4.3 first, then 4.4 (mises en garde), then others.
    return unique[:22]


def extract_fda(label, url):
    """Fallback for an exactly verified generic-name US label only."""
    out=[]
    for field,title,niveau in [('boxed_warning','Avertissement encadré FDA','vigilance_majeure'),
                                ('contraindications','Contre-indications dans la notice américaine','contre_indication_documentee')]:
        content=(label or {}).get(field) or ''
        if content:
            out.append(dict(id='fda:'+field,categorie='notice_fda',niveau=niveau,
                titre=title,resume='Étiquetage américain : vérifier la spécialité et les conditions précises.',
                extrait=content[:900],rubrique=field,source='FDA · étiquetage américain',url=url))
    text=(label or {}).get('warnings_and_cautions') or ''
    for key, title, regex in RISKS:
        match=re.search(regex,text,re.I)
        if match:
            out.append(dict(id='fda:'+key,categorie='effet_grave_documente',niveau='vigilance_majeure',
                titre=title,resume='Risque évoqué dans les avertissements de la notice américaine (texte original en anglais).',
                extrait=context(text,match.start(),match.end()),rubrique='warnings_and_cautions',
                source='FDA · étiquetage américain',url=url))
    return out[:16]
