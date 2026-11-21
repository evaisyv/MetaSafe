"""Revue documentaire RCP : une extraction traçable, non exhaustive.

Ne conclut jamais à l'innocuité, ne classe pas une mention comme effet imputable,
ni ne convertit des textes de notices en recommandation patient individuelle.
"""
from __future__ import annotations

import re
import unicodedata

SECTION_NAMES = {
    '4.2': 'Posologie et modes d’administration',
    '4.3': 'Contre-indications',
    '4.4': 'Mises en garde spéciales et précautions d’emploi',
    '4.5': 'Interactions médicamenteuses',
    '4.6': 'Fertilité, grossesse et allaitement',
    '4.8': 'Effets indésirables',
    '5.2': 'Propriétés pharmacocinétiques',
}
REVIEW_ORDER = ('4.3', '4.4', '4.8', '4.5', '4.6', '4.2', '5.2')
# Termes de repérage seulement. Le logiciel renvoie le contexte brut ; aucune
# imputation, gradation réglementaire ou fréquence n'est inférée de leur présence.
HIGHLIGHT = re.compile(
    r'(?:suicid|convulsi|syndrome s[ée]rotoninergique|syndrome malin des neuroleptiques|'
    r'QTc?|torsades?|rhabdomyol|myopathie|anaphylax|hypersensibilit[ée]|'
    r'Stevens.Johnson|Lyell|n[ée]crolyse|DRESS|pancr[ée]atit|'
    r'insuffisance (?:r[ée]nale|h[ée]patique|respiratoire)|'
    r'h[ée]morragie|thrombop[ée]nie|agranulocyt|aplasie|neutrop[ée]nie|'
    r'thromboembol|[ée]v[èe]nement cardiovasculaire|bradycardie|'
    r'pneumopathie interstitielle|fibrose pulmonaire|'
    r'd[ée]press|id[ée]es? noires|troubles? de l.humeur|'
    r'hypoglyc[ée]mie|acidose lactique)', re.I
)

# Catégories supplémentaires absentes du petit lexique initial : toujours
# présentées comme « mention relevée » à vérifier, jamais ADR confirmé.
EXTRA_PATTERNS = (
    ('serotoninergique', 'Syndrome sérotoninergique', r'syndrome\s+s[ée]rotoninergique'),
    ('convulsions', 'Convulsions', r'convulsions?|crises?\s+[ée]pileptiques?'),
    ('allongement-qt', 'Allongement QT / troubles du rythme', r'allongement\s+(?:de\s+l[’\']?intervalle\s+)?QTc?'),
    ('dress', 'DRESS / réaction d’hypersensibilité', r'\bDRESS\b|drug reaction with eosinophilia'),
    ('hemorragie-digestive', 'Hémorragie digestive', r'h[ée]morragies?\s+(?:gastro.?intestinales?|digestives?)'),
    ('pneumopathie', 'Atteinte pulmonaire interstitielle', r'pneumopathie\s+interstitielle|fibrose\s+pulmonaire'),
    ('acidose-lactique', 'Acidose lactique', r'acidose\s+lactique'),
    ('renal-aigue', 'Insuffisance rénale aiguë', r'insuffisance\s+r[ée]nale\s+aigu[ëe]'),
    ('depression', 'Dépression / modifications de l’humeur', r'd[ée]pression|humeur\s+d[ée]pressive'),
    ('neutropenie', 'Neutropénie / atteinte hématologique', r'neutrop[ée]nie'),
    ('thrombopenie', 'Thrombopénie', r'thrombop[ée]nie'),
    ('hypoglycemie', 'Hypoglycémie', r'hypoglyc[ée]mie'),
)
NEGATIONS = re.compile(r'(?:aucun(?:e)?\s+(?:cas\s+de|risque\s+de|association)|absence\s+de|'
                       r'non\s+(?:observ[ée]|associ[ée]|rapport[ée]|d[ée]crit)|'
                       r'no\s+cases|not\s+associated\s+with)\s*$', re.I)


def _flat(text):
    return re.sub(r'\s+', ' ', str(text or '')).strip()


def _context(text, match, left=130, right=240, maximum=520):
    source=str(text or '')
    start=max(0, match.start()-left)
    end=min(len(source),match.end()+right)
    excerpt=_flat(source[start:end])
    return ('…' if start else '') + excerpt[:maximum] + ('…' if end < len(source) or len(excerpt) > maximum else '')


def _paragraphs(text):
    return [p.strip() for p in str(text or '').splitlines() if p.strip()]


def _excerpts(text, count=4):
    """Extraits prioritaires sous une longueur maximale ; une revue du RCP est nécessaire."""
    paragraphs=_paragraphs(text)
    scored=[]
    for idx, para in enumerate(paragraphs):
        norm=unicodedata.normalize('NFKD',para).casefold()
        norm=''.join(c for c in norm if not unicodedata.combining(c))
        hits=sum(bool(re.search(pat,norm,re.I)) for pat in [
            'contre.indic','mise en garde','risque','grave','interromp','arreter',
            'grossess','allait','surveill','dose','insuffisance','interaction',
            'suicid','convuls','hemorrag','rhabdomyol',
        ])
        hits+=4 if HIGHLIGHT.search(para) else 0
        scored.append((hits,idx,para))
    ranked=sorted(scored,key=lambda x:(-x[0],x[1]))
    indexes=sorted(i for _,i,_ in ranked[:count])
    out=[]
    for i in indexes:
        para=paragraphs[i]
        # Long strings can hide an important warning: show the first triggering span.
        target=HIGHLIGHT.search(para)
        if len(para)>690:
            if target:
                start=max(0,target.start()-120)
                para=('…' if start else '')+para[start:start+660]+('…' if start+660<len(para) else '')
            else:
                para=para[:660]+'…'
        out.append(para)
    return out


def review_rcp(rcp:dict)->dict:
    """Etat de chaque rubrique : distinction entre absente et présente mais non exhaustive."""
    sections=rcp.get('sections') or {}
    rows=[]
    for code in REVIEW_ORDER:
        section=sections.get(code) or {}
        text=str(section.get('text') or '')
        available=bool(text.strip())
        rows.append({
            'code':code, 'titre':SECTION_NAMES[code],
            'statut':'presente' if available else 'absente',
            'longueur_source':len(text),
            'extraits':_excerpts(text) if available else [],
            'extraits_partiels':bool(available and (len(text)>sum(len(x) for x in _excerpts(text)))),
        })
    missing=[r['code'] for r in rows if r['statut']=='absente']
    return {
        'rubriques':rows, 'rubriques_manquantes':missing,
        'integralite_verifiee':False,
        'nature':'Prévisualisation automatique de rubriques d’un RCP de spécialité, non relecture clinique exhaustive.',
        'specialite':rcp.get('drug'), 'cis':rcp.get('cis'),
        'source_date':rcp.get('date'), 'cache_perime':bool(rcp.get('rcp_cache_perime')),
        'catalogue_perime_ou_local':bool(rcp.get('catalogue_perime')),
        'url':rcp.get('url'),
    }


def additional_findings(rcp:dict, prior:list[dict]|None=None)->list[dict]:
    """Signale d'autres mentions cliniquement pertinentes sans leur attribuer de causalité."""
    sections=rcp.get('sections') or {}
    out=[]
    pre_existing=[str(r.get('titre') or '').casefold() for r in (prior or [])]
    for code in ('4.4','4.8','4.5'):
        text=(sections.get(code) or {}).get('text') or ''
        for key,label,pattern in EXTRA_PATTERNS:
            match=re.search(pattern,text,re.I)
            if not match:continue
            near=text[max(0,match.start()-68):match.start()]
            if NEGATIONS.search(near):continue
            # The existing risk detector takes precedence for the same subject.
            if any(label.casefold() in x or key in x for x in pre_existing):continue
            out.append({
                'id':f'reperage:{key}:{code}',
                'categorie':'mention_documentaire_a_verifier',
                'niveau':'mention_a_verifier',
                'titre':label+' — mention à vérifier',
                'resume':'Terme relevé automatiquement dans le document, sans conclusion sur la causalité ou la fréquence.',
                'extrait':_context(text,match), 'rubrique':code,
                'source':'RCP français · BDPM (API tierce)', 'url':rcp.get('url'),
            })
    return out[:24]

# Étend le repérage des profils aux contre-indications 4.3, souvent oubliées
# par l'extraction historique. Nous affichons des EXTRAITS, pas une indication
# patient individualisée ni la preuve qu'un profil est autorisé.
PROFILE_REVIEW = {
    'grossesse': (('4.3','4.6','4.4'),r'grossess|enceinte|embry|f[œo]tus|f[œo]tal|t[ée]ratog'),
    'allaitement': (('4.3','4.6','4.4'),r'allait|lait\s+maternel'),
    'renal': (('4.3','4.2','4.4','5.2'),r'r[ée]nal|reins?\b|clairance\s+(?:de\s+la\s+)?cr[ée]atinine|DFG|dialys'),
    'hepatique': (('4.3','4.2','4.4','5.2'),r'h[ée]pati|cirrhos|insuffisance\s+du\s+foie'),
    'age': (('4.3','4.2','4.4','5.2'),r'sujets?\s+[âa]g[ée]s?|personnes?\s+[âa]g[ée]es?|65\s+ans|75\s+ans|g[ée]riatri'),
    'enfant': (('4.3','4.2','4.4','5.2'),r'p[ée]diatri|enfant|adolescen|moins\s+de\s+\d+\s+ans'),
}


def enhance_profiles(rcp:dict, previous:dict|None)->dict:
    """Ajoute les mentions de 4.3 / autres rubriques pertinentes au profil existant."""
    sections=rcp.get('sections') or {}
    output={key:list(value or []) for key,value in (previous or {}).items()}
    for key,(codes,regex) in PROFILE_REVIEW.items():
        existing=output.get(key,[])
        fresh=[]
        seen=set()
        for code in codes:
            section=sections.get(code) or {}
            content=str(section.get('text') or '')
            if not content:continue
            excerpts=[]
            for paragraph in _paragraphs(content):
                match=re.search(regex,paragraph,re.I)
                if not match:continue
                if len(paragraph)>510:
                    excerpt=_context(paragraph,match,left=100,right=310,maximum=490)
                else:excerpt=paragraph
                excerpts.append(excerpt)
                if len(excerpts)>=2:break
            for excerpt in excerpts:
                signature=_flat(excerpt).casefold()
                if signature in seen:continue
                seen.add(signature)
                fresh.append({'text':excerpt,'section':code,'title':section.get('title') or SECTION_NAMES.get(code,'')})
            if len(fresh)>=4:break
        # Priorité aux rubriques 4.3 et 4.6, puis aux autres. Évite les doublons
        # exacts du module historique ; ne conserve pas toutes les pages du RCP.
        for item in existing:
            if len(fresh)>=4:break
            signature=_flat(item.get('text')).casefold()
            if signature not in seen:
                fresh.append(item);seen.add(signature)
        output[key]=fresh[:4]
    return output
