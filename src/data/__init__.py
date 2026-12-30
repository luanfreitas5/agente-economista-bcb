"""Ingestão de dados do BCB (bronze → silver → gold).

Módulos: ``client`` (HTTP com retry), ``cache`` (snapshots imutáveis), ``sources`` (SGS e
Focus), ``repository`` (acesso validado) e ``pipeline`` (ingestão completa).
"""
