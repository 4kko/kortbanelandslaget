# Installer le tableau de bord sur le Mac du maître de stage

But : il double-clique sur **Short track** (Bureau ou Applications), sans jamais ouvrir de terminal.
Les mises à jour arrivent seules depuis GitHub à chaque ouverture.

## 1. Mettre le code sur GitHub (sur ton PC, une fois)
1. Sur github.com : **New repository**, par ex. `shorttrack`, **sans** README.
   - Public : le plus simple (le code ne contient aucune donnée d'athlète : `data/`, les Excel
     et les sessions sont exclus par `.gitignore`).
   - Privé : crée aussi un jeton : Settings → Developer settings → *Fine-grained tokens* →
     accès au seul dépôt `shorttrack`, permission **Contents : Read-only**, expiration la plus
     longue possible. Note la date d'expiration : il faudra le renouveler.
2. Dans ce dossier :
   ```
   git remote add origin https://github.com/TON_COMPTE/shorttrack.git
   git push -u origin main
   ```

## 2. Installer sur son Mac (une fois, par toi)
Ouvre **Terminal** sur son Mac (Cmd + Espace, « Terminal ») et colle :

- dépôt public :
  ```
  curl -fsSL https://raw.githubusercontent.com/TON_COMPTE/shorttrack/main/lanceur/installer_mac.sh | bash -s -- TON_COMPTE/shorttrack
  ```
- dépôt privé :
  ```
  curl -fsSL -H "Authorization: Bearer JETON" https://raw.githubusercontent.com/TON_COMPTE/shorttrack/main/lanceur/installer_mac.sh | bash -s -- TON_COMPTE/shorttrack JETON
  ```

Compte 5 à 10 minutes. Ça crée `~/Short track` et l'app **Short track** sur le Bureau et dans Applications.

## 3. Copier les données
Copie le contenu de ton dossier `data/` (clé USB, AirDrop...) dans `~/Short track/data/`,
**sauf** `olympiatoppen_session.json` (ta session personnelle : il se connecte avec son propre
compte via le bouton **Log in**).

## 4. Tester avec lui
Double-clic sur **Short track** → petite fenêtre → le tableau de bord s'ouvre dans Safari/Chrome.
Fais-lui faire une fois : **Log in** (Olympiatoppen) puis **Update logs**, et **Fetch from Sporthive**.
Le mode d'emploi pour lui : `~/Short track/READ ME.txt`.

## Mettre à jour après ton départ
Sur ton PC : modifie, puis
```
git commit -am "ce qui change"
git push
```
Il a la nouvelle version à sa prochaine ouverture. Si `requirements.txt` change, les paquets se
réinstallent seuls (plus long cette fois-là). En cas de souci, demande-lui `~/Short track/journal.txt`
et `journal_serveur.txt`.

Teste toujours avant de pousser : `streamlit run app.py` sur ton PC. Une version cassée sur
GitHub arrive telle quelle chez lui.

## Windows (si besoin un jour)
`python lanceur/construire.py --depot TON_COMPTE/shorttrack --avec-donnees --zip` crée
`dist/Short track.zip`, prêt à décompresser (double-clic sur `Short track.bat`).
