"""ADMET-AI CYP endpoints: inhibition versus substrate; never infer induction from it."""
from __future__ import annotations

CYP_LIST=('CYP1A2','CYP2C9','CYP2C19','CYP2D6','CYP3A4')
INHIBITION={c:f'{c}_Veith' for c in CYP_LIST}
SUBSTRATE={c:f'{c}_Substrate_CarbonMangels' for c in ('CYP2C9','CYP2D6','CYP3A4')}
FDA_URL='https://www.fda.gov/drugs/drug-interactions-labeling/drug-development-and-drug-interactions-table-substrates-inhibitors-and-inducers'

def _entry(admet,key,kind):
    v=admet.get(key)
    if not isinstance(v,(int,float)) or not 0<=v<=1:return {'disponible':False,'valeur':None,'endpoint':key,
      'interpretation':'Endpoint absent des prédictions ou modèle indisponible.'}
    return {'disponible':True,'valeur':round(float(v),4),'endpoint':key,
            'interpretation':f'Score du classifieur ADMET-AI {kind}; ce n’est ni une fraction métabolisée ni une probabilité clinique calibrée.'}

def summarize(admet):
    result=[]
    for c in CYP_LIST:
        inhib=_entry(admet,INHIBITION[c],'inhibition')
        subst=_entry(admet,SUBSTRATE[c],'substrat') if c in SUBSTRATE else {'disponible':False,'valeur':None,'endpoint':None,'interpretation':'Non couvert par ADMET-AI (modèle standard).'}
        result.append({'enzyme':c,'substrat':subst,'inhibiteur':inhib,
                       'inducteur':{'disponible':False,'valeur':None,'interpretation':'L’induction n’est pas prédite par ces endpoints ADMET-AI.'}})
    return {'enzymes':result,'origine':'ADMET-AI · classifieurs TDC (quand installés)',
            'statut':'actif' if admet else 'modèle indisponible/non chargé',
            'important':'Les scores ne disent pas quelle réaction produit quel métabolite, ni la contribution fm à la clairance.',
            'sources':[{'nom':'ADMET-AI', 'url':'https://github.com/swansonk14/admet_ai'},
                       {'nom':'FDA interactions CYP', 'url':FDA_URL}]}

# Selected clinically recognised *examples* from FDA tables, not exhaustive and not a comprehensive DDI checker.
REFERENCE={
 'midazolam':{'substrat':['CYP3A4']},'triazolam':{'substrat':['CYP3A4']},
 'caféine':{'substrat':['CYP1A2']},'tizanidine':{'substrat':['CYP1A2']},
 'warfarine':{'substrat':['CYP2C9']}, 'oméprazole':{'substrat':['CYP2C19']},
 'dextrométhorphane':{'substrat':['CYP2D6']},
 'itraconazole':{'inhibiteur':['CYP3A4']},'clarithromycine':{'inhibiteur':['CYP3A4']},
 'fluvoxamine':{'inhibiteur':['CYP1A2','CYP2C19']},
 'fluoxétine':{'inhibiteur':['CYP2D6']},'paroxétine':{'inhibiteur':['CYP2D6']},
 'fluconazole':{'inhibiteur':['CYP2C9','CYP2C19','CYP3A4']},
 'rifampicine':{'inducteur':['CYP2C19','CYP3A4','CYP2C9','CYP1A2','CYP2C8','CYP2B6']},
 'carbamazépine':{'inducteur':['CYP3A4','CYP2B6']},
}
ALIASES={'caffeine':'caféine','cafeine':'caféine','omeprazole':'oméprazole',
 'dextromethorphan':'dextrométhorphane','fluoxetine':'fluoxétine','rifampin':'rifampicine',
 'fluvoxamine':'fluvoxamine','fluconazole':'fluconazole','paroxetine':'paroxétine',
 'carbamazepine':'carbamazépine', 'clarithromycin':'clarithromycine'}

def reference(name):
    key=(name or '').strip().casefold();return REFERENCE.get(ALIASES.get(key,key))

def interactions(name,admet,co_medication,threshold=.6):
    """Hypothesis triage only. Threshold is an operational heuristic on uncalibrated scores."""
    med=co_medication.strip().casefold()
    if not med:return {'alertes':[],'niveau':'aucune comparaison demandée'}
    ref=reference(med)
    if not ref:return {'alertes':[],'niveau':'non interprétable',
      'note':'Cofacteur non présent dans la courte liste de référence FDA. Aucune conclusion clinique.'}
    new=summarize(admet)['enzymes'];alerts=[]
    for e in new:
        c=e['enzyme']
        if c in ref.get('substrat',[]) and e['inhibiteur']['valeur'] is not None and e['inhibiteur']['valeur']>=threshold:
            alerts.append({'enzyme':c,'scenario':f'Molécule étudiée : inhibiteur potentiel {c} ; {co_medication} : substrat de référence.',
             'consequence_possible':"Exposition du comédicament possiblement accrue (à confirmer).",'fondement':'classifieur ADMET-AI + exemple FDA'})
        if c in ref.get('inhibiteur',[]) and e['substrat']['valeur'] is not None and e['substrat']['valeur']>=threshold:
            alerts.append({'enzyme':c,'scenario':f'Molécule étudiée : substrat potentiel {c} ; {co_medication} : inhibiteur de référence.',
             'consequence_possible':'Exposition de la molécule étudiée possiblement accrue (à confirmer).','fondement':'classifieur ADMET-AI + exemple FDA'})
        if c in ref.get('inducteur',[]) and e['substrat']['valeur'] is not None and e['substrat']['valeur']>=threshold:
            alerts.append({'enzyme':c,'scenario':f'Molécule étudiée : substrat potentiel {c} ; {co_medication} : inducteur de référence.',
             'consequence_possible':'Exposition de la molécule étudiée possiblement diminuée (à confirmer).','fondement':'classifieur ADMET-AI + exemple FDA'})
    return {'alertes':alerts,'niveau':'hypothèses générées' if alerts else 'aucun signal selon cette couverture limitée',
       'seuil_heuristique':threshold,'source':FDA_URL,
       'note':'Ne constitue PAS une conclusion absence/présence d’interaction clinique. Comparaison partielle : médicaments de référence limités, inhibition/induction dépendantes des concentrations, fm et exposition inconnus.'}


def pairwise_hypotheses(left, right, co_name, threshold=.65):
    """Cross-classification of 2 *arbitrary* molecular structures, no clinical label."""
    a=summarize(left)['enzymes'];b=summarize(right)['enzymes']
    out=[];possible=0
    for x,y in zip(a,b):
        enzyme=x['enzyme']
        scenarios=((x['inhibiteur'],y['substrat'],'Molécule analysée inhibiteur potentiel ; comédicament substrat potentiel.'),
                   (y['inhibiteur'],x['substrat'],'Comédicament inhibiteur potentiel ; molécule analysée substrat potentiel.'))
        for inhibitor,substrate,txt in scenarios:
            if inhibitor['valeur'] is None or substrate['valeur'] is None:continue
            possible+=1
            if inhibitor['valeur']>=threshold and substrate['valeur']>=threshold:
                out.append({'enzyme':enzyme,'scenario':txt,
                    'consequence_possible':'Variation potentielle de l’exposition ; Ki, fm, dose et concentrations non connus.',
                    'fondement':'2 classifieurs ADMET-AI indépendants, non calibrés pour la DDI'})
    return {'alertes':out,'niveau':'hypothèses CYP uniquement' if out else 'aucun signal calculable par les endpoints couverts',
            'seuil_heuristique':threshold,
            'note':f'Scénarios testables : {possible}. Absence de signal ≠ absence d’interaction. Les mécanismes non-CYP (alcool, QT, transporteurs, pharmacodynamie) ne sont pas couverts ; aucune gravité clinique calculée.'}
