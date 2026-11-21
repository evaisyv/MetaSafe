#!/usr/bin/env python3
"""Import BDPM's official, public CIS_bdpm.txt and CIS_COMPO_bdpm.txt.

No automatic crawling or API bypass. Downloads only the two openly published
monthly text files on explicit request; source and retrieval date are recorded.
"""
from __future__ import annotations
import argparse
import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen, Request

BASE = 'https://base-donnees-publique.medicaments.gouv.fr/download/file/'
URLS = {'cis': BASE+'CIS_bdpm.txt', 'compo': BASE+'CIS_COMPO_bdpm.txt'}
ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / '.bdpm_cache' / 'catalogue_officiel.json'


def decode(raw: bytes) -> str:
    for enc in ('utf-8-sig','cp1252','iso-8859-1'):
        try:
            text=raw.decode(enc)
            if '\t' in text: return text
        except UnicodeDecodeError: pass
    return raw.decode('cp1252',errors='replace')


def rows(raw: bytes):
    return csv.reader(decode(raw).splitlines(),delimiter='\t')


def build_catalog(specialities: bytes, compositions: bytes) -> list[dict]:
    catalog={}
    for record in rows(specialities):
        if len(record)<2 or not re.fullmatch(r'\d{8}',record[0].strip()): continue
        cis=record[0].strip()
        catalog[cis]={
            'cis':cis,
            'elementPharmaceutique':record[1].strip(),
            'formePharmaceutique':record[2].strip() if len(record)>2 else '',
            'voiesAdministration':[x.strip() for x in (record[3] if len(record)>3 else '').split(';') if x.strip()],
            'statusAutorisation':record[4].strip() if len(record)>4 else '',
            'etatComercialisation':record[6].strip() if len(record)>6 else '',
            'composition':[],
        }
    for record in rows(compositions):
        # Format officiel : CIS, designation element, code substance, denomination,
        # dosage, reference dosage, nature composant (SA/ST), numero liaison.
        if len(record)<7: continue
        med=catalog.get(record[0].strip())
        if med is None:continue
        nature=record[6].strip().upper()
        if nature!='SA':continue
        substance=record[3].strip()
        if substance:
            med['composition'].append({'denominationSubstance':substance,'natureComposant':'SA',
                                       'dosage':record[4].strip() if len(record)>4 else ''})
    return list(catalog.values())


def download(url):
    req=Request(url,headers={'User-Agent':'MetaSafe-academic-local-import/1.0'})
    with urlopen(req,timeout=35) as response:
        if response.status != 200: raise RuntimeError(f'HTTP {response.status}')
        data=response.read(12*1024*1024+1)
    if len(data)>12*1024*1024:raise RuntimeError('Fichier trop volumineux')
    return data


def main():
    ap=argparse.ArgumentParser(description='Importer le catalogue public officiel BDPM (identification des spécialités)')
    ap.add_argument('--cis',type=Path,help='Chemin vers CIS_bdpm.txt téléchargé depuis la BDPM')
    ap.add_argument('--compo',type=Path,help='Chemin vers CIS_COMPO_bdpm.txt téléchargé depuis la BDPM')
    ap.add_argument('--telecharger',action='store_true',help='Télécharger explicitement les deux fichiers depuis la BDPM')
    args=ap.parse_args()
    if args.telecharger:
        a,b=download(URLS['cis']),download(URLS['compo'])
    elif args.cis and args.compo:
        a,b=args.cis.read_bytes(),args.compo.read_bytes()
    else:
        ap.error('Indiquer --telecharger OU les deux fichiers --cis et --compo')
    catalogue=build_catalog(a,b)
    if len(catalogue)<1000:raise RuntimeError('Catalogue incomplet : abandon (aucun ancien fichier remplacé)')
    TARGET.parent.mkdir(parents=True,exist_ok=True)
    payload={'source':'Base de données publique des médicaments (BDPM), France',
             'source_url':'https://base-donnees-publique.medicaments.gouv.fr/telechargement',
             'downloaded_at':datetime.now(timezone.utc).isoformat(),
             'count':len(catalogue),'medicaments':catalogue}
    tmp=TARGET.with_suffix('.tmp')
    tmp.write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8')
    tmp.replace(TARGET)
    print(f'OK : {len(catalogue)} spécialités et leur composition importées dans {TARGET}')
    print('IMPORTANT : les RCP restent récupérés séparément et ne sont pas inclus dans ces deux fichiers.')

if __name__=='__main__':main()
