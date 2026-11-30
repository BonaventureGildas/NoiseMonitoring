## NoiseMonitoring - client Windows

Capteur sonore : votre micro mesure le niveau de bruit (en dBFS, niveau relatif) et l'envoie au serveur de l'equipe.

### Utilisation
1. Telechargez **NoiseMonitoring.exe** (ci-dessous) et double-cliquez dessus.
2. Windows SmartScreen peut afficher *"Windows a protege votre ordinateur"* : le programme n'est pas signe. Cliquez sur **Informations complementaires** puis **Executer quand meme**.
3. Au premier lancement : saisissez la **cle d'acces** donnee par l'equipe (elle est memorisee), donnez un **nom a votre PC** (il apparaitra dans Grafana), puis faites du bruit (parlez, tapez dans les mains) pendant le test des micros et choisissez le micro.
4. Une mesure s'affiche chaque seconde. **Ctrl+C** pour arreter.

Le premier envoi peut prendre jusqu'a 1 minute (le serveur gratuit se reveille).

### Notes vocales (facultatif)
`NoiseMonitoring.exe --voice-notes` : la parole detectee est transcrite **en texte sur votre PC** et seul le texte est envoye (conserve 30 jours). Le son n'est envoye que si vous ajoutez `--voice-audio` (extrait de 12 s maximum, conserve 7 jours). Un accord explicite (`OUI`) est demande a chaque lancement ; prevenez les personnes autour de vous.

### Problemes courants
- *Aucun micro ne capte de son* : Parametres Windows > Confidentialite > Microphone > autoriser les applications de bureau ; verifiez que le micro n'est pas coupe.
- Casque Bluetooth : ses entrees "mains libres" sont ignorees ; utilisez `--mic NOM` si c'est votre seul micro.
- Changer de micro : `NoiseMonitoring.exe --select-mic`. Tout reinitialiser : `NoiseMonitoring.exe --reset`.
- Configuration enregistree dans `%APPDATA%\NoiseMonitoring\config.json`.

### Verifier le fichier (facultatif)
```powershell
Get-FileHash .\NoiseMonitoring.exe -Algorithm SHA256
```
Comparez avec le contenu de `NoiseMonitoring.exe.sha256`.
