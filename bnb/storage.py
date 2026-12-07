"""Fichiers statiques de production : noms avec empreinte et compression (whitenoise).

Les bibliothèques fournies (Leaflet) annoncent une carte source (.map) qui n'est pas
livrée avec BNB ; on n'essaie donc pas de réécrire ces références.
"""
from whitenoise.storage import CompressedManifestStaticFilesStorage


def _sans_cartes_source(patterns):
    out = []
    for ext, regles in patterns:
        garde = tuple(r for r in regles
                      if 'sourceMappingURL' not in (r[0] if isinstance(r, tuple) else r))
        out.append((ext, garde))
    return tuple(out)


class Statiques(CompressedManifestStaticFilesStorage):
    manifest_strict = False
    patterns = _sans_cartes_source(CompressedManifestStaticFilesStorage.patterns)
