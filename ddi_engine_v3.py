"""Moteur documentaire d'interactions : identification et mentions de classe.

Ne transforme JAMAIS une co-mention textuelle en classification clinique.
Pas de règle de sécurité fondée sur des similarités chimiques ou un CYP prédit.
"""
from __future__ import annotations
import re
import unicodedata
from dataclasses import dataclass


def clean(value):
    text=unicodedata.normalize('NFKD',str(value or '').casefold())
    text=''.join(c for c in text if not unicodedata.combining(c))
    return re.sub(r'\s+',' ',re.sub(r'[^a-z0-9 ]',' ',text)).strip()


def exact_in(text, term):
    key=clean(term)
    return bool(key and re.search(r'(?<![a-z0-9])'+re.escape(key)+r'(?![a-z0-9])',clean(text)))


# Liste d'identification volontairement limitée et EXPLICITE. Ce ne sont pas
# des règles d'interaction ; elles servent à repérer un libellé de classe
# littéralement présent dans une rubrique 4.5 source.
CLASSES={
    'isrs': {
        'label':'ISRS',
        'members':('fluoxetine','fluoxetine chlorhydrate','fluoxétine','sertraline','paroxetine',
                   'paroxétine','citalopram','escitalopram','fluvoxamine'),
        'terms':('isrs','inhibiteurs selectifs de la recapture de la serotonine',
                 'inhibiteur selectif de la recapture de la serotonine',
                 'selective serotonin reuptake inhibitors')},
    'irsna': {
        'label':'IRSN', 'members':('venlafaxine','duloxetine','duloxétine','desvenlafaxine',
                                  'milnacipran','levomilnacipran'),
        'terms':('irsna','irsn','irsa','inhibiteurs de la recapture de la serotonine et de la noradrenaline',
                 'inhibiteurs de la recapture de la serotonine et norepinephrine',
                 'serotonin norepinephrine reuptake inhibitors')},
    'serotoninergiques': {
        'label':'Médicaments sérotoninergiques',
        'members':('fluoxetine','fluoxétine','sertraline','paroxetine','paroxétine','citalopram',
                   'escitalopram','fluvoxamine','venlafaxine','duloxetine','duloxétine',
                   'desvenlafaxine','milnacipran','tramadol','trazodone','clomipramine',
                   'linezolide','moclobemide','moclobémide'),
        'terms':('medicaments serotoninergiques','medicaments a action serotoninergique',
                 'agents serotoninergiques','serotonergic drugs','serotonergic agents')},
    'ains': {
        'label':'Anti-inflammatoires non stéroïdiens (AINS)',
        'members':('ibuprofene','ibuprofène','naproxene','naproxène','diclofenac','diclofénac',
                   'ketoprofene','kétoprofène','piroxicam','indometacine','indométacine',
                   'celecoxib','célécoxib','etoricoxib'),
        'terms':('ains','anti inflammatoires non steroidiens','anti inflammatoire non steroidien',
                 'non steroidal anti inflammatory drugs')},
    'anticoagulants_oraux': {
        'label':'Anticoagulants oraux',
        'members':('warfarine','warfarin','acenocoumarol','acénocoumarol','fluindione',
                   'apixaban','rivaroxaban','dabigatran','edoxaban'),
        'terms':('anticoagulants oraux','anticoagulant oral','oral anticoagulants')},
    'avk': {
        'label':'Antivitamines K',
        'members':('warfarine','warfarin','acenocoumarol','acénocoumarol','fluindione'),
        'terms':('avk','antivitamines k','anti vitamines k','antagonistes de la vitamine k',
                 'vitamin k antagonists')},
    'aod': {
        'label':'Anticoagulants oraux directs',
        'members':('apixaban','rivaroxaban','dabigatran','edoxaban'),
        'terms':('aod','anticoagulants oraux directs','anticoagulant oral direct',
                 'direct oral anticoagulants')},
    'macrolides': {
        'label':'Macrolides',
        'members':('clarithromycine','clarithromycin','erythromycine','érythromycine',
                   'azithromycine','azithromycin','spiramycine','josamycine'),
        'terms':('macrolides','antibiotiques macrolides','macrolide antibiotics')},
    'statines': {
        'label':'Statines',
        'members':('atorvastatine','atorvastatin','simvastatine','simvastatin','lovastatine',
                   'lovastatin','pravastatine','pravastatin','rosuvastatine','rosuvastatin',
                   'fluvastatine','pitavastatine'),
        'terms':('statines','inhibiteurs de l hmg coa reductase','statins')},
    'derives_nitres': {
        'label':'Dérivés nitrés',
        'members':('trinitrine','nitroglycerine','nitroglycerin','isosorbide mononitrate',
                   'isosorbide dinitrate'),
        'terms':('derives nitres','nitrates organiques','organic nitrates','medicaments derives nitres')},
    'pde5': {
        'label':'Inhibiteurs de PDE5',
        'members':('sildenafil','sildénafil','tadalafil','vardenafil','vardénafil','avanafil'),
        'terms':('inhibiteurs de la phosphodiesterase de type 5','inhibiteurs de pde5',
                 'inhibiteurs de la pde5','pde 5 inhibitors')},
    'inhibiteurs_cyp2d6': {
        'label':'Inhibiteurs du CYP2D6 (liste non exhaustive)',
        'members':('fluoxetine','fluoxétine','paroxetine','paroxétine','bupropion','quinidine'),
        'terms':('inhibiteurs du cyp2d6','inhibiteur du cyp2d6','cyp2d6 inhibitors')},
}

# Liste de graphies anglaises/françaises destinée uniquement à la recherche.
ALIASES={
    'fluoxetine':'fluoxetine','fluoxétine':'fluoxetine',
    'paroxetine':'paroxetine', 'paroxétine':'paroxetine',
    'atorvastatin':'atorvastatine','simvastatin':'simvastatine',
    'clarithromycin':'clarithromycine','erythromycin':'erythromycine',
    'sildenafil':'sildenafil','sildénafil':'sildenafil',
    'nitroglycerin':'trinitrine','nitroglycerine':'trinitrine',
    'acetaminophen':'paracetamol','paracétamol':'paracetamol',
    'ibuprofen':'ibuprofene','ibuprofène':'ibuprofene',
    'warfarin':'warfarine', 'fusidic acid':'acide fusidique',
}
ALIASES={clean(k):clean(v) for k,v in ALIASES.items()}
SALT_SUFFIXES=(' chlorhydrate',' bromhydrate',' calcique',' sodique',' potassique',
               ' trihydrate',' monohydrate',' dihydrate',' hemitartrate')


def normalized_substances(parts):
    out=[]
    for raw in parts:
        key=clean(raw)
        if not key:continue
        key=ALIASES.get(key,key)
        out.append(key)
        # RCP compositions frequently list 'CHLORHYDRATE DE TRAMADOL' rather
        # than 'TRAMADOL'. This is a conservative salt-base textual alias only.
        for prefix in ('chlorhydrate de ', 'chlorhydrate d ', 'bromhydrate de ',
                       'fumarate de ', 'citrate de ', 'sulfate de ',
                       'maleate de ', 'mesilate de ', 'succinate de '):
            if key.startswith(prefix):
                stem=key[len(prefix):]
                if len(stem)>=5:
                    out.append(ALIASES.get(stem,stem))
                break
        # Sel/hydrate pris en compte pour un repérage dans le TEXTE, sans
        # supprimer ni modifier la substance originale affichée à l'utilisateur.
        stem=key
        for suffix in SALT_SUFFIXES:
            if suffix in stem:stem=stem.split(suffix)[0].strip()
        if stem != key and len(stem)>4:out.append(stem)
    return list(dict.fromkeys(out))


def classes_of(substances):
    terms={clean(s) for s in normalized_substances(substances)}
    return {cls for cls,data in CLASSES.items()
            if terms.intersection({clean(s) for s in data['members']})}


def exact_heading(text):
    """Extrait une catégorie littérale du document, sans déduire la gravité."""
    t=clean(text)
    headings=('associations contre indiquees','associations deconseillees',
              'associations faisant l objet de precautions d emploi',
              'associations a prendre en compte','contre indications',
              'association contre indiquee','association deconseillee')
    if len(t)<160 and any(t.startswith(h) for h in headings):return text.strip()[:150]
    return None


def paragraph_chunks(text):
    """Extraits courts : conserve la formulation RCP et le titre de la sous-rubrique."""
    # Recover flattened RCP document blocks without classifying mentions alone.
    from rcp_structured_v3 import _restore_rcp_lines
    lines=[line.strip() for line in _restore_rcp_lines(text) if line.strip()]
    chunks=[]; heading=None
    for line in lines:
        h=exact_heading(line)
        if h:
            heading=h
            continue
        # Les longs paragraphes HTML sont parfois aplatis. Découpage limité,
        # sans inventer d'énoncés ni couper au milieu d'un nom chimique.
        fragments=re.split(r'(?<=[.;])\s+(?=[A-ZÀ-ÖØ-Ý])',line)
        for fragment in fragments:
            f=fragment.strip()
            if f:chunks.append((f,heading))
    return chunks


def document_mentions(text, target_terms, target_classes, limit=5):
    """Cherche noms exacts ET libellés de classe; niveau clinique = inconnu."""
    found=[]; seen=set()
    names=normalized_substances(target_terms)
    for passage,heading in paragraph_chunks(text):
        match_name=next((x for x in names if (len(x)>=5 or x in {'fer','zinc'}) and exact_in(passage,x)),None)
        match_class=None
        if match_name is None:
            for c in sorted(target_classes):
                spec=CLASSES.get(c)
                if spec:
                    word=next((t for t in spec['terms'] if exact_in(passage,t)),None)
                    if word:
                        match_class=(c,word);break
        if not match_name and not match_class:continue
        excerpt=passage[:650]+('…' if len(passage)>650 else '')
        label=match_name or CLASSES[match_class[0]]['label']
        key=(clean(excerpt),label)
        if key in seen:continue
        seen.add(key)
        found.append({'extrait':excerpt,'terme_reperé':label,
                      'type_correspondance':'substance' if match_name else 'classe',
                      'classe':CLASSES[match_class[0]]['label'] if match_class else None,
                      'categorie_dans_rcp':heading})
        if len(found)>=limit:break
    return found
