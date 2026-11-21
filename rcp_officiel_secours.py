"""Conservative, on-demand fallback to public official BDPM HTML pages.

No unverified section, invented RCP or silent SSL bypass. Not guaranteed to work
if the official page changes its layout or is server-side unavailable.
"""
from __future__ import annotations
import re
from urllib.parse import urlparse
import requests

URL='https://base-donnees-publique.medicaments.gouv.fr/medicament/{cis}/extrait'
SECTION_RE=re.compile(r'(?m)^\s*((?:[1-6]\.(?:\d{1,2}))|2)\s*[.\-–:]?\s+(.{3,160})$')
INTERACTION_RE=re.compile(r'interactions? avec d autres medicaments?',re.I)
from ddi_engine_v3 import clean


def parse_sections(plain_text:str):
    """Only accept a proper 4.5 heading followed by substantial content.

    Higher-level subheadings within RCP remain in the content. A TOC heading
    without following content is rejected.
    """
    text=str(plain_text or '')[:1_000_000]
    starts=[]
    for match in SECTION_RE.finditer(text):
        code,title=match.group(1),match.group(2).strip()
        if code=='4.5' and not INTERACTION_RE.search(clean(title)):
            continue
        starts.append((match.start(),match.end(),code,title))
    found={}
    for n,(start,end,code,title) in enumerate(starts):
        next_start=starts[n+1][0] if n+1<len(starts) else len(text)
        body=text[end:next_start].strip()
        if len(body)<60 or len(body)>160_000:
            continue
        if code not in found or len(body)>len(found[code]['contenu']):
            found[code]={'id':code,'titre':title,'contenu':body}
    if '4.5' not in found or len(found['4.5']['contenu'])<120:
        raise ValueError('La rubrique 4.5 ne peut pas être extraite de la page officielle')
    return list(found.values())


def obtenir_rcp_page_officielle(cis):
    if not re.fullmatch(r'\d{8}',str(cis)):
        raise ValueError('CIS invalide')
    url=URL.format(cis=cis)
    response=requests.get(url,timeout=(7,15),headers={'User-Agent':'MetaSafe/6.0 academic app; one-off BDPM RCP consult','Accept':'text/html'})
    response.raise_for_status()
    parsed=urlparse(response.url)
    if parsed.hostname not in ('base-donnees-publique.medicaments.gouv.fr', 'm.base-donnees-publique.medicaments.gouv.fr') or str(cis) not in parsed.path:
        raise ValueError('Page officielle redirigée : identité non confirmée')
    if 'html' not in response.headers.get('Content-Type','html'):
        raise ValueError('Format de réponse officiel non exploitable')
    # Use existing general HTML-to-text utility, with its tag/script filtering.
    from french_rcp import readable_markup
    readable=readable_markup(response.text)
    if len(readable)<500:
        raise ValueError('Page officielle trop courte, extraction impossible')
    sections=parse_sections(readable)
    return {'sections':sections, 'source':'Page publique BDPM, extraction de secours',
            'miseAJour':None, 'url':url, '_source_officielle_secours':True}
