"""Transparent PRIORITIZATION score; not a likelihood of human toxicity."""
from __future__ import annotations

LIMITS={'parent_structure':35,'metabolite_structure':30,'admet_models':25,'official_labelling':10}


def score_detail(parent_alerts,products,admet=None,label=None):
    admet=admet or {};label=label or {}
    parent_sev=[int(x.get('severity',0)) for x in parent_alerts]
    parent_points=min(35,sum(min(12,max(0,v*4)) for v in parent_sev))
    metabolite_sev=sorted([max([int(a.get('severity',0)) for a in p.get('alertes_structurales',[])] or [0]) for p in products],reverse=True)
    metabolic_points=min(30,sum(min(10,v*3) for v in metabolite_sev[:4]))
    model_endpoints=[]
    for k in ('hERG','AMES','DILI','ClinTox','Carcinogens_Lagunin'):
        v=admet.get(k)
        if isinstance(v,(float,int)) and not isinstance(v,bool) and 0<=v<=1:
            model_endpoints.append((k,float(v)))
    # Each endpoint's uncalibrated score is only a qualitative ranking signal.
    admet_points=min(25,round(sum(5*v for _,v in model_endpoints),1)) if model_endpoints else None
    # Only a boxed warning contributes; missing notice = unknown, not zero points.
    official_points=10 if label.get('boxed_warning') else (0 if label else None)
    details=[
      {'key':'parent_structure','titre':'Alertes structurales du composé parent','maximum':35,'points':parent_points,
       'source':'RDKit + règles explicites : NO₂, époxydes, quinones, accepteurs de Michael, hydrazines, etc.',
       'critere':'Somme min(12, 4 × gravité) par motif ; plafonnée à 35. Motifs nitro aromatiques/aliphatiques examinés explicitement, sans extrapolation de rendement de bioactivation.',
       'limite':'NO₂ et autres motifs = signaux de bioactivation possible, pas danger prouvé. Nitro ≠ nitrates/nitrites ; l’effet dépend de la position, du tissu, de l’enzyme et de l’exposition.'},
      {'key':'metabolite_structure','titre':'Alertes des métabolites candidats','maximum':30,'points':metabolic_points,
       'source':'Métabolites hypothétiques RDKit','critere':'Somme min(10, 3 × gravité) pour les 4 métabolites les plus signalés ; plafond 30.',
       'limite':'Présence, classement et quantité de ces métabolites NON validées. Le score ne pondère pas par une fréquence biologique inventée.'},
      {'key':'admet_models','titre':'Prédictions ADMET-AI','maximum':25,'points':admet_points,
       'source':'ADMET-AI, si activé','critere':'Somme 5 × sortie modèle pour hERG, AMES, DILI, ClinTox, Carcinogens (max 25).',
       'limite':'Valeurs propres aux tâches ; ne sont ni calibrées ni comparables à une probabilité clinique.'},
      {'key':'official_labelling','titre':'Signal réglementaire dans une notice','maximum':10,'points':official_points,
       'source':'openFDA, si notice correspondante retrouvée',
       'critere':'10 si mise en garde encadrée explicitement retrouvée ; 0 si notice retrouvée sans elle.',
       'limite':'Absence de mise en garde ≠ absence de danger. Une notice US n’est pas un RCP français.'},
    ]
    active=sum(x['maximum'] for x in details if x['points'] is not None)
    observed=round(sum(x['points'] for x in details if x['points'] is not None),1)
    return {
        'score_vigilance_0_100':None,  # V7: no aggregate across uncalibrated / heterogeneous endpoints
        'total_visible':False,
        'total_clinique_valide':False,
        'score_securite_0_100':None,
        'detail_criteres':details,
        'points_observes':None,  # aggregate intentionally withdrawn
        'points_non_evaluables':100-active,
        'couverture_0_100':active,
        'score_complet':active==100,
        'sens':'Aucun score global de sécurité ou toxicité n’est validé. Consulter les composantes séparément.',
        'interpretation':'Composantes exploratoires NON CALIBRÉES. Le total historique est masqué ; zéro n’exclut pas un risque clinique.',
        'formule':'Historique (désactivé en V7) : somme de composantes hétérogènes 35 + 30 + 25 + 10 ; somme globale non interprétable.',
        'limite':'Les modèles ADMET, le métabolisme quantitatif et la fréquence réelle des effets ne sont pas validés ensemble ; le score ne constitue pas une probabilité clinique.'
    }
