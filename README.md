# NoiseMonitoring

Projet universitaire Big Data : chaque ordinateur est un **capteur sonore** (micro → RMS → niveau relatif en dBFS) qui écrit ses mesures dans **Apache Cassandra** (DataStax Astra DB Serverless). Des capteurs virtuels permettent de générer un fort volume d'écritures et de mesurer les performances. Les ordinateurs peuvent aussi envoyer des **notes vocales** (texte transcrit + extrait audio facultatif), stockées dans Cassandra.

## Télécharger le client Windows

**[Télécharger NoiseMonitoring.exe (dernière version)](https://github.com/BonaventureGildas/NoiseMonitoring/releases/latest)**

Sur la page, section **Assets**, cliquer sur `NoiseMonitoring.exe` (le fichier `NoiseMonitoring.exe.sha256` contient son empreinte SHA-256). Ne pas prendre « Source code (zip) », qui contient seulement le code.

1. Récupérer auprès de l'administrateur **sa clé d'accès personnelle**.
2. Le navigateur peut afficher « n'est pas fréquemment téléchargé » : l'exécutable n'est pas signé numériquement. Ouvrir la liste des téléchargements, `…` puis **Conserver**, **Afficher plus**, **Conserver quand même**.
3. Facultatif : vérifier l'empreinte avec `Get-FileHash .\NoiseMonitoring.exe -Algorithm SHA256` et la comparer au fichier `.sha256`.
4. Lancer `NoiseMonitoring.exe`. Si Windows affiche « Windows a protégé votre ordinateur » : **Informations complémentaires**, puis **Exécuter quand même**.
5. Au premier lancement : saisir la clé, choisir le **nom du PC** (il apparaîtra dans Grafana), laisser le programme tester les micros. Le premier démarrage peut prendre jusqu'à 1 minute si le serveur Render dormait.

Options utiles (PowerShell, dans le dossier du fichier) :

```powershell
.\NoiseMonitoring.exe --list-devices          # liste les micros
.\NoiseMonitoring.exe --mic "NOM"             # impose un micro (utile avec un casque Bluetooth)
.\NoiseMonitoring.exe --reset                 # oublie la clé, le micro et le nom
.\NoiseMonitoring.exe --voice-notes           # notes vocales (texte), avec consentement
.\NoiseMonitoring.exe --voice-audio           # notes vocales avec extrait audio, avec consentement
.\NoiseMonitoring.exe --selftest              # vérifie l'exécutable
```

Détails dans `docs/CLIENT_WINDOWS.md`. Le programme ne contient **aucun identifiant Astra** : il envoie ses mesures à l'API Render avec la clé de l'étudiant.

## Notes vocales

- Option **désactivée par défaut**, activée avec `--voice-notes` ou `--voice-audio`, et seulement après avoir tapé `OUI` à chaque lancement (consentement explicite).
- La parole est détectée automatiquement (énergie du signal), puis **transcrite localement** (Vosk, modèle français de ~40 Mo téléchargé au premier usage dans `%APPDATA%\NoiseMonitoring\models`). Rien n'est envoyé à un service externe de reconnaissance.
- Le texte est stocké dans `voice_notes_by_sensor_day` (TTL 30 jours). Avec `--voice-audio`, un extrait WAV court (≤ 12 s) est aussi stocké en **BLOB** dans `voice_audio_by_note` (une ligne par note, TTL 7 jours).
- Limite : 10 notes par minute et par PC. Pas d'enregistrement continu.
- La qualité de la transcription dépend du micro : un micro faible ou du bruit de fond donnent un texte approximatif.

## Architecture (Clean Architecture simplifiée)

```
src/domain/          entités (NoiseMeasurement, SensorInfo, VoiceNote), contrats de dépôts, buckets   (aucune dépendance externe)
src/application/     services (collecte, simulation, lecture, notes vocales) + cas d'usage
src/capture/         microphone.py, audio_hub.py, audio_processor.py (NumPy : RMS, dBFS), voice_activity.py, transcriber.py (Vosk)
src/infrastructure/  Cassandra (connexion, repositories, schema.cql, schema_manager), client HTTP, identité capteur, simulateur
src/presentation/    API FastAPI, routes vocales, pont Grafana, client console (client_app.py)
src/bootstrap.py     SEUL point de branchement sur cassandra_connection.py
```

Flux : `PC (client) → API FastAPI (Render) → Astra DB (Cassandra)` ; `Grafana → pont HTTP local → Astra DB`.

## Prérequis et installation (développeur, PowerShell)

```powershell
python --version                      # 3.11.x
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Configuration développeur

- `.env` : token Astra DB uniquement pour les composants serveur/outils locaux qui accèdent directement à Astra DB. Ne jamais le distribuer.
- `config/secure-connect-noise-monitoring.zip` : Secure Connect Bundle, serveur uniquement, jamais commité ni distribué.
- En production, l'API est déployée sur Render : `https://noise-monitoring-api-vdan.onrender.com`.
- Sur Render, `NOISE_API_KEYS` contient les clés individuelles autorisées, séparées par des virgules (7 maximum utilisées dans ce projet). Une clé retirée de cette variable est révoquée après redémarrage du service. `NOISE_API_KEY` reste accepté pour compatibilité.
- Pour lancer l'API localement : `python -m uvicorn src.presentation.api:app --host 127.0.0.1 --port 8000`, avec `NOISE_API_KEYS` dans `.env`.
- Côté client, les variables `NOISE_API_URL` et `NOISE_API_KEY` **l'emportent** sur la configuration enregistrée et sur `--api-url` : ne pas les laisser définies dans le terminal pour viser Render.
- Délais de connexion Astra réglables : `CASSANDRA_CONNECT_TIMEOUT_S` (30 s par défaut) et `CASSANDRA_CONNECT_ATTEMPTS` (3).
- Ne jamais mettre une clé API, le token Astra DB ou le Secure Connect Bundle dans Git, dans le code de l'exécutable ou dans un fichier distribué.
- Vérifier : `git check-ignore -v .env config/secure-connect-noise-monitoring.zip`.

## Construire et publier le client (développeur)

Le workflow GitHub Actions `.github/workflows/release-client.yml` construit l'exécutable sur Windows (Python 3.11, PyInstaller), lance les tests et l'auto-test, puis attache `NoiseMonitoring.exe` et son empreinte à la Release.

```powershell
git tag v1.1.0
git push origin v1.1.0       # déclenche la construction et la publication
```

Construction locale (Windows) : `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` puis `.\scripts\build_client.ps1`. L'exécutable ne se construit pas depuis Linux ni macOS.

**Sécurité :** une clé saisie par l'utilisateur n'est pas intégrée dans le binaire, mais reste une information que son détenteur peut récupérer et partager. Les clés individuelles et révocables limitent l'impact d'une fuite ; ce n'est pas un système d'identité forte. Pour un déploiement à grande échelle, prévoir un enrôlement des appareils avec des jetons courts renouvelables.

## Utilisation développeur

```powershell
python scripts/setup_schema.py                 # dry-run : affiche CREATE/ALTER nécessaires, ne modifie rien
python scripts/setup_schema.py --apply         # exécute (jamais de DROP)
python main.py                                 # menu interactif local avec Cassandra
python scripts/run_collection.py --list-devices
python scripts/run_collection.py --duration 60 # micro réel via API HTTP
python scripts/run_simulation.py --sensors 20 --rounds 30 --workers 8
python scripts/noise_client.py --voice-audio   # client complet depuis les sources
```

## Tests

```powershell
python -m pytest                    # unitaires : sans Internet ni token (fausse session Cassandra)
python -m pytest -m integration     # intégration Astra DB réelle (écrit 1 mesure "sim-integration-test")
```

## Benchmarks

```powershell
python scripts/benchmarks/write_benchmark.py --database astra --sensors 20 --rounds 50 --workers 16
python scripts/benchmarks/read_benchmark.py  --database astra --iterations 30
python scripts/benchmarks/benchmark_report.py     # -> results/benchmark_report.md
```
`--database` est une étiquette que vous indiquez (astra ou local) : le script ne peut pas le deviner. Les rapports ne contiennent que des valeurs mesurées. Une mesure = 2 INSERT (une par table historique). Le « délai » `received_at - measured_at` est exact en simulation sur une seule machine ; avec plusieurs ordinateurs il dépend de la synchronisation des horloges.

## Visualisation Grafana

Grafana n'a pas de connecteur Cassandra officiel : un petit **pont HTTP** (`scripts/grafana_bridge.py`) lit Astra DB et expose du JSON au plugin Infinity.

```powershell
docker compose -f docker-compose.grafana.yml up -d     # Grafana sur http://localhost:3001
python scripts\grafana_bridge.py                       # pont sur http://localhost:8085 (fenêtre dédiée)
```

Le dashboard `grafana/dashboards/noise.json` est provisionné automatiquement : une courbe par ordinateur (légende `identifiant (hostname)`, nom visible au survol) pour le niveau en dBFS et le RMS, et un tableau **Notes vocales** avec un lien **▶ Écouter** qui rejoue l'extrait audio stocké dans Cassandra. Choisir la période « Last 15 minutes ». L'export CSV reste disponible : `python scripts/export_csv.py --hours 6`.

## Vérifier les données dans Cassandra (CQL Console d'Astra)

```sql
SELECT sensor_id, hostname, last_seen, last_noise_level FROM sensors_by_id;
SELECT * FROM noise_by_sensor_day WHERE sensor_id='sim-sensor-000' AND day='2026-11-23' LIMIT 10;
SELECT * FROM noise_by_time_bucket WHERE day='2026-11-23' AND bucket_start='2026-11-23 12:40:00+0000' LIMIT 10;
SELECT measured_at, transcript, confidence FROM voice_notes_by_sensor_day WHERE sensor_id='Gildas-afe8' AND day='2026-11-30';
SELECT note_id, ttl(audio), writetime(audio) FROM voice_audio_by_note LIMIT 5;
```
(Remplacez identifiant, date et heure par ceux de la démo.)

## Modélisation et compromis

- `sensors_by_id` : registre des capteurs.
- `noise_by_sensor_day` (partition capteur+jour) : historique d'un capteur ; ≤ 86 400 lignes/jour à 1 mesure/s.
- `noise_by_time_bucket` (partition jour+tranche de 10 min) : vue globale ; ~600 lignes par capteur et par tranche à 1 mesure/s.
- `voice_notes_by_sensor_day` (partition capteur+jour, tri par heure décroissante, TTL 30 jours) : texte des notes d'un capteur.
- `voice_audio_by_note` (partition `note_id`, TTL 7 jours) : un extrait WAV par ligne, donc jamais de partition qui grossit (limites Astra : 10 Mo par valeur, avertissement à 100 Mo par partition).
- Les mesures sont dupliquées (dénormalisation) : écriture plus coûteuse, lectures par clé de partition, sans `ALLOW FILTERING`.
- **Les écritures multiples ne sont pas atomiques.** Chaque INSERT échoué est retenté une fois ; sinon `PartialWriteError` indique la table en défaut. Les INSERT sont idempotents : rappeler `save_measurement` répare l'incohérence. Pour les notes vocales, l'audio est écrit avant le texte, et la note est idempotente grâce à son `note_id`.

## Niveau sonore : à expliquer

`noise_level` = `20·log10(RMS)` en **dBFS** (0 = pleine échelle numérique, silence ≈ -100). C'est un niveau **relatif**, dépendant du micro et des réglages Windows. Ce n'est pas du dB SPL (il faudrait un étalonnage avec un sonomètre).

## Limites

Pas d'étalonnage acoustique ; données simulées dans la même base que les réelles (identifiables par le préfixe `sim-` et l'IP 198.18.x.x) ; horloges non synchronisées entre PC ; lecture « dernières mesures » limitée à une fenêtre de temps (6 h) ; transcription vocale approximative avec un micro faible ou bruyant ; exécutable non signé (avertissement du navigateur et de SmartScreen) ; offre Render gratuite : démarrage à froid d'environ une minute.