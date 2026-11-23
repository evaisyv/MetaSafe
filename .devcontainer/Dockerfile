FROM mcr.microsoft.com/devcontainers/python:1-3.12-bookworm

# Bibliothèques système utilisées par RDKit/OpenCV et la reconnaissance d'images.
RUN rm -f /etc/apt/sources.list.d/yarn.list
RUN rm -f /etc/apt/sources.list.d/yarn.list
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       libgl1 libglib2.0-0 libgomp1 libsm6 libxext6 libxrender1 \
    && rm -rf /var/lib/apt/lists/*
