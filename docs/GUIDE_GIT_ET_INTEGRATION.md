# Guide d'intégration et de Git — RecrutIA

## 1. Ce qui était cassé dans le projet reçu, et ce qui a été fait

| # | Problème constaté | Correction |
|---|---|---|
| 1 | L'app `entretiens` (visio de Dhia) n'était pas dans `INSTALLED_APPS` ni dans `urls.py` → **aucune page**, et ses tests plantaient à l'import | App branchée + route `/entretiens/` |
| 2 | `channels` et `daphne` absents de `requirements.txt`, pas de `ASGI_APPLICATION`, pas de `CHANNEL_LAYERS` → le **WebSocket de la visio ne pouvait pas démarrer** | Dépendances, `settings.py`, nouveau `asgi.py` (HTTP + WebSocket), `daphne` en 1er dans `INSTALLED_APPS` |
| 3 | `PRIVATE_MEDIA_ROOT` non défini → plantage dès qu'on touche au modèle `Entretien` | Défini (`private_media/`, hors `media/` donc sans URL publique) |
| 4 | **Aucun CSS** pour la salle de visio (`.visio-stage`, vidéo locale, badge REC…) | Ajouté dans `static/css/modules.css` |
| 5 | Aucun bouton pour planifier un entretien ni pour rejoindre la salle | Bouton « Planifier un entretien » (fiche candidature), « Rejoindre » (liste + détail) |
| 6 | La page « Offres recommandées » d'Amine n'avait **aucun lien** dans l'interface | Lien « Recommandations » dans la barre (candidats) + bouton sur le tableau de bord |
| 7 | Deux modèles `Entretien` incompatibles (Dhia / calendrier d'Eya) | **Un seul modèle** : `entretiens/models.py` + migration `0002` qui conserve les données existantes (`date_prevue`→`debut`, `planifie`→`confirme`) |
| 8 | Le dashboard d'Amine ne connaissait pas le rôle « admin » ni les entretiens | Rôle admin unifié (`is_admin`), tuile « Entretiens », pas d'escalade de privilèges (seul un super-utilisateur crée un admin) |
| 9 | Les tests d'`entretiens` écrivaient dans le vrai dossier `private_media/` | Stockage relu à chaque usage → `override_settings` fonctionne |
| 10 | Le calendrier ne faisait qu'**afficher** : impossible d'y ajouter un rendez-vous (il fallait passer par une candidature) | Bouton « + Nouvel entretien » et clic / glisser sur un créneau libre du calendrier → page `entretiens/nouveau/` (choix du candidat, créneaux suggérés, envoi de la proposition) |

Résultat : `python manage.py test` → **176 tests OK** (252 avec le module réseau social), `makemigrations --check` → rien à migrer, et parcours
testés dans un vrai navigateur (2 participants en visio avec caméra simulée, enregistrement, matching avec un vrai CV PDF,
CRUD du dashboard, inscription avec e-mail + SMS, calendrier, notifications).

## 2. Git : comment mettre tout ça sur le dépôt de l'équipe

**Principe : ne JAMAIS pousser ton ancien dossier local.** Il n'a pas la même historique que le dépôt
(Git répondrait `refusing to merge unrelated histories`). On part du dépôt de l'équipe et on y dépose les fichiers fusionnés,
sur une **branche**, puis on fait valider par Dhia et Amine avant de fusionner dans `main`.

### Étape par étape (PowerShell ou terminal PyCharm)

```powershell
# 1. Cloner le dépôt de l'équipe dans un NOUVEAU dossier
git clone https://github.com/Eya-BnR02/projet_dev_django.git projet_dev_django_final
cd projet_dev_django_final

# 2. Créer ta branche
git checkout -b feature/eya-integration

# 3. Copier le contenu du zip PAR-DESSUS (Explorateur Windows : tout sélectionner -> coller -> « Remplacer les fichiers »).
#    Ne touche pas au dossier caché .git. Le zip est un sur-ensemble du dépôt : rien à supprimer.

# 4. Vérifier ce qui change
git status

# 5. Commiter et pousser
git add -A
git commit -m "Intégration : comptes, notifications, calendrier + visio fusionnés, matching/dashboard branchés"
git push -u origin feature/eya-integration
```

Puis sur GitHub : **Compare & pull request** → demander à Dhia et Amine de relire → **Merge**.
(Le dépôt peut rester **privé** : il n'a pas besoin d'être public.)

Dans PyCharm : *File ▸ Open* sur `projet_dev_django_final`, créer un nouveau venv (*Settings ▸ Python Interpreter*),
puis `pip install -r requirements.txt` et `python manage.py migrate`.

### Ce que les coéquipiers font après la fusion dans `main`

```bash
git checkout main
git pull
pip install -r requirements.txt     # channels, daphne, ...
python manage.py migrate            # met à jour LEUR base existante sans rien perdre
python manage.py test               # doit afficher OK
```

### S'ils ont du travail en cours non poussé

```bash
git stash            # met leur travail de côté
git pull
git stash pop        # le récupère ; en cas de conflit, garder les DEUX versions
```

Conflits probables : `recrutement_ia/settings.py`, `recrutement_ia/urls.py`, `templates/base.html`,
`entretiens/models.py`. Dans un conflit, supprimer les lignes `<<<<<<<`, `=======`, `>>>>>>>` en gardant le code des deux côtés.

### Règles d'équipe (à garder)

| Règle | Pourquoi |
|---|---|
| `git pull` avant de commencer, une **branche par fonctionnalité** (`feature/sharaf-feed`) | éviter les conflits |
| `pip install -r requirements.txt` + `migrate` après chaque pull | nouvelles dépendances / tables |
| Deux migrations en conflit → `python manage.py makemigrations --merge` | cas fréquent sur `accounts`/`entretiens` |
| Ne jamais commiter `.env`, `db.sqlite3`, `media/`, `private_media/` | secrets et données perso (déjà dans `.gitignore`) |
| Utiliser `notifier()` pour toute notification (Sharaf : likes, commentaires, abonnements) | cloche + e-mail uniformes |
| Base locale cassée en développement → supprimer `db.sqlite3` puis `migrate` | repartir propre |
