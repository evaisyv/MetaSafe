"""Tiny, explicit reference cases. They are not a comprehensive DDI reference.

Names must be exact pharmaceutical substances after salt normalization; no
similarity-based alerts. Sources are specific RCPs checked Nov 14 2026.
"""
from __future__ import annotations
from ddi_engine_v3 import normalized_substances

URL_T='https://base-donnees-publique.medicaments.gouv.fr/medicament/64171551/extrait'
URL_V='https://base-donnees-publique.medicaments.gouv.fr/medicament/62129888/extrait'

def verified_pair(a_terms, b_terms, route_a='non_precisee', route_b='non_precisee'):
    a=set(normalized_substances(a_terms))
    b=set(normalized_substances(b_terms))
    def match(x,y):return (x in a and y in b) or (y in a and x in b)
    result=None
    if match('tramadol','fluoxetine'):
        result={'niveau':'prise_en_compte',
                'titre':'Tramadol + fluoxétine — syndrome sérotoninergique / convulsions',
                'detail':'Le RCP français du tramadol classe cette association parmi les associations à prendre en compte. Risques de convulsions et de syndrome sérotoninergique potentiellement mortel ; vérifier les traitements, doses et surveillance.',
                'mecanisme':'Effets sérotoninergiques additifs ; la fluoxétine inhibe aussi le CYP2D6.',
                'sources':[{'nom':'RCP tramadol, rubrique 4.5','url':URL_T}]}
    elif match('tramadol','venlafaxine'):
        result={'niveau':'prise_en_compte',
                'titre':'Tramadol + venlafaxine — syndrome sérotoninergique / convulsions',
                'detail':'Le RCP français du tramadol classe explicitement la venlafaxine parmi les associations à prendre en compte avec risque de syndrome sérotoninergique et de convulsions.',
                'mecanisme':'Addition des effets sérotoninergiques et du risque convulsivant.',
                'sources':[{'nom':'RCP tramadol, rubrique 4.5','url':URL_T}]}
    elif match('fluoxetine','venlafaxine'):
        result={'niveau':'surveillance_rcp',
                'titre':'Fluoxétine + venlafaxine — surveillance clinique recommandée',
                'detail':'Le RCP de la venlafaxine avertit du risque de syndrome sérotoninergique en association avec un ISRS et recommande une surveillance attentive si cette association est cliniquement justifiée. Il ne s’agit pas ici d’une catégorie réglementaire formelle déduite automatiquement.',
                'mecanisme':'Effets sérotoninergiques additifs.',
                'sources':[{'nom':'RCP venlafaxine, rubrique 4.5','url':URL_V}]}
    if result is None:
        return None
    if route_a=='cutanee' or route_b=='cutanee':
        result={**result,'niveau':'conditionnelle','titre':'Vérifier la voie et la spécialité : '+result['titre'],
                'detail':'La règle provient de RCP concernant des administrations systémiques : elle ne doit pas être transposée à une forme cutanée sans vérification. '+result['detail']}
    result['preuve']='Référence RCP française identifiée (exemple vérifié ; non exhaustif)'
    result['substances_impliquees']=sorted(set(a)&{'tramadol','fluoxetine','venlafaxine'} | set(b)&{'tramadol','fluoxetine','venlafaxine'})
    return result
