"""Cas de référence limités, tirés de RCP identifiés et consultables.

Ceci N'EST PAS un référentiel d'interactions complet. Ce module sert de
filet de sécurité pour quelques cas de validation quand l'API RCP échoue.
"""
from __future__ import annotations
from ddi_engine_v2 import clean, normalized_substances


def fallback(a_terms,b_terms,route_a,route_b):
    aa=set(normalized_substances(a_terms));bb=set(normalized_substances(b_terms))
    cases=(
        ({'tramadol'},{'fluoxetine'},
         'precaution','Tramadol + fluoxétine : risque sérotoninergique et convulsions',
         'Le RCP du tramadol signale le risque de syndrome sérotoninergique et de convulsions avec les ISRS. Le contexte clinique et les doses doivent être vérifiés.',
         'Effets pharmacodynamiques sérotoninergiques cumulés ; la fluoxétine inhibe également le CYP2D6.',
         'https://base-donnees-publique.medicaments.gouv.fr/medicament/61587060/extrait'),
        ({'atorvastatine'},{'acide fusidique'},
         'deconseillee','Atorvastatine + acide fusidique SYSTÉMIQUE : risque de rhabdomyolyse',
         'Le RCP d’atorvastatine demande de ne pas coadministrer l’acide fusidique systémique. La voie et les dates de traitement doivent être vérifiées ; la voie cutanée n’est pas assimilée à une voie systémique.',
         'Interaction signalée dans le RCP ; mécanisme non établi de manière certaine par ce moteur.',
         'https://base-donnees-publique.medicaments.gouv.fr/medicament/62730426/extrait'),
    )
    for x,y,level,title,detail,mechanism,url in cases:
        if not ((aa & x and bb & y) or (aa & y and bb & x)):continue
        routes=(route_a,route_b)
        # Acide fusidique : identifier explicitement sa voie, sinon le risque
        # systémique ne peut être attribué à la spécialité saisie.
        if 'acide fusidique' in x or 'acide fusidique' in y:
            fusidic_route=route_a if aa & {'acide fusidique'} else route_b
            if fusidic_route not in ('orale','injectable'):
                level='conditionnelle'
                title='Acide fusidique + atorvastatine : préciser la voie de l’acide fusidique'
                detail=('Le RCP concerne les formes SYSTÉMIQUES. La voie de l’acide fusidique est non précisée ou locale ; impossible de transposer le niveau sans connaître la spécialité. '+detail)
        elif 'cutanee' in routes:
            level='conditionnelle'
            title='Risque documenté — vérifier la pertinence pour la voie cutanée'
        return {'niveau':level,'titre':title,'detail':detail,'mecanisme':mechanism,
                'preuve':'Cas documenté dans le RCP de la spécialité citée ; vérifier la version actuelle.',
                'sources':[{'nom':'BDPM — RCP français','url':url}],
                'substances_impliquees':list(x|y)}
    return None
