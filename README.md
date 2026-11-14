# NoiseMonitoring

## 1. Présentation du projet

**NoiseMonitoring** est une application de surveillance et d'analyse du niveau sonore conçue dans le cadre d'un projet académique de Big Data.

Elle permet de collecter des mesures sonores à partir des microphones des ordinateurs, de simuler plusieurs capteurs virtuels, de stocker les données dans **Apache Cassandra** et de visualiser leur évolution à travers **Grafana**.

Le projet met particulièrement l'accent sur la gestion de données massives caractérisées par un flux important d'écritures.

## 2. Problématique

Les systèmes de surveillance sonore peuvent générer un grand volume de données à intervalles réguliers, notamment lorsque plusieurs capteurs fonctionnent simultanément.

Ce projet étudie donc l'utilisation d'Apache Cassandra, une base de données NoSQL distribuée conçue pour assurer une haute disponibilité et supporter des charges d'écriture importantes.

## 3. Objectifs

- Collecter des données sonores en temps réel à partir des microphones.
- Simuler plusieurs capteurs afin de générer un volume important de mesures.
- Traiter les données audio pour obtenir des indicateurs numériques exploitables.
- Stocker les mesures dans Apache Cassandra.
- Effectuer des opérations de lecture et d'écriture.
- Évaluer les performances de Cassandra à travers des benchmarks.
- Visualiser les données collectées avec Grafana.
- Étudier le comportement d'une architecture orientée vers les écritures intensives.

## 4. Technologies utilisées

| Technologie | Rôle |
|---|---|
| Python | Langage de développement |
| NumPy | Traitement numérique des signaux audio |
| SoundDevice | Capture audio |
| Apache Cassandra | Stockage distribué des mesures |
| Cassandra Python Driver | Communication avec Cassandra |
| DataStax Astra DB | Hébergement de la base Cassandra distante |
| Grafana | Visualisation des données |
| Pytest | Tests automatisés |
| Git et GitHub | Gestion de versions et collaboration |

## 5. Architecture du projet

Le projet adopte une organisation modulaire inspirée de la Clean Architecture afin de séparer les responsabilités.

```text
NoiseMonitoring/
│
├── src/
│   ├── capture/
│   │   ├── microphone.py
│   │   └── audio_processor.py
│   │
│   ├── domain/
│   │   ├── entities/
│   │   │   └── noise_measurement.py
│   │   └── interfaces/
│   │       └── noise_repository.py
│   │
│   ├── application/
│   │   ├── services/
│   │   │   ├── noise_collection_service.py
│   │   │   └── noise_query_service.py
│   │   └── use_cases/
│   │       ├── collect_noise.py
│   │       └── get_noise_history.py
│   │
│   ├── infrastructure/
│   │   ├── database/
│   │   │   ├── cassandra_connection.py
│   │   │   ├── cassandra_noise_repository.py
│   │   │   └── schema.cql
│   │   ├── simulation/
│   │   │   └── sensor_simulator.py
│   │   └── configuration/
│   │       └── settings.py
│   │
│   └── presentation/
│       └── console/
│           └── menu.py
│
├── scripts/
│   ├── create_schema.py
│   ├── run_collection.py
│   ├── run_simulation.py
│   └── benchmarks/
│       ├── write_benchmark.py
│       ├── read_benchmark.py
│       └── benchmark_report.py
│
├── tests/
├── main.py
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

### Responsabilités des principaux modules

- **Capture :** acquisition et traitement des données audio.
- **Domain :** définition des entités métier et des interfaces.
- **Application :** orchestration des opérations de collecte et de consultation.
- **Infrastructure :** communication avec Cassandra, configuration et simulation des capteurs.
- **Presentation :** interface utilisateur en ligne de commande.
- **Scripts :** exécution de la collecte, de la simulation, de l'initialisation du schéma et des benchmarks.
- **Tests :** vérification du bon fonctionnement des composants.

## 6. Installation et configuration

### 6.1 Prérequis

- Windows, Linux ou macOS.
- Python 3.11.9 recommandé pour l'environnement actuel du projet.
- Git.
- Un compte GitHub ayant accès au dépôt privé.
- Un accès autorisé à la base Astra DB.
- Un microphone pour la collecte réelle des données.
- Docker Desktop si nécessaire pour les expérimentations Cassandra locales.
- Grafana pour la visualisation.

### 6.2 Récupérer le projet depuis GitHub

Chaque membre doit d'abord accepter l'invitation à collaborer sur le dépôt GitHub privé.

Ensuite, ouvrir un terminal et exécuter :

```bash
git clone https://github.com/USERNAME/NoiseMonitoring.git
```

Remplacer `USERNAME` par le nom du propriétaire du dépôt.

Accéder au dossier du projet :

```bash
cd NoiseMonitoring
```

Cette opération récupère le code source et l'historique du projet sans récupérer les fichiers exclus par `.gitignore`, notamment les environnements virtuels et les secrets.

### 6.3 Créer son environnement virtuel

Chaque membre doit créer son propre environnement Python sur son ordinateur.

```bash
py -3.11 -m venv .venv
```

Sous Windows PowerShell, activer l'environnement :

```powershell
.\.venv\Scripts\Activate.ps1
```

Vérifier la version de Python :

```powershell
python --version
```

Résultat attendu :

```text
Python 3.11.9
```

### 6.4 Installer les dépendances

```bash
python -m pip install --upgrade pip
```

```bash
pip install -r requirements.txt
```

Chaque membre possède ainsi son propre environnement de développement indépendant.

### 6.5 Configurer les variables d'environnement

Créer son fichier `.env` à partir du fichier d'exemple :

```powershell
Copy-Item .env.example .env
```

Le fichier `.env` contient les paramètres personnels de connexion et d'identification du capteur.

Exemple pour un membre :

```env
ASTRA_DB_APPLICATION_TOKEN=VOTRE_TOKEN_PERSONNEL
ASTRA_DB_SECURE_CONNECT_BUNDLE=config/secure-connect-noise-monitoring.zip

CASSANDRA_KEYSPACE=noise_monitoring

SENSOR_ID=PC_01
COLLECTION_INTERVAL_SECONDS=1
```

**Important :**

- Chaque membre doit disposer d'un accès autorisé à la base Astra DB.
- Chaque membre doit utiliser ses propres identifiants de connexion, fournis ou autorisés par le responsable de la base.
- Le Secure Connect Bundle doit être téléchargé depuis Astra DB et placé dans le dossier `config/`.
- Le `SENSOR_ID` doit être unique pour chaque ordinateur : PC_01, PC_02, PC_03, etc.
- Le fichier `.env` ne doit jamais être envoyé sur GitHub.

Les identifiants et le Secure Connect Bundle ne sont pas fournis dans le dépôt pour des raisons de sécurité.

### 6.6 Vérifier la connexion à Astra DB

Après avoir configuré le fichier `.env` et placé le Secure Connect Bundle, chaque membre peut tester la connexion :

```powershell
python -c "from src.infrastructure.database.cassandra_connection import cassandra_connection; s=cassandra_connection.connect(); print('Connexion Astra DB réussie !'); cassandra_connection.close()"
```

La connexion doit être opérationnelle avant de commencer les opérations de lecture et d'écriture.

**Attention :** le schéma des tables Cassandra est en cours de conception collective. Le script `scripts/create_schema.py` ne doit pas être exécuté avant validation du schéma par l'équipe.

## 7. Organisation du travail collaboratif avec Git

Afin de limiter les conflits, les membres doivent éviter de travailler directement sur la branche principale.

### Récupérer les dernières modifications

Avant de commencer une tâche :

```bash
git pull origin main
```

Si l'équipe utilise une branche de développement dédiée, récupérer plutôt les modifications de cette branche.

### Créer une branche personnelle

Exemple :

```bash
git checkout -b feature/audio-capture
```

Chaque membre choisit un nom de branche correspondant à la fonctionnalité qu'il développe.

### Enregistrer ses modifications

```bash
git add .
```

```bash
git commit -m "Ajout de la fonctionnalité de capture audio"
```

### Envoyer sa branche sur GitHub

```bash
git push -u origin feature/audio-capture
```

Ensuite, ouvrir une Pull Request sur GitHub pour proposer l'intégration des modifications.

Les modifications seront examinées avant leur fusion dans la branche principale.

## 8. Fonctionnalités prévues

Le développement est organisé autour des fonctionnalités suivantes :

1. Collecte de mesures sonores à partir des microphones.
2. Identification automatique des ordinateurs capteurs.
3. Simulation de capteurs virtuels.
4. Enregistrement des mesures dans Cassandra.
5. Consultation de l'historique des mesures.
6. Benchmark des performances d'écriture.
7. Benchmark des performances de lecture.
8. Visualisation des données avec Grafana.

## 9. Mesures et précision

Les mesures issues des microphones sont des indicateurs numériques du signal sonore, notamment le niveau RMS.

Elles permettent de comparer les variations du niveau sonore, mais ne constituent pas des mesures certifiées en décibels SPL sans microphone étalonné et procédure de calibration adaptée.

## 10. Orientation Big Data

Le projet permet d'étudier plusieurs aspects importants du Big Data :

- **Volume :** génération et stockage d'un grand nombre de mesures.
- **Vélocité :** réception continue de données provenant de plusieurs capteurs.
- **Distribution :** utilisation d'Apache Cassandra pour le stockage distribué.
- **Performance :** évaluation des débits d'écriture et de lecture.
- **Scalabilité :** étude de la capacité du système à supporter une augmentation du nombre de capteurs.

## 11. Équipe du projet

Projet académique réalisé dans le cadre de la formation en Génie Logiciel et Systèmes d'Information (GLSI).

**Établissement :** IAI-Togo.

## 12. Licence

Projet développé à des fins pédagogiques et académiques.