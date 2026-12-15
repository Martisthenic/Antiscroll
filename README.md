# Antiscroll · TAGE MAGE & TOEIC

Application d'entraînement mobile (un seul fichier `index.html`, données stockées sur l'appareil).

**App en ligne :** https://martisthenic.github.io/Antiscroll/

## Contenu
- `index.html` : l'application (à installer sur l'écran d'accueil depuis Safari → Partager → « Sur l'écran d'accueil »).
- `sw.js` : permet l'ouverture hors connexion.
- `packs/` : packs de questions à importer dans l'onglet **Données** de l'app.
- `audio/` : MP3 TOEIC générés automatiquement (ne pas modifier à la main).
- `generate_audio.py` : script edge-tts utilisé par la génération automatique.

## Ajouter un pack avec audio
Dépose un nouveau fichier `.json` dans `packs/` : la tâche « Générer les MP3 TOEIC » (onglet **Actions**)
crée les MP3 manquants dans `audio/` puis republie le site. Importe ensuite le pack dans l'app.

## Comptes (Firebase)
- `config.js` : configuration Firebase + adresse de l'admin.
- `firestore.rules` : règles de sécurité à coller dans Firebase → Firestore → Règles.
- `vendor/firebase/` : SDK Firebase 13.5.1 (Apache-2.0), servi localement.
