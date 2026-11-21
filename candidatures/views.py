from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.decorators import candidat_required, recruteur_required
from offres.models import Offre

from .ai.evaluator import evaluate
from .ai.question_generator import generate_questions
from .models import Candidature, NoteIA, Question, Reponse


@candidat_required
@require_POST
def postuler(request, offre_pk):
    offre = get_object_or_404(Offre, pk=offre_pk, statut=Offre.Statut.OUVERTE)

    candidature, cree = Candidature.objects.get_or_create(
        candidat=request.user, offre=offre
    )

    # Génère les 10 questions de l'offre une seule fois (réutilisées pour
    # tous les candidats suivants).
    if not offre.questions.exists():
        for i, texte in enumerate(generate_questions(offre), start=1):
            Question.objects.create(offre=offre, texte=texte, ordre=i)

    if cree:
        messages.success(request, "Candidature enregistrée. Répondez maintenant aux questions.")
    return redirect("candidatures:repondre", candidature_pk=candidature.pk)


@candidat_required
def repondre_questions(request, candidature_pk):
    candidature = get_object_or_404(
        Candidature, pk=candidature_pk, candidat=request.user
    )
    questions = candidature.offre.questions.all()

    if candidature.questions_repondues:
        messages.info(request, "Vous avez déjà répondu à toutes les questions pour cette offre.")
        return redirect("accounts:dashboard")

    if request.method == "POST":
        for question in questions:
            texte = request.POST.get(f"question_{question.pk}", "").strip()
            if texte:
                Reponse.objects.update_or_create(
                    candidature=candidature, question=question, defaults={"texte": texte}
                )

        if candidature.questions_repondues:
            resultat = evaluate(candidature)
            NoteIA.objects.update_or_create(
                candidature=candidature,
                defaults={
                    "note_globale": resultat["note_globale"],
                    "resume": resultat["resume"],
                    "details": resultat["details"],
                },
            )
            candidature.statut = Candidature.Statut.EVALUEE
            candidature.save(update_fields=["statut"])
            messages.success(
                request,
                "Merci ! Vos réponses ont été transmises. Le recruteur reviendra vers vous.",
            )
            return redirect("accounts:dashboard")
        else:
            messages.warning(request, "Merci de répondre à toutes les questions avant de valider.")

    reponses_existantes = {
        r.question_id: r.texte for r in candidature.reponses.all()
    }

    return render(
        request,
        "candidatures/repondre.html",
        {
            "candidature": candidature,
            "questions": questions,
            "reponses_existantes": reponses_existantes,
        },
    )


@recruteur_required
def candidatures_offre(request, offre_pk):
    offre = get_object_or_404(Offre, pk=offre_pk, recruteur=request.user)
    candidatures = (
        offre.candidatures.select_related("candidat", "note_ia")
        .order_by("-note_ia__note_globale")
    )
    return render(
        request,
        "candidatures/liste_recruteur.html",
        {"offre": offre, "candidatures": candidatures},
    )


@recruteur_required
def candidature_detail(request, candidature_pk):
    candidature = get_object_or_404(
        Candidature, pk=candidature_pk, offre__recruteur=request.user
    )
    note_ia = getattr(candidature, "note_ia", None)
    reponses = candidature.reponses.select_related("question").all()

    if request.method == "POST":
        nouveau_statut = request.POST.get("statut")
        if nouveau_statut in dict(Candidature.Statut.choices):
            candidature.statut = nouveau_statut
            candidature.save(update_fields=["statut"])
            messages.success(request, "Décision enregistrée.")
            return redirect("candidatures:detail", candidature_pk=candidature.pk)

    return render(
        request,
        "candidatures/detail_recruteur.html",
        {"candidature": candidature, "note_ia": note_ia, "reponses": reponses},
    )
