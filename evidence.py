"""Citable, conservative ingestion of public *labelling* evidence.

A number in a paper is NOT automatically a metabolite yield. Extraction requires
an explicitly named metabolite AND a percent of *administered dose* and a
recovery context; measurements in plasma, urine concentration, or incidence are
never turned into dose fractions.
"""
from __future__ import annotations
from dataclasses import dataclass
from html import unescape
from urllib.parse import quote
import re
import requests
import xml.etree.ElementTree as ET

DM='https://dailymed.nlm.nih.gov/dailymed/services/v2'
EPMC='https://www.ebi.ac.uk/europepmc/webservices/rest/search'
DEFAULT_TIMEOUT=7

# Specific aliases only to match a product whose structural identity is checked
# by the transformation-rule engine. Names alone must not imply an amount.
PARENT_ALIASES={
 'paracétamol':['acetaminophen','paracetamol'],
 'acide acétylsalicylique':['aspirin','acetylsalicylic acid'],
 'ibuprofène':['ibuprofen'],
 'finastéride':['finasteride'],
 'caféine':['caffeine'],
}

FAMILIES={
 'grossesse':('pregnancy', '8.1 pregnancy', 'use in specific populations, pregnancy'),
 'allaitement':('lactation','nursing mothers','8.2 lactation'),
 'hepatique':('hepatic impairment','liver impairment','hepatic disease'),
 'renal':('renal impairment','kidney impairment','renal insufficiency'),
 'age':('pediatric use','geriatric use','8.4 pediatric','8.5 geriatric'),
 'interactions':('drug interactions','7 drug interactions'),
 'pharmacocinetique':('clinical pharmacology','pharmacokinetics','metabolism','excretion'),
}


def safe_get_json(url,params=None,timeout=DEFAULT_TIMEOUT):
    try:
        r=requests.get(url,params=params,timeout=timeout,headers={'Accept':'application/json','User-Agent':'MetaSafe/4.0 (academic prototype)'})
        r.raise_for_status()
        return r.json()
    except (requests.RequestException,ValueError):return None


def safe_get_text(url,params=None,timeout=DEFAULT_TIMEOUT):
    try:
        r=requests.get(url,params=params,timeout=timeout,headers={'Accept':'application/xml','User-Agent':'MetaSafe/4.0 (academic prototype)'})
        r.raise_for_status()
        return r.text[:1_000_000]
    except requests.RequestException:return None


def _clean(s):
    return re.sub(r'\s+',' ',unescape(re.sub('<[^>]*>',' ',str(s or '')))).strip()


def _extract_section_tree(root):
    """Extract full titled SPL sections without concatenating unrelated subsections."""
    ns={'v':'urn:hl7-org:v3'}
    found={}
    for sec in root.findall('.//v:section',ns):
        title=sec.find('./v:title',ns)
        body=sec.find('./v:text',ns)
        if title is None or body is None:continue
        title_text=_clean(' '.join(title.itertext()))
        text=_clean(' '.join(body.itertext()))
        if not title_text or not text:continue
        if title_text not in found or len(text)>len(found[title_text]):
            found[title_text]=text[:9000]
    return found


def dailymed(name, fetch_json=safe_get_json, fetch_text=safe_get_text):
    """DailyMed v2 labels; evidence is tagged US label not French RCP."""
    j=fetch_json(DM+'/spls.json',{'drug_name':name,'name_type':'generic','pagesize':8})
    items=(j or {}).get('data',[]) or (j or {}).get('spls',[]) or []
    if isinstance(items,dict):items=items.get('spl',[]) or []
    if isinstance(items,dict):items=[items]
    if not isinstance(items,list):items=[]
    # Prefer a single-ingredient-looking label; title check is heuristic, not legal identity proof.
    name_n=name.casefold()
    options=[x for x in items if isinstance(x,dict) and x.get('setid')]
    options.sort(key=lambda x:(not str(x.get('title','')).casefold().startswith(name_n),len(str(x.get('title','')))))
    best=None
    best_quality=-1
    for item in options[:5]:
        title_value=str(item.get('title','')).upper()
        # Strongly prefer a single-ingredient product; combination labels can
        # contain percentages for another ingredient and must not be mapped.
        if ' AND ' in title_value or ' + ' in title_value or '/' in title_value.split('[')[0]:
            continue
        setid=str(item['setid'])
        xml=fetch_text(f'{DM}/spls/{quote(setid,safe="")}.xml')
        if not xml:continue
        try:root=ET.fromstring(xml)
        except ET.ParseError:continue
        sections=_extract_section_tree(root)
        if not sections:continue
        headings=' '.join(sections.keys()).lower()
        quality=(8*int('pharmacokinetic' in headings) +
                 5*int('clinical pharmacology' in headings) +
                 3*int('pregnancy' in headings) +
                 3*int('renal impairment' in headings) +
                 3*int('hepatic impairment' in headings) +
                 2*int('pediatric use' in headings) +
                 min(5,len(sections)//5))
        if quality>best_quality:
            best_quality=quality
            url=f'https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={setid}'
            best={'source':'DailyMed (étiquetage américain)', 'url':url,
                'setid':setid,'title':item.get('title') or '', 'sections':sections,
                'verification':'Correspondance sur nom générique ; contrôler spécialité, formulation et version avant usage.'}
    return best


def europe_pmc(name, fetch_json=safe_get_json):
    """Bibliographic *leads* only: an abstract is not a clinical mass balance study."""
    query=f'("{name}") AND (metabolite OR metabolism OR pharmacokinetics)'
    result=fetch_json(EPMC,{'query':query,'format':'json','pageSize':4,'resultType':'lite'})
    out=[]
    for p in ((result or {}).get('resultList') or {}).get('result',[])[:4]:
        if not p.get('title'):continue
        pmid=p.get('pmid')
        link=f'https://europepmc.org/article/MED/{pmid}' if pmid else ('https://europepmc.org/search?query='+quote(query))
        out.append({'titre':p.get('title'),'annee':p.get('pubYear'),'url':link,
                    'source':'Europe PMC','nature':'référence bibliographique, quantité NON extraite'})
    return out


def source_texts(fda=None,daily=None):
    """Segments identified by source, with raw excerpt links, no claim of completeness."""
    texts=[]
    if fda and fda.get('label'):
        l=fda['label']
        base='https://open.fda.gov/apis/drug/label/'
        for k in ('pharmacokinetics','clinical_pharmacology','metabolism','excretion','pregnancy','lactation','nursing','pediatric','geriatric','renal_impairment','hepatic_impairment','contraindications','drug_interactions','warnings_and_cautions'):
            val=l.get(k)
            if val and isinstance(val,str):texts.append({'source':'FDA · notice américaine','url':base,'rubrique':k,'text':val[:12000]})
    if daily:
        for title,body in daily.get('sections',{}).items():
            texts.append({'source':daily['source'],'url':daily['url'],'rubrique':title,'text':body[:12000]})
    return texts


def patient_profiles(texts):
    out={}
    for profile,terms in FAMILIES.items():
        if profile in ('interactions','pharmacocinetique'):continue
        result=[]
        for item in texts:
            heading=item['rubrique'].lower()
            if any(term in heading for term in terms):
                result.append({'texte':item['text'][:680],'source':item['source'],'url':item['url'],'rubrique':item['rubrique'],
                               'certitude':'rubrique de notice retrouvée; niveau de risque NON déduit automatiquement'})
            # US FDA can put special populations only in combined warning sections.
        out[profile]={'niveau':'non évalué automatiquement',
                      'detail':result[0]['texte'] if result else 'Aucune rubrique directement correspondante dans les notices récupérées.',
                      'preuves':result[:2],'couverture':'notice retrouvée' if result else 'non documenté ici'}
    return out


def pk_evidence(texts):
    mapping={'absorption':('absorption','bioavailability'),
             'distribution':('distribution','protein binding'),
             'metabolisme':('metabolism','metabolites','biotransformation'),
             'elimination':('elimination','excretion','half-life','clearance')}
    result={}
    for category,terms in mapping.items():
        chunks=[]
        for item in texts:
            heading=item['rubrique'].lower()
            body=item['text']
            # preference for matching the section, otherwise explicit topic sentence with keyword
            sentences=re.split(r'(?<=[.?!])\s+(?=[A-Z0-9])',body)
            matches=[s for s in sentences if any(w in s.lower() for w in terms)]
            if matches and (any(w in heading for w in terms) or 'pharmacokinetic' in heading or 'clinical pharmacology' in heading):
                chunks.append({'texte':' '.join(matches[:2])[:550],'source':item['source'],'url':item['url'],'rubrique':item['rubrique']})
        result[category]=chunks[:2]
    return result


# Percent given is a percentage of ADMINISTERED DOSE recovered as metabolite.
# A value describing urinary/plasma concentration or percentage of total metabolites must NOT match.
AMOUNT_PATTERNS=(
 re.compile(r'(?P<pct>\d{1,2}(?:[.,]\d+)?)\s*%\s+of\s+(?:the\s+)?(?:administered\s+)?dose\s+(?:was|is|were|are)?\s*(?:recovered|excreted|eliminated)\s+(?:in\s+(?:the\s+)?(?:urine|feces|faeces)\s+)?as\s+(?P<met>[a-z0-9αβ\-\s]{3,65}?)(?:[.,;]|$)',re.I),
 re.compile(r'(?P<pct>\d{1,2}(?:[.,]\d+)?)\s*%\s+of\s+(?:the\s+)?dose\s+(?:is|was|were|are)?\s*(?:excreted|recovered)\s+as\s+(?P<met>[a-z0-9αβ\-\s]{3,65}?)(?:[.,;]|$)',re.I),
 re.compile(r'(?P<met>[a-z0-9αβ\-\s]{3,65}?)\s+accounted\s+for\s+(?P<pct>\d{1,2}(?:[.,]\d+)?)\s*%\s+of\s+(?:the\s+)?administered\s+dose(?:[.,;]|$)',re.I),
)

# No blind mapping of predicted structures to English metabolite labels. Allow only
# exact rule + known parent mappings; works for a few common examples, not universal.
KNOWN_METABOLITES={
 'paracétamol':{
  'glucuronidation':('acetaminophen glucuronide','paracetamol glucuronide','glucuronide conjugate'),
  'sulfation':('acetaminophen sulfate','paracetamol sulfate','sulfate conjugate'),
  'reference_napqi':('n-acetyl-p-benzoquinone imine','napqi'),
 },
}


def _match_met(met_text,known):
    normalized=re.sub(r'\s+',' ',met_text.lower().strip(' \n\t,.;:'))
    return any(re.search(r'(?<![a-z])'+re.escape(k)+r'(?![a-z])',normalized) for k in known)


def extract_recovery(texts, parent_name, metabolites):
    """Conservative automatic extraction from accessible labelling text.

    Rejects ranges, 'up to', percentages of plasma, and claims without a precise
    denominator. Returns no fractions if labelling unavailable.
    """
    whitelist=KNOWN_METABOLITES.get(parent_name.casefold(),{})
    eligible={p['rule']:p for p in metabolites if p.get('generation')==1 and p.get('rule') in whitelist}
    evidence=[]
    for item in texts:
        # Only US label sections, never bibliographic title or free-form LLM content.
        for sentence in re.split(r'(?<=[.!?])\s+(?=[A-Z0-9])',item['text']):
            if len(sentence)>600:continue
            for pattern in AMOUNT_PATTERNS:
                for match in pattern.finditer(sentence):
                    pct=float(match.group('pct').replace(',','.'))
                    if not 0<pct<=100:continue
                    met_label=match.group('met').strip()
                    if re.search(r'\b(?:up to|approximately|about|around|greater than|less than|range|of plasma|of urinary metabolites)\b',sentence,re.I):
                        # Exact fraction only. Ranges and approximate values must not produce exact mg.
                        continue
                    for rule,p in eligible.items():
                        if _match_met(met_label,whitelist[rule]):
                            # Keep the raw text for reproducibility and human auditing.
                            evidence.append({'smiles':p['smiles'],'nom':p.get('nom'),
                                'rule':rule,'pct_dose_recuperee':pct,
                                'fraction_dose':round(pct/100,5),'milieu':'récupération (selon notice)',
                                'type':'fraction dose récupérée sous forme de métabolite',
                                'preuve':sentence.strip()[:450], 'source':item['source'],
                                'url':item['url'],'rubrique':item['rubrique'],
                                'contexte':'étiquetage; voie/dose/population à revérifier',
                                'base_molaire_confirmee':bool(re.search(r'\b(?:molar basis|molar equivalent|mole basis)\b',sentence,re.I)),
                                'fiabilite':'EXTRACTION AUTO À VÉRIFIER · non équivalente à une probabilité de formation'} )
    # Ambiguity: repeated different fractions for one metabolite / label context -> withhold conversion.
    dedup={}
    for x in evidence:
        dedup.setdefault(x['smiles'],[]).append(x)
    outcome=[]
    for sm,vals in dedup.items():
        values={v['pct_dose_recuperee'] for v in vals}
        if len(values)==1:outcome.append(vals[0])
        else:
            outcome.extend({**v,'conflit':True,'fiabilite':'VALEURS CONTRADICTOIRES · pas de calcul'} for v in vals)
    return outcome


def recovered_mass(parent_smiles, metabolites, dose_mg, evidence, molmass):
    """Molar-recovery mass balance, not *amount formed* nor bioavailability."""
    if dose_mg is None:return []
    if not 0<float(dose_mg)<=1_000_000:raise ValueError('La dose doit être positive et inférieure à 1 000 000 mg.')
    parent_mw=molmass(parent_smiles)
    result=[]
    for x in evidence:
        if x.get('conflit'):continue
        # Fraction interpreted as molar dose only; conversion withheld if literature doesn't define basis.
        # Under usual radiolabel mass-balance reports, percent dose recovered is molar-equivalent.
        # There is insufficient metadata to ALWAYS know the reporting basis: default refuse mg.
        quantified=x.get('base_molaire_confirmee',False)
        metabolite_mass=(round(float(dose_mg)*x['fraction_dose']*molmass(x['smiles'])/parent_mw,5) if quantified else None)
        result.append({**x,'dose_mg':float(dose_mg),'quantite_mg':metabolite_mass,
            'motif_non_conversion':None if quantified else 'Base molaire vs massique non précisée dans l’extrait : masse du métabolite non calculée.',
            'fraction_equivalent_parent_mg':round(float(dose_mg)*x['fraction_dose'],4),
            'nature':('masse théorique récupérée (base molaire explicite ; pas quantité formée)' if quantified else
                      'équivalent-dose du parent récupéré ; NON masse de métabolite')})
    return result


def quantitative_clues(texts):
    """Surface potentially useful label passages without treating numbers as yields."""
    clues=[]
    for item in texts:
        heading=item.get('rubrique','').lower()
        if not any(k in heading for k in ('metaboli','excret','pharmacokinetic','clinical pharmacology','urinar','mass balance')):
            continue
        for sent in re.split(r'(?<=[.!?])\s+(?=[A-Z0-9])',item['text']):
            if (re.search(r'\d+(?:[.,]\d+)?\s*%',sent)
                and any(k in sent.lower() for k in ('metaboli','glucuroni','sulfate','urine','excret','recover','dose'))):
                clues.append({'extrait':sent.strip()[:450],
                              'source':item['source'],'url':item['url'],'rubrique':item['rubrique'],
                              'etat':'Pourcentage contextuel à vérifier ; non attribué à un métabolite.'})
    return clues[:8]


def trial_metabolic_outcomes(studies):
    """Human-readable reported trial outcomes; never convert these to formation probabilities.

    Receives raw ClinicalTrials.gov v2 study results, not clinical intervention names.
    """
    rows=[]
    for study in studies or []:
        protocol=study.get('protocolSection',{})
        nct=protocol.get('identificationModule',{}).get('nctId')
        out=study.get('resultsSection',{}).get('outcomeMeasuresModule',{}).get('outcomeMeasures',[])
        for outcome in out or []:
            title=_clean(outcome.get('title'))
            desc=_clean(outcome.get('description'))
            units=_clean(outcome.get('unitOfMeasure'))
            if not any(k in (title+' '+desc).lower() for k in ('metabolite','metabolic recovery','urinary recovery','mass balance')):
                continue
            points=[]
            for klass in outcome.get('classes',[]) or []:
                for category in klass.get('categories',[]) or []:
                    for m in category.get('measurements',[]) or []:
                        points.append({'groupe':m.get('groupId'),
                                       'valeur_rapportee':m.get('value'),
                                       'variabilite':m.get('spread')})
            if not points:continue
            rows.append({'nct':nct,'titre':title,'description':desc[:420],
                         'unite':units,'mesures':points[:8],
                         'source':'ClinicalTrials.gov · résultats déposés',
                         'url':f'https://clinicaltrials.gov/study/{nct}' if nct else 'https://clinicaltrials.gov/',
                         'nature':'résultat clinique descriptif — pas de conversion vers une fraction de formation; groupe et contexte à vérifier'})
    return rows[:8]
