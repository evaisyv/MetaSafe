#!/usr/bin/env python3
"""Status report with no secrets and no external request unless --reseau."""
from __future__ import annotations
import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def main():
    ap=argparse.ArgumentParser(description='Diagnostic MetaSafe V6 (les valeurs privées ne sont jamais affichées)')
    ap.add_argument('--reseau',action='store_true',help='Tester UNE requête vers les sources (aucun calcul IA lancé)')
    args=ap.parse_args()
    try:
        from dotenv import dotenv_values
        values=dotenv_values(ROOT/'.env') if (ROOT/'.env').exists() else {}
    except ImportError:
        values={}
    print('=== MetaSafe V6 — diagnostic local ===')
    print('Configuration .env :', 'présente' if (ROOT/'.env').exists() else 'absente')
    for name in ('USE_ADMET_AI','USE_DEEP_PK','USE_GLORYX','USE_FRENCH_RCP','USE_ADMETLAB3'):
        print(name+':', 'activé' if values.get(name)=='1' else 'désactivé/non renseigné')
    for name in ('fastapi','rdkit','requests','admet_ai','pandas'):
        try: state='présent' if importlib.util.find_spec(name) else 'absent'
        except (ValueError,ImportError): state='à vérifier'
        print('Python '+name+':',state)
    catalog=ROOT/'.bdpm_cache'/'catalogue_officiel.json'
    if catalog.exists():
        try:
            with catalog.open(encoding='utf-8') as f: meta=json.load(f)
            print('Catalogue BDPM officiel local :',meta.get('count','N/D'),'spécialités ; importé le',meta.get('downloaded_at','date manquante'))
        except (OSError,ValueError):print('Catalogue BDPM officiel local : fichier illisible')
    else:
        print('Catalogue BDPM officiel local : absent — importer avec outils/charger_bdpm.py')
    print('Rappel : un modèle installé ou activé n’est pas forcément exécuté pour une molécule.')
    if not args.reseau:
        print('Aucune API externe interrogée. Ajouter --reseau pour vérifier les serveurs.')
        return
    import requests
    probes={
        'BDPM · RCP par CIS': 'https://medicaments-api.giygas.dev/v1/medicaments/62730426/rcp',
        'PubChem · résolution': 'https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/aspirin/cids/JSON',
    }
    for label,url in probes.items():
        try:
            r=requests.get(url,timeout=(4,12),headers={'User-Agent':'MetaSafe-academic-diagnostic/1.0'})
            print(label,': HTTP',r.status_code)
            if r.status_code==429:print('  Limite de requêtes : ne pas relancer en boucle ; respecter Retry-After.')
            if r.status_code in (501,502,503):print('  Service temporairement indisponible ou documents désactivés.')
            if r.ok and 'application/json' in r.headers.get('content-type',''):
                data=r.json()
                if label.startswith('BDPM'):
                    print('  Rubriques récupérées :',len(data.get('sections') or []),' ; CIS :',data.get('cis','N/D'))
        except (requests.RequestException,ValueError) as exc:
            print(label,': échec de connexion (',type(exc).__name__,')')
    print('Ce diagnostic vérifie la connexion, pas la validité médicale du rapport.')

if __name__=='__main__':main()
