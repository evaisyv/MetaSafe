"""Regression tests for long DECIMER loading and SMILES -> search integration."""
from __future__ import annotations
import io
import json
import subprocess
import time
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

import app
import ocr_jobs

client=TestClient(app.app)


def png():
    image=Image.new('RGB',(230,120),'white')
    bio=io.BytesIO()
    image.save(bio,format='PNG')
    return bio.getvalue()


def test_async_ocr_job_completes_with_mocked_model(monkeypatch):
    monkeypatch.setattr(ocr_jobs,'ocr_status',lambda:{'installed':True})
    def subprocess_stub(*args,**kwargs):
        return subprocess.CompletedProcess(args[0],0,stdout=ocr_jobs.PREFIX+json.dumps({
            'ok':True,'result':{'smiles':'CC(=O)Nc1ccc(O)cc1','modele':'DECIMER',
                                'certitude':None,'statut':'À VÉRIFIER VISUELLEMENT'}})+'\n',stderr='')
    monkeypatch.setattr(ocr_jobs.subprocess,'run',subprocess_stub)
    response=client.post('/api/recognize-image/jobs',files={'file':('image.png',png(),'image/png')})
    assert response.status_code==202, response.text
    job_id=response.json()['id']
    result=None
    for _ in range(120):
        result=client.get(f'/api/recognize-image/jobs/{job_id}').json()
        if result.get('status') in ('complete','failed'):break
        time.sleep(.02)
    assert result['status']=='complete', result
    assert result['result']['smiles']=='CC(=O)Nc1ccc(O)cc1'
    assert result['result']['statut']=='À VÉRIFIER VISUELLEMENT'


def test_ocr_failures_are_displayable_without_http_500(monkeypatch):
    monkeypatch.setattr(ocr_jobs,'ocr_status',lambda:{'installed':True})
    def subprocess_stub(*args,**kwargs):
        return subprocess.CompletedProcess(args[0],1,stdout=ocr_jobs.PREFIX+json.dumps({
            'ok':False,'error':'Poids du modèle indisponibles'})+'\n',stderr='')
    monkeypatch.setattr(ocr_jobs.subprocess,'run',subprocess_stub)
    response=client.post('/api/recognize-image/jobs',files={'file':('image.png',png(),'image/png')})
    assert response.status_code==202
    job_id=response.json()['id']
    for _ in range(120):
        result=client.get(f'/api/recognize-image/jobs/{job_id}').json()
        if result['status']=='failed':break
        time.sleep(.02)
    assert result['status']=='failed'
    assert 'Poids du modèle indisponibles' in result['error']


def test_status_endpoint_unknown_job():
    assert client.get('/api/recognize-image/jobs/inconnu').status_code==404


def test_ocr_job_invalid_file_returns_422(monkeypatch):
    monkeypatch.setattr(ocr_jobs,'ocr_status',lambda:{'installed':True})
    r=client.post('/api/recognize-image/jobs',files={'file':('image.png',b'not an image','image/png')})
    assert r.status_code == 422


def test_frontend_launches_search_after_ocr():
    html=(Path(__file__).resolve().parents[1]/'public'/'index.html').read_text()
    assert "$('#q').value=x.smiles;" in html
    assert 'await analyze(x.smiles,{fromOcr:true});' in html
    assert "fetch('/api/recognize-image/jobs'" in html
    assert 'waitForOCR(ticket.id,epoch)' in html
