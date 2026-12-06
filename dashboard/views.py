from datetime import timedelta

from django.contrib import messages
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import Avg, Count, OuterRef, Q, Subquery
from django.db.models.functions import TruncDate
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic import (
    CreateView, DeleteView, ListView, TemplateView, UpdateView,
)

from accounts.models import User
from candidatures.models import Candidature, NoteIA
from entretiens.models import Entretien
from matching.models import MatchScore
from offres.models import Offre

from .forms import (
    CandidatureStatutForm, OffreForm, UtilisateurCreationForm, UtilisateurModificationForm,
)
from .mixins import ListeFiltreeMixin, StaffRequiredMixin

NB_JOURS_GRAPHIQUE = 14


# --- Page d'accueil : statistiques -----------------------------------------------


class AccueilView(StaffRequiredMixin, TemplateView):
    template_name = "dashboard/accueil.html"

    @staticmethod
    def _compte_par_jour(queryset, champ, jours):
        lignes = (
            queryset.filter(**{f"{champ}__date__gte": jours[0]})
            .annotate(jour=TruncDate(champ))
            .order_by()
            .values("jour")
            .annotate(n=Count("id"))
        )
        par_jour = {ligne["jour"]: ligne["n"] for ligne in lignes}
        return [par_jour.get(jour, 0) for jour in jours]

    def get_context_data(self, **kwargs):
        contexte = super().get_context_data(**kwargs)

        aujourdhui = timezone.localdate()
        jours = [aujourdhui - timedelta(days=i) for i in range(NB_JOURS_GRAPHIQUE - 1, -1, -1)]

        libelles_statut = dict(Candidature.Statut.choices)
        par_statut = {
            ligne["statut"]: ligne["n"]
            for ligne in Candidature.objects.order_by().values("statut").annotate(n=Count("id"))
        }
        top_offres = list(
            Offre.objects.annotate(n=Count("candidatures"))
            .filter(n__gt=0)
            .order_by("-n", "-date_publication")[:5]
        )

        contexte.update(
            nb_candidats=User.objects.filter(user_type=User.UserType.CANDIDAT).count(),
            nb_recruteurs=User.objects.filter(user_type=User.UserType.RECRUTEUR).count(),
            nb_offres=Offre.objects.count(),
            nb_offres_ouvertes=Offre.objects.filter(statut=Offre.Statut.OUVERTE).count(),
            nb_candidatures=Candidature.objects.count(),
            nb_entretiens=Entretien.objects.count(),
            nb_entretiens_a_venir=Entretien.objects.filter(
                statut__in=Entretien.STATUTS_ACTIFS, fin__gt=timezone.now()
            ).count(),
            match_moyen=MatchScore.objects.aggregate(m=Avg("score"))["m"],
            note_ia_moyenne=NoteIA.objects.aggregate(m=Avg("note_globale"))["m"],
            derniers_inscrits=User.objects.order_by("-date_joined")[:5],
            top_offres=top_offres,
            donnees_graphiques={
                "jours": [jour.strftime("%d/%m") for jour in jours],
                "inscriptions": self._compte_par_jour(User.objects.all(), "date_joined", jours),
                "candidatures": self._compte_par_jour(
                    Candidature.objects.all(), "date_candidature", jours
                ),
                "statuts": {
                    "labels": [libelles_statut[s] for s in libelles_statut],
                    "valeurs": [par_statut.get(s, 0) for s in libelles_statut],
                },
                "top_offres": {
                    "labels": [o.titre[:35] for o in top_offres],
                    "valeurs": [o.n for o in top_offres],
                },
            },
        )
        return contexte


# --- Utilisateurs ----------------------------------------------------------------


class UtilisateursQuerysetMixin:
    def get_queryset(self):
        queryset = User.objects.all().order_by("-date_joined")
        if not self.request.user.is_superuser:
            # Un administrateur simple ne gère pas les super-utilisateurs.
            queryset = queryset.filter(is_superuser=False)
        return queryset


class ActeurFormMixin:
    """Transmet l'administrateur connecté au formulaire (règles sur les droits)."""

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["acteur"] = self.request.user
        return kwargs


class UtilisateurListView(StaffRequiredMixin, ListeFiltreeMixin, UtilisateursQuerysetMixin, ListView):
    template_name = "dashboard/utilisateurs_liste.html"
    context_object_name = "utilisateurs"

    def get_queryset(self):
        queryset = super().get_queryset()
        q = self.request.GET.get("q", "").strip()
        type_ = self.request.GET.get("type", "")
        if q:
            queryset = queryset.filter(
                Q(username__icontains=q)
                | Q(email__icontains=q)
                | Q(first_name__icontains=q)
                | Q(last_name__icontains=q)
            )
        if type_ == "admin":
            queryset = queryset.filter(is_staff=True)
        elif type_ in dict(User.UserType.choices):
            queryset = queryset.filter(user_type=type_)
        return queryset

    def get_context_data(self, **kwargs):
        contexte = super().get_context_data(**kwargs)
        contexte["type"] = self.request.GET.get("type", "")
        return contexte


class UtilisateurCreateView(
    StaffRequiredMixin, ActeurFormMixin, SuccessMessageMixin, CreateView
):
    model = User
    form_class = UtilisateurCreationForm
    template_name = "dashboard/formulaire.html"
    success_url = reverse_lazy("dashboard:utilisateurs")
    success_message = "Utilisateur créé."
    extra_context = {"titre": "Nouvel utilisateur", "retour": reverse_lazy("dashboard:utilisateurs")}


class UtilisateurUpdateView(
    StaffRequiredMixin, ActeurFormMixin, UtilisateursQuerysetMixin, SuccessMessageMixin, UpdateView
):
    form_class = UtilisateurModificationForm
    template_name = "dashboard/formulaire.html"
    success_url = reverse_lazy("dashboard:utilisateurs")
    success_message = "Utilisateur mis à jour."
    extra_context = {"titre": "Modifier l'utilisateur", "retour": reverse_lazy("dashboard:utilisateurs")}


class UtilisateurDeleteView(StaffRequiredMixin, UtilisateursQuerysetMixin, DeleteView):
    template_name = "dashboard/confirmation_suppression.html"
    success_url = reverse_lazy("dashboard:utilisateurs")
    extra_context = {
        "titre": "Supprimer l'utilisateur",
        "avertissement": "Ses offres, candidatures et profils seront supprimés avec lui.",
        "retour": reverse_lazy("dashboard:utilisateurs"),
    }

    def form_valid(self, form):
        cible = self.object
        if cible.pk == self.request.user.pk:
            messages.error(self.request, "Vous ne pouvez pas supprimer votre propre compte.")
            return redirect(self.success_url)
        autres_superusers = User.objects.filter(is_superuser=True).exclude(pk=cible.pk)
        if cible.is_superuser and not autres_superusers.exists():
            messages.error(self.request, "Impossible de supprimer le dernier super-utilisateur.")
            return redirect(self.success_url)
        messages.success(self.request, "Utilisateur supprimé.")
        return super().form_valid(form)


# --- Offres ----------------------------------------------------------------------


class OffreListView(StaffRequiredMixin, ListeFiltreeMixin, ListView):
    template_name = "dashboard/offres_liste.html"
    context_object_name = "offres"

    def get_queryset(self):
        queryset = (
            Offre.objects.select_related("recruteur__recruteur_profile")
            .annotate(nb_candidatures=Count("candidatures"))
            .order_by("-date_publication")
        )
        q = self.request.GET.get("q", "").strip()
        statut = self.request.GET.get("statut", "")
        if q:
            queryset = queryset.filter(
                Q(titre__icontains=q)
                | Q(recruteur__username__icontains=q)
                | Q(recruteur__recruteur_profile__entreprise__icontains=q)
            )
        if statut in dict(Offre.Statut.choices):
            queryset = queryset.filter(statut=statut)
        return queryset

    def get_context_data(self, **kwargs):
        contexte = super().get_context_data(**kwargs)
        contexte["statut"] = self.request.GET.get("statut", "")
        contexte["statuts"] = Offre.Statut.choices
        return contexte


class OffreCreateView(StaffRequiredMixin, SuccessMessageMixin, CreateView):
    model = Offre
    form_class = OffreForm
    template_name = "dashboard/formulaire.html"
    success_url = reverse_lazy("dashboard:offres")
    success_message = "Offre créée."
    extra_context = {"titre": "Nouvelle offre", "retour": reverse_lazy("dashboard:offres")}


class OffreUpdateView(StaffRequiredMixin, SuccessMessageMixin, UpdateView):
    model = Offre
    form_class = OffreForm
    template_name = "dashboard/formulaire.html"
    success_url = reverse_lazy("dashboard:offres")
    success_message = "Offre mise à jour."
    extra_context = {"titre": "Modifier l'offre", "retour": reverse_lazy("dashboard:offres")}


class OffreDeleteView(StaffRequiredMixin, DeleteView):
    model = Offre
    template_name = "dashboard/confirmation_suppression.html"
    success_url = reverse_lazy("dashboard:offres")
    extra_context = {
        "titre": "Supprimer l'offre",
        "avertissement": "Les candidatures et scores liés à cette offre seront supprimés.",
        "retour": reverse_lazy("dashboard:offres"),
    }

    def form_valid(self, form):
        messages.success(self.request, "Offre supprimée.")
        return super().form_valid(form)


# --- Candidatures ----------------------------------------------------------------


class CandidatureListView(StaffRequiredMixin, ListeFiltreeMixin, ListView):
    template_name = "dashboard/candidatures_liste.html"
    context_object_name = "candidatures"

    def get_queryset(self):
        score_matching = MatchScore.objects.filter(
            candidat=OuterRef("candidat"), offre=OuterRef("offre")
        ).values("score")[:1]
        queryset = (
            Candidature.objects.select_related("candidat", "offre", "note_ia")
            .annotate(score_matching=Subquery(score_matching))
            .order_by("-date_candidature")
        )
        q = self.request.GET.get("q", "").strip()
        statut = self.request.GET.get("statut", "")
        offre = self.request.GET.get("offre", "")
        if q:
            queryset = queryset.filter(
                Q(candidat__username__icontains=q)
                | Q(candidat__first_name__icontains=q)
                | Q(candidat__last_name__icontains=q)
                | Q(candidat__email__icontains=q)
                | Q(offre__titre__icontains=q)
            )
        if statut in dict(Candidature.Statut.choices):
            queryset = queryset.filter(statut=statut)
        if offre.isdigit():
            queryset = queryset.filter(offre_id=int(offre))
        return queryset

    def get_context_data(self, **kwargs):
        contexte = super().get_context_data(**kwargs)
        contexte["statut"] = self.request.GET.get("statut", "")
        contexte["offre_filtre"] = self.request.GET.get("offre", "")
        contexte["statuts"] = Candidature.Statut.choices
        contexte["offres"] = Offre.objects.order_by("titre")
        return contexte


class CandidatureUpdateView(StaffRequiredMixin, SuccessMessageMixin, UpdateView):
    model = Candidature
    form_class = CandidatureStatutForm
    template_name = "dashboard/formulaire.html"
    success_url = reverse_lazy("dashboard:candidatures")
    success_message = "Statut de la candidature mis à jour."
    extra_context = {
        "titre": "Modifier le statut de la candidature",
        "retour": reverse_lazy("dashboard:candidatures"),
    }


class CandidatureDeleteView(StaffRequiredMixin, DeleteView):
    model = Candidature
    template_name = "dashboard/confirmation_suppression.html"
    success_url = reverse_lazy("dashboard:candidatures")
    extra_context = {
        "titre": "Supprimer la candidature",
        "avertissement": "Les réponses et la note IA associées seront supprimées.",
        "retour": reverse_lazy("dashboard:candidatures"),
    }

    def form_valid(self, form):
        messages.success(self.request, "Candidature supprimée.")
        return super().form_valid(form)
