# Release 2.96.133 sur GitHub, dans l'ordre

## 1. Le code
Dans le dossier `wanderer_cad/` du dépôt (Add file > Upload files), envoie les **6 fichiers** du dossier `wanderer_cad` de ce paquet :
`__init__.py`, `base.py`, `blender_manifest.toml`, `gumball_handles.py`, `icons.py`, `registration.py`. Rien à supprimer.

## 2. Le changelog
À la racine du dépôt, envoie `CHANGELOG.md` (la section 2.96.133 est ajoutée en tête, celle de la 2.96.132 reste en dessous).
Le README ne change pas.

Message de commit proposé : `Wanderer CAD 2.96.133`

## 3. La release
Releases > Draft a new release :
- Tag : `v2.96.133` (Create new tag) ; Title : `Wanderer CAD 2.96.133`
- Texte : le contenu de `release-notes-github.md`
- Fichiers : `release/wanderer-2.96.133.zip` (et, si tu veux, rejoindre `wanderer_themes-1.0.0.zip`, inchangé)
- Publish release

## 4. Après
Réponds à l'issue #58 (brouillon déjà rédigé) et ferme-la.
