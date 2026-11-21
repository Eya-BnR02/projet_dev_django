"""
Génération des 10 questions posées à chaque candidat pour une offre donnée.

Implémentation actuelle : génération par templates (règles), 100% locale et
sans dépendance externe, pour que le projet tourne "out of the box".

=> C'EST ICI que vous brancherez un vrai modèle pré-entraîné plus tard, par
   exemple avec la librairie `transformers` (Hugging Face) ou un appel à une
   API de LLM : gardez la même signature `generate_questions(offre) -> list[str]`
   (exactement 10 chaînes de caractères) et le reste de l'application n'a rien
   à changer.

Exemple d'intégration future avec un LLM :

    from openai import OpenAI
    client = OpenAI()

    def generate_questions(offre):
        prompt = f\"\"\"Génère exactement 10 questions d'entretien technique et
        comportemental pour évaluer un candidat au poste "{offre.titre}".
        Compétences requises : {offre.competences_requises}.
        Description : {offre.description}
        Réponds avec une question par ligne, sans numérotation.\"\"\"
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
        )
        lignes = response.choices[0].message.content.strip().split("\\n")
        return [l.strip("- ") for l in lignes if l.strip()][:10]
"""

NB_QUESTIONS = 10

# Questions de motivation, posées pour (presque) n'importe quel poste.
QUESTIONS_MOTIVATION = [
    "Pourquoi souhaitez-vous rejoindre ce poste de {titre} au sein de notre entreprise ?",
    "Où vous voyez-vous professionnellement dans 3 ans ?",
]

# Questions comportementales génériques.
QUESTIONS_COMPORTEMENTALES = [
    "Décrivez une situation où vous avez dû résoudre un problème complexe sous contrainte de temps.",
    "Comment organisez-vous votre travail lorsque vous avez plusieurs tâches prioritaires en parallèle ?",
    "Racontez une expérience de travail en équipe qui s'est particulièrement bien (ou mal) passée.",
]

# Gabarits de questions techniques ; {competence} est remplacé par chaque
# compétence requise de l'offre.
GABARITS_TECHNIQUES = [
    "Quelle est votre expérience concrète avec {competence} ? Donnez un exemple de projet.",
    "Comment évalueriez-vous votre niveau de maîtrise de {competence}, et comment l'avez-vous acquis ?",
    "Quel a été le défi technique le plus difficile que vous avez rencontré en utilisant {competence} ?",
]


def generate_questions(offre) -> list[str]:
    """
    Construit 10 questions pour l'offre donnée :
    - des questions techniques dérivées des compétences requises de l'offre,
    - des questions comportementales,
    - des questions de motivation.

    `offre` est une instance de `offres.models.Offre`.
    """
    competences = offre.liste_competences or ["ce poste"]

    # Réservoir de toutes les combinaisons compétence x gabarit possibles,
    # utilisé pour compléter sans jamais répéter deux fois la même question.
    reservoir = [
        gabarit.format(competence=competence)
        for gabarit in GABARITS_TECHNIQUES
        for competence in competences
    ]

    questions: list[str] = []

    # Une question technique par compétence requise (gabarits variés).
    for i, competence in enumerate(competences):
        gabarit = GABARITS_TECHNIQUES[i % len(GABARITS_TECHNIQUES)]
        questions.append(gabarit.format(competence=competence))

    # Puis les questions comportementales et de motivation.
    questions.extend(QUESTIONS_COMPORTEMENTALES)
    questions.extend(q.format(titre=offre.titre) for q in QUESTIONS_MOTIVATION)

    if len(questions) > NB_QUESTIONS:
        return questions[:NB_QUESTIONS]

    # Complète avec des questions techniques supplémentaires non déjà posées.
    for q in reservoir:
        if len(questions) >= NB_QUESTIONS:
            break
        if q not in questions:
            questions.append(q)

    # Filet de sécurité si le réservoir est épuisé (offre avec 1 seule compétence).
    i = 1
    while len(questions) < NB_QUESTIONS:
        questions.append(
            f"Question complémentaire {i} : qu'est-ce qui vous distingue des autres "
            f"candidats pour le poste de {offre.titre} ?"
        )
        i += 1

    return questions[:NB_QUESTIONS]
