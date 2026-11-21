# RecrutIA — Plateforme de recrutement intelligente (Django)

Template de démarrage pour le projet : réseau social de recrutement avec deux
types de profils (candidat / recruteur) et un module IA qui génère 10
questions par offre et transmet une note au recruteur.

**Toutes les étapes d'installation et d'exécution sont détaillées dans la
conversation qui a fourni ce fichier.** Ce README est un résumé rapide.

## Démarrage rapide

```bash
python -m venv venv
source venv/bin/activate        # Windows : venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
python manage.py makemigrations
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Ouvrez http://127.0.0.1:8000

## Structure du projet

| Dossier | Rôle |
|---|---|
| `accounts/` | Utilisateur personnalisé (candidat/recruteur), profils, inscription/connexion, tableaux de bord |
| `offres/` | Modèle Offre, publication/modification (recruteur), recherche (candidat) |
| `candidatures/` | Candidature, Question, Réponse, NoteIA, et le module `candidatures/ai/` |
| `candidatures/ai/question_generator.py` | Génère les 10 questions par offre (actuellement par règles/templates) |
| `candidatures/ai/evaluator.py` | Évalue les réponses et calcule la note IA (actuellement par règles) |
| `templates/` | Tous les templates HTML (Bootstrap 5 via CDN) |

## Le module IA

La génération des questions et la notation sont actuellement des
**implémentations par règles**, volontairement simples et sans dépendance
externe, pour que le projet fonctionne immédiatement sans clé d'API ni
modèle à télécharger.

Les deux fichiers de `candidatures/ai/` contiennent en commentaire un
exemple d'intégration d'un vrai modèle pré-entraîné (API LLM ou
`sentence-transformers`). Le reste de l'application (vues, templates,
base de données) n'a pas besoin de changer : seules ces deux fonctions
sont à remplacer.

## Aller plus loin

- Remplacer SQLite par PostgreSQL pour la production (variables `DATABASES` dans `recrutement_ia/settings.py`).
- Brancher un vrai modèle IA (Hugging Face `transformers`, `sentence-transformers`, ou une API LLM).
- Ajouter des notifications par email (candidature reçue, décision du recruteur).
- Exposer une API REST avec Django REST Framework si un frontend séparé (Angular/React) est souhaité.
