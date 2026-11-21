"""Optical chemical structure recognition via the real DECIMER optional model.

No pretend OCR: if DECIMER is missing, the API honestly reports unavailability.
The user must visually verify atom labels/stereochemistry before analysis.
"""
from __future__ import annotations
import importlib.util
import io, os, tempfile
from PIL import Image, ImageOps
from chemistry import canonical

MAX_FILE=5_000_000
MAX_PIXELS=12_000_000
SUPPORTED={'PNG':'png','JPEG':'jpg','WEBP':'webp'}

def status():
    installed=importlib.util.find_spec('DECIMER') is not None
    return {'installed':installed,'backend':'DECIMER' if installed else None,
            'message':'DECIMER prêt (chargement du modèle lors du premier OCR).' if installed else
                 'DECIMER absent. Installer les dépendances OCSR séparément puis redémarrer.',
            'verification_obligatoire':True}

def prepare_image(raw):
    if not raw or len(raw)>MAX_FILE:raise ValueError('Image absente ou supérieure à 5 Mo.')
    try:
        im=Image.open(io.BytesIO(raw))
        if im.format not in SUPPORTED:raise ValueError('Format non autorisé : PNG, JPG ou WEBP seulement.')
        if im.width*im.height>MAX_PIXELS:raise ValueError('Image trop grande (12 millions de pixels maximum).')
        if min(im.size)<70:raise ValueError('Image trop petite pour une reconnaissance fiable.')
        im=ImageOps.exif_transpose(im).convert('RGB')
        im.thumbnail((2200,2200))
        return im
    except (OSError,Image.DecompressionBombError) as exc:raise ValueError('Image invalide ou corrompue.') from exc

def recognize(raw,decoder=None):
    image=prepare_image(raw)
    if decoder is None:
        if not status()['installed']:
            raise RuntimeError('DECIMER non installé. Utiliser install_ocr_mac.command ou saisir un SMILES manuellement.')
        from DECIMER import predict_SMILES
        decoder=predict_SMILES
    filename=None
    try:
        with tempfile.NamedTemporaryFile(suffix='.png',delete=False) as temp:
            filename=temp.name
            image.save(temp,format='PNG')
        result=decoder(filename)
        candidate=result[0] if isinstance(result,(tuple,list)) else result
        if not isinstance(candidate,str):raise ValueError('Aucun SMILES reconnu par DECIMER.')
        smiles=canonical(candidate)
        return {'smiles':smiles,'brut':candidate,'statut':'À VÉRIFIER VISUELLEMENT','modele':'DECIMER',
                'certitude':None,'note':'Vérifier centres stéréogènes, indices, hétéroatomes, charges et abrégés. Aucune confiance numérique estimée.'}
    except ValueError:raise
    except Exception as exc:raise RuntimeError('Échec DECIMER : '+str(exc)[:240]) from exc
    finally:
        if filename and os.path.exists(filename):os.remove(filename)
