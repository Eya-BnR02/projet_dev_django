from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.models import RecruteurProfile, User
from offres.models import Offre

from . import services
from .forms import CommentaireForm, PublicationForm
from .models import Amitie, Commentaire, Publication, SuiviEntreprise
from .services import ReseauError

PAR_PAGE = 10


# --------------------------------------------------------------------------- petits utilitaires


def _retour(request, defaut):
    """Page où revenir après une action (champ caché `next`), seulement si elle appartient au site."""
    suite = request.POST.get("next", "")
    if suite and url_has_allowed_host_and_scheme(
        suite, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return suite
    return defaut


def _ajax(request):
    return request.headers.get("x-requested-with") == "XMLHttpRequest"


def _message_erreur(erreur):
    return " ".join(erreur.messages) if isinstance(erreur, ValidationError) else str(erreur)


def _contexte_commun(request):
    """Ce dont presque toutes les pages du réseau ont besoin."""
    return {"peut_agir": services.est_membre(request.user)}


# --------------------------------------------------------------------------- fil d'actualité


@login_required
def fil(request):
    contexte = _contexte_commun(request)
    # Un compte administrateur n'a ni amis ni abonnements : on lui montre directement « Découvrir ».
    onglet = request.GET.get("onglet", "reseau" if contexte["peut_agir"] else "decouvrir")
    if onglet not in ("reseau", "decouvrir"):
        onglet = "reseau"

    form = None
    if contexte["peut_agir"]:
        if request.method == "POST":
            form = PublicationForm(request.POST, request.FILES, auteur=request.user)
            if form.is_valid():
                try:
                    services.publier(
                        request.user, form.cleaned_data["contenu"],
                        form.cleaned_data.get("image"), form.cleaned_data["identifies"],
                    )
                except (ReseauError, ValidationError) as erreur:
                    form.add_error(None, _message_erreur(erreur))
                else:
                    messages.success(request, "Publication ajoutée.")
                    return redirect("reseau:fil")
        else:
            form = PublicationForm(auteur=request.user)
    elif request.method == "POST":
        raise PermissionDenied

    qs = services.fil_decouvrir(request.user) if onglet == "decouvrir" else services.fil_reseau(request.user)
    page = Paginator(qs, PAR_PAGE).get_page(request.GET.get("page"))
    contexte.update(
        form=form, onglet=onglet, page=page,
        publications=services.preparer_pour_affichage(page),
        stats=services.statistiques(request.user),
        suggestions_entreprises=services.suggestions_entreprises(request.user) if contexte["peut_agir"] else [],
        suggestions_personnes=services.suggestions_personnes(request.user) if contexte["peut_agir"] else [],
    )
    return render(request, "reseau/fil.html", contexte)


@login_required
def detail(request, pk):
    publication = get_object_or_404(services.publications_annotees(request.user), pk=pk)
    contexte = _contexte_commun(request)
    contexte.update(
        p=publication, detail=True,
        commentaires=publication.commentaires.select_related("auteur").prefetch_related("identifies"),
        form_commentaire=CommentaireForm(),
    )
    return render(request, "reseau/detail.html", contexte)


@login_required
@require_POST
def supprimer_publication(request, pk):
    publication = get_object_or_404(Publication, pk=pk)
    if not services.peut_supprimer_publication(request.user, publication):
        raise PermissionDenied
    publication.delete()
    messages.success(request, "Publication supprimée.")
    return redirect(_retour(request, "reseau:fil"))


# --------------------------------------------------------------------------- likes et commentaires


@login_required
@require_POST
def aimer(request, pk):
    publication = get_object_or_404(Publication, pk=pk)
    try:
        aime, nombre = services.basculer_like(request.user, publication)
    except ReseauError as erreur:
        if _ajax(request):
            return JsonResponse({"erreur": str(erreur)}, status=403)
        messages.error(request, str(erreur))
        return redirect(_retour(request, publication.get_absolute_url()))
    if _ajax(request):
        return JsonResponse({"aime": aime, "nb": nombre})
    return redirect(f"{_retour(request, publication.get_absolute_url())}#pub-{publication.pk}")


@login_required
@require_POST
def commenter(request, pk):
    publication = get_object_or_404(Publication, pk=pk)
    form = CommentaireForm(request.POST)
    retour = _retour(request, "")
    if not form.is_valid():
        messages.error(request, "Le commentaire doit contenir entre 1 et 1000 caractères.")
    else:
        try:
            commentaire = services.commenter(request.user, publication, form.cleaned_data["contenu"])
        except ReseauError as erreur:
            messages.error(request, str(erreur))
        else:
            messages.success(request, "Commentaire ajouté.")
            if not retour:
                return redirect(f"{publication.get_absolute_url()}#commentaire-{commentaire.pk}")
    if retour:
        return redirect(f"{retour}#pub-{publication.pk}")
    return redirect(publication.get_absolute_url())


@login_required
@require_POST
def supprimer_commentaire(request, pk):
    commentaire = get_object_or_404(Commentaire.objects.select_related("publication"), pk=pk)
    if not services.peut_supprimer_commentaire(request.user, commentaire):
        raise PermissionDenied
    publication = commentaire.publication
    commentaire.delete()
    messages.success(request, "Commentaire supprimé.")
    return redirect(_retour(request, publication.get_absolute_url()))


# --------------------------------------------------------------------------- profils


@login_required
def profil(request, username):
    membre = get_object_or_404(User, username=username, is_active=True)
    # Un compte administrateur n'a pas de page publique (sauf pour lui-même / un autre admin).
    if membre.is_admin and membre.pk != request.user.pk and not request.user.is_admin:
        raise Http404
    contexte = _contexte_commun(request)
    cible_membre = services.est_membre(membre)
    etat, amitie = services.relation(request.user, membre) if cible_membre else ("aucune", None)

    entreprise = getattr(membre, "recruteur_profile", None) if membre.is_recruteur else None
    suivie = bool(entreprise) and SuiviEntreprise.objects.filter(abonne=request.user, entreprise=entreprise).exists()
    page = Paginator(
        services.publications_annotees(request.user, membre.publications.all()), PAR_PAGE
    ).get_page(request.GET.get("page"))
    contexte.update(
        membre=membre, etat=etat, amitie=amitie, cible_membre=cible_membre,
        entreprise=entreprise, suivie=suivie,
        candidat=getattr(membre, "candidat_profile", None) if membre.is_candidat else None,
        offres=membre.offres.filter(statut=Offre.Statut.OUVERTE)[:5] if membre.is_recruteur else [],
        stats=services.statistiques(membre),
        page=page, publications=services.preparer_pour_affichage(page),
    )
    return render(request, "reseau/profil.html", contexte)


# --------------------------------------------------------------------------- amis


@login_required
def amis(request):
    contexte = _contexte_commun(request)
    contexte.update(
        mes_amis=services.amis(request.user).select_related("recruteur_profile"),
        recues=Amitie.objects.filter(destinataire=request.user, statut=Amitie.Statut.EN_ATTENTE)
        .select_related("demandeur", "demandeur__recruteur_profile"),
        envoyees=Amitie.objects.filter(demandeur=request.user, statut=Amitie.Statut.EN_ATTENTE)
        .select_related("destinataire", "destinataire__recruteur_profile"),
        suggestions_personnes=services.suggestions_personnes(request.user, 6) if contexte["peut_agir"] else [],
    )
    return render(request, "reseau/amis.html", contexte)


@login_required
@require_POST
def ami_demander(request, username):
    cible = get_object_or_404(services.membres_visibles(), username=username)
    try:
        resultat, _ = services.demander_ami(request.user, cible)
    except ReseauError as erreur:
        messages.error(request, str(erreur))
    else:
        nom = services.nom_affiche(cible)
        if resultat == "envoyee":
            messages.success(request, f"Demande d'ami envoyée à {nom}.")
        elif resultat == "acceptee":
            messages.success(request, f"Vous êtes maintenant amis avec {nom}.")
        elif resultat == "deja_envoyee":
            messages.info(request, f"Vous avez déjà envoyé une demande à {nom}.")
        else:
            messages.info(request, f"Vous êtes déjà amis avec {nom}.")
    return redirect(_retour(request, services.lien_profil(cible)))


@login_required
@require_POST
def ami_accepter(request, pk):
    amitie = get_object_or_404(Amitie, pk=pk, destinataire=request.user)
    try:
        services.accepter_ami(request.user, amitie)
    except ReseauError as erreur:
        messages.error(request, str(erreur))
    else:
        messages.success(request, f"Vous êtes maintenant amis avec {services.nom_affiche(amitie.demandeur)}.")
    return redirect(_retour(request, "reseau:amis"))


@login_required
@require_POST
def ami_retirer(request, pk):
    amitie = get_object_or_404(
        Amitie.objects.filter(Q(demandeur=request.user) | Q(destinataire=request.user)), pk=pk
    )
    autre = services.nom_affiche(amitie.autre(request.user))
    try:
        avant = services.retirer_relation(request.user, amitie)
    except ReseauError as erreur:
        messages.error(request, str(erreur))
    else:
        messages.success(request, {
            "ami": f"{autre} n'est plus dans vos amis.",
            "envoyee": f"Demande à {autre} annulée.",
            "recue": f"Demande de {autre} refusée.",
        }[avant])
    return redirect(_retour(request, "reseau:amis"))


# --------------------------------------------------------------------------- entreprises


@login_required
@require_POST
def suivre(request, pk):
    entreprise = get_object_or_404(
        RecruteurProfile.objects.select_related("user"), pk=pk, user__is_active=True, user__is_superuser=False
    )
    try:
        suit = services.basculer_suivi(request.user, entreprise)
    except ReseauError as erreur:
        messages.error(request, str(erreur))
    else:
        if suit:
            messages.success(request, f"Vous suivez maintenant {entreprise.entreprise}.")
        else:
            messages.info(request, f"Vous ne suivez plus {entreprise.entreprise}.")
    return redirect(_retour(request, services.lien_profil(entreprise.user)))


@login_required
def explorer(request):
    """Rechercher des entreprises à suivre et des personnes à ajouter."""
    contexte = _contexte_commun(request)
    q = request.GET.get("q", "").strip()[:60]
    me = request.user

    entreprises = (
        RecruteurProfile.objects.filter(user__is_active=True, user__is_superuser=False)
        .exclude(user=me).select_related("user").annotate(nb_abonnes=Count("abonnes"))
    )
    personnes = services.membres_visibles().exclude(pk=me.pk).select_related("recruteur_profile")
    if q:
        entreprises = entreprises.filter(
            Q(entreprise__icontains=q) | Q(secteur__icontains=q) | Q(user__username__icontains=q)
            | Q(user__first_name__icontains=q) | Q(user__last_name__icontains=q)
        )
        personnes = personnes.filter(
            Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
            | Q(recruteur_profile__entreprise__icontains=q)
        )
    entreprises = list(entreprises.order_by("-nb_abonnes", "entreprise")[:12])
    personnes = list(personnes.order_by("first_name", "last_name", "username")[:12])

    suivies = set(me.entreprises_suivies.values_list("entreprise_id", flat=True))
    for e in entreprises:
        e.suivie = e.pk in suivies
    liens = services.relations(me)
    for m in personnes:
        m.etat, amitie = liens.get(m.pk, ("aucune", None))
        m.amitie_pk = amitie.pk if amitie else None

    contexte.update(q=q, entreprises=entreprises, personnes=personnes)
    return render(request, "reseau/explorer.html", contexte)
