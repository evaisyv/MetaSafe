"""Non-blocking OCR job queue for MetaSafe.

The FastAPI request is answered immediately. DECIMER runs in an isolated
Python subprocess because TensorFlow initialization can be heavy on macOS.
The browser polls status while the server stays responsive. No chemical
identity is assumed correct without visual verification.
"""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading
import time

from ocsr import prepare_image, status as ocr_status

HERE = Path(__file__).resolve().parent
PREFIX = 'METASAFE_OCR_RESULT:'
TIMEOUT_SECONDS = 300
MAX_ACTIVE = 2
EXPIRY_SECONDS = 3600
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='metasafe-ocr')
_lock = threading.Lock()
_jobs: dict[str, dict] = {}


def _public(item: dict) -> dict:
    return {key: item[key] for key in ('id', 'status', 'message', 'result', 'error') if key in item}


def _clean():
    now = time.monotonic()
    for jid, item in list(_jobs.items()):
        if item['status'] in ('complete', 'failed') and now - item['updated'] > EXPIRY_SECONDS:
            _jobs.pop(jid, None)


def start(raw: bytes) -> dict:
    if not ocr_status()['installed']:
        raise RuntimeError('DECIMER n’est pas installé dans l’environnement Python de MetaSafe.')
    # Validate before queuing; this is fast and catches bad formats early.
    img = prepare_image(raw)
    with _lock:
        _clean()
        active = sum(j['status'] in ('queued', 'running') for j in _jobs.values())
        if active >= MAX_ACTIVE:
            raise RuntimeError('Reconnaissance déjà en cours. Termine les autres analyses avant de réessayer.')
        job_id = secrets.token_urlsafe(16)
        item = {'id': job_id, 'status': 'queued', 'message': 'Analyse en attente du modèle DECIMER',
                'created': time.monotonic(), 'updated': time.monotonic()}
        _jobs[job_id] = item

    with tempfile.NamedTemporaryFile(prefix='metasafe-ocr-', suffix='.png', delete=False) as file:
        filename = file.name
        img.save(file, format='PNG')
    _executor.submit(_process, job_id, filename)
    return _public(item)


def read(job_id: str) -> dict | None:
    with _lock:
        _clean()
        item = _jobs.get(job_id)
        return _public(item) if item else None


def _set(job_id: str, **updates):
    with _lock:
        item = _jobs.get(job_id)
        if item is not None:
            item.update(updates, updated=time.monotonic())


def _decode(stdout: str):
    lines = [line[len(PREFIX):] for line in stdout.splitlines() if line.startswith(PREFIX)]
    if not lines:
        raise RuntimeError('DECIMER ne renvoie pas de résultat lisible. Consulter le Terminal pour les détails.')
    try:
        result = json.loads(lines[-1])
    except json.JSONDecodeError as exc:
        raise RuntimeError('Résultat DECIMER illisible.') from exc
    if not result.get('ok'):
        raise RuntimeError(str(result.get('error') or 'Erreur de reconnaissance DECIMER')[:500])
    value = result.get('result') or {}
    if not isinstance(value, dict) or not value.get('smiles'):
        raise RuntimeError('DECIMER n’a retourné aucune structure SMILES valide.')
    return value


def _process(job_id: str, filename: str):
    _set(job_id, status='running', message='DECIMER charge le modèle et reconnaît la structure…')
    try:
        env = os.environ.copy()
        env.setdefault('TF_CPP_MIN_LOG_LEVEL', '2')
        result = subprocess.run(
            [sys.executable, str(HERE / 'ocr_worker.py'), filename],
            cwd=str(HERE), capture_output=True, text=True,
            timeout=TIMEOUT_SECONDS, env=env, check=False,
        )
        try:
            recognized = _decode(result.stdout)
        except RuntimeError as exc:
            detail = (result.stderr or '').strip().splitlines()
            ending = f' ({detail[-1][:180]})' if detail else ''
            raise RuntimeError(str(exc) + ending) from exc
        _set(job_id, status='complete', result=recognized,
             message='SMILES reconnu. Vérifier la structure interprétée avant de l’utiliser.')
    except subprocess.TimeoutExpired:
        _set(job_id, status='failed', error='Reconnaissance interrompue après 5 minutes. Le modèle peut manquer de mémoire ou de poids téléchargés.')
    except Exception as exc:
        _set(job_id, status='failed', error=str(exc)[:700])
    finally:
        try:
            os.unlink(filename)
        except OSError:
            pass
