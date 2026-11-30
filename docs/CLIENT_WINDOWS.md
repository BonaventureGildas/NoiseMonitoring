# Client Windows NoiseMonitoring

Le client mesure le bruit du micro (dBFS, niveau relatif - jamais des dB SPL) et l'envoie a l'API
(`https://noise-monitoring-api-vdan.onrender.com`). Il ne contient **aucun** identifiant Astra DB.

## Etudiants
Telecharger `NoiseMonitoring.exe` dans l'onglet *Releases*, le lancer. Au premier lancement :
cle d'acces (une fois), **nom du PC** (affiche dans Grafana), micro. Tout est memorise dans
`%APPDATA%\NoiseMonitoring\config.json`.

Options : `--mic NOM` (choisir un micro sans test), `--select-mic`, `--reset`, `--list-devices`,
`--sensor-name NOM`, `--api-url`, `--voice-notes`. Variables avancees : `NOISE_API_URL`, `NOISE_API_KEY`.
Les micros Bluetooth "mains libres" sont ignores au test automatique (ils peuvent bloquer).

## Notes vocales (optionnel, desactive par defaut)
`NoiseMonitoring.exe --voice-notes`
- Le micro detecte la parole, la **transcrit en texte sur le PC** (Vosk, hors ligne) et envoie **le texte
  seulement** : le son n'est ni conserve ni envoye.
- Consentement explicite a chaque lancement (taper `OUI`). Chaque note envoyee s'affiche : `[voix] ...`.
- Au premier usage, un modele francais (~40 Mo) est telecharge dans `%APPDATA%\NoiseMonitoring\models`.
- Textes conserves **30 jours** (TTL Cassandra), 500 caracteres maximum, 10 notes par minute maximum.
- **Avec l'audio** : `NoiseMonitoring.exe --voice-audio` envoie aussi un court extrait WAV (12 s max, ~400 Ko),
  stocke dans Cassandra (type `BLOB`, table `voice_audio_by_note`, **7 jours**). Une table a part, une note par
  partition : jamais de partition qui grossit (Astra : 10 Mo max par valeur, alerte a 100 Mo par partition).
  Ecoute : dans le tableau Grafana, cliquer sur l'identifiant de la note (le pont sert le WAV a `localhost:8085`).
- Prevenir les personnes presentes : la parole des autres peut etre captee.

## Cote serveur (une seule fois)
1. Creer les tables : `python scripts\setup_schema.py` (apercu) puis `python scripts\setup_schema.py --apply`
   (`voice_notes_by_sensor_day` et `voice_audio_by_note`).
2. Dans `src/presentation/api.py`, **apres** la definition de `verify_api_key` :
   ```python
   from src.presentation.voice_notes_api import build_voice_router
   app.include_router(build_voice_router(lambda: session, verify_api_key))
   ```
3. Commit, push : Render redeploie. Le pont Grafana (`python scripts\grafana_bridge.py`) expose `/voice-notes`.

## Tester sans exe (Python)
```powershell
python -m pip install -r requirements-client.txt
python scripts\noise_client.py
```

## Construire l'exe (Windows, Python 3.11/3.12)
```powershell
.\scripts\build_client.ps1          # dist\NoiseMonitoring.exe + .sha256
.\scripts\build_client.ps1 -OneDir  # repli : dossier + zip si l'extraction du .exe echoue
```
PyInstaller ne compile pas depuis Linux/macOS : build sur Windows ou via GitHub Actions.

## Publier une Release
```powershell
git tag v1.1.0
git push origin v1.1.0
```
Le workflow `release-client.yml` teste, compile, puis publie `NoiseMonitoring.exe` et son SHA-256.

## Problemes connus
- SmartScreen / antivirus : exe non signe -> *Informations complementaires > Executer quand meme*.
- `Failed to extract numpy.libs...dll` : disque/TEMP plein ou antivirus -> liberer de la place, ou utiliser `-OneDir`.
- Serveur lent au premier envoi : Render gratuit se reveille (~1 min). Base Astra gratuite : elle s'endort
  apres quelques jours sans usage (la reveiller dans la console Astra avant la demonstration).
- Cle refusee (401) : le client oublie la cle et la redemande au prochain lancement.
