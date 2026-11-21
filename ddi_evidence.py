"""Small manually curated safety flags, rigorously separate from CYP-only hypotheses.

Only exact drug identity/aliases trigger these flags; fingerprint similarity does not.
The source link is displayed so users can review up-to-date local labeling.
"""
from __future__ import annotations
import unicodedata


def norm(value):
    s=unicodedata.normalize('NFKD',str(value or '').lower())
    return ''.join(c for c in s if not unicodedata.combining(c)).strip()

ALIASES={'ethanol':'alcool','ethyl alcohol':'alcool','alcohol':'alcool','boisson alcoolisee':'alcool',
    'flagyl':'metronidazole','metronidazole':'metronidazole',
    'clarithromycin':'clarithromycine','simvastatin':'simvastatine','lovastatin':'lovastatine',
    'warfarin':'warfarine','sildenafil':'sildenafil','nitroglycerin':'trinitrine',
    'nitroglycerine':'trinitrine','glyceryl trinitrate':'trinitrine'}

def canonical_name(value):
    t=norm(value)
    if t=='cco': return 'alcool'  # exact ethanol SMILES, NOT structural similarity
    return ALIASES.get(t,t)

CASES=[
 {'pairs':('metronidazole','alcool'),'niveau':'Association déconseillée selon RCP français',
  'titre':'Métronidazole + alcool : éviter l’association',
  'detail':"Le RCP français recommande d’éviter les boissons alcoolisées pendant le traitement et au moins 72 h après. Réactions type antabuse rapportées ; le mécanisme et la force des preuves sont discutés dans la littérature.",
  'mecanisme':'interaction rapportée, non attribuable ici à un CYP spécifique',
  'preuve':'Recommandation RCP ; mécanisme discuté',
  'sources':[{'nom':'RCP français — Base publique des médicaments','url':'https://base-donnees-publique.medicaments.gouv.fr/medicament/65687841/extrait'},
             {'nom':'Revue critique, PMID 41366815','url':'https://pubmed.ncbi.nlm.nih.gov/41366815/'}]},
 {'pairs':('metronidazole','warfarine'),'niveau':'Précaution clinique importante',
  'titre':'Métronidazole + warfarine : risque hémorragique',
  'detail':'Les RCP signalent un effet anticoagulant accru et un allongement du temps de prothrombine/INR ; contrôle clinique nécessaire.',
  'mecanisme':'interaction pharmacocinétique/anticoagulant documentée',
  'preuve':'RCP français','sources':[{'nom':'RCP français — Base publique des médicaments','url':'https://base-donnees-publique.medicaments.gouv.fr/medicament/65687841/extrait'}]},
 {'pairs':('simvastatine','clarithromycine'),'niveau':'Association contre-indiquée',
  'titre':'Simvastatine + clarithromycine : rhabdomyolyse',
  'detail':'Le RCP de clarithromycine signale une contre-indication avec la simvastatine, liée à l’inhibition du CYP3A4 et à l’augmentation de l’exposition.',
  'mecanisme':'inhibition CYP3A4 documentée',
  'preuve':'Notice FDA/DailyMed','sources':[{'nom':'DailyMed — clarithromycine','url':'https://www.dailymed.nlm.nih.gov/dailymed/fda/fdaDrugXsl.cfm?setid=0be243c6-de02-45dd-8210-cab1bbc8dfa7&type=display'}]},
 {'pairs':('lovastatine','clarithromycine'),'niveau':'Association contre-indiquée',
  'titre':'Lovastatine + clarithromycine : rhabdomyolyse',
  'detail':'Association contre-indiquée dans la notice de clarithromycine, en raison d’une inhibition CYP3A4 importante.',
  'mecanisme':'inhibition CYP3A4 documentée',
  'preuve':'Notice FDA/DailyMed','sources':[{'nom':'DailyMed — clarithromycine','url':'https://www.dailymed.nlm.nih.gov/dailymed/fda/fdaDrugXsl.cfm?setid=0be243c6-de02-45dd-8210-cab1bbc8dfa7&type=display'}]},
 {'pairs':('sildenafil','trinitrine'),'niveau':'Association contre-indiquée',
  'titre':'Sildénafil + dérivés nitrés : hypotension sévère',
  'detail':'Interaction pharmacodynamique NO/cGMP ; les nitrés peuvent provoquer une chute dangereuse de la tension avec le sildénafil.',
  'mecanisme':'pharmacodynamique : PAS CYP',
  'preuve':'Notice FDA/DailyMed','sources':[{'nom':'DailyMed — sildénafil','url':'https://www.dailymed.nlm.nih.gov/dailymed/fda/fdaDrugXsl.cfm?setid=ae2079a2-f3a9-4739-9611-0742b71e4761&type=display'}]},
]

def known_interaction(a,b):
    pair={canonical_name(a),canonical_name(b)}
    matches=[]
    for rule in CASES:
        if pair==set(rule['pairs']):
            matches.append({key:val for key,val in rule.items() if key!='pairs'})
    return matches

def prominent_for(name):
    target=canonical_name(name)
    return [{'avec':next(other for other in rule['pairs'] if other!=target),
             'niveau':rule['niveau'],'titre':rule['titre'],'sources':rule['sources'],'preuve':rule['preuve']}
            for rule in CASES if target in rule['pairs']]
