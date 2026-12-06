from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from . import telephone as tel
from . import verification
from .forms import CandidatProfileForm, CompteForm, InscriptionForm, RecruteurProfileForm
from .models import User
from .sms import SMSError


# ---------------------------------------------------------------- inscription + e-mail
def inscription(request):
    if request.user.is_authenticated:
        return redirect("accounts:dashboard")

    if request.method == "POST":
        form = InscriptionForm(request.POST)
        if form.is_valid():
            user = form.save()
            try:
                verification.envoyer_email_verification(user)
            except Exception:  # SMTP mal configuré : le compte existe, on pourra renvoyer le lien
                messages.warning(request, "Compte créé, mais l'e-mail n'a pas pu être envoyé. Utilisez « Renvoyer le lien ».")
            request.session["email_a_verifier"] = user.email
            return redirect("accounts:email_envoye")
    else:
        form = InscriptionForm()

    return render(request, "accounts/inscription.html", {"form": form})


def email_envoye(request):
    return render(request, "accounts/email_envoye.html", {"email": request.session.get("email_a_verifier", "")})


def verifier_email(request, token):
    user = verification.lire_token(token)
    if user is None:
        return render(request, "accounts/email_invalide.html", status=400)
    if not user.email_verifie:
        user.email_verifie = True
        user.save(update_fields=["email_verifie"])
    messages.success(request, "Adresse e-mail confirmée. Vous pouvez vous connecter.")
    return redirect("accounts:login")


def renvoyer_verification(request):
    """Renvoie le lien de confirmation. Réponse identique que le compte existe ou non
    (pour ne pas révéler quelles adresses sont inscrites), limité à 1 envoi / minute / adresse."""
    envoye = False
    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()
        if email and cache.add(f"verif-email:{email}", 1, timeout=60):
            user = User.objects.filter(email__iexact=email, email_verifie=False, is_active=True).first()
            if user:
                try:
                    verification.envoyer_email_verification(user)
                except Exception:
                    pass
        envoye = True
    return render(request, "accounts/email_renvoyer.html", {"envoye": envoye})


# ---------------------------------------------------------------- téléphone (code SMS)
@login_required
def verifier_telephone(request):
    user = request.user
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "envoyer":
            try:
                numero = tel.normaliser_telephone(request.POST.get("telephone", ""))
                if User.objects.filter(telephone=numero, telephone_verifie=True).exclude(pk=user.pk).exists():
                    raise tel.CodeError("Ce numéro est déjà vérifié sur un autre compte.")
                code = tel.creer_code(user, numero)
                backend = tel.envoyer_sms(numero, f"RecrutIA : votre code de vérification est {code}. Valable 10 minutes.")
                if numero != user.telephone:
                    user.telephone, user.telephone_verifie = numero, False
                    user.save(update_fields=["telephone", "telephone_verifie"])
                messages.success(request, f"Code envoyé au {numero}.")
                if settings.DEBUG and getattr(backend, "affiche_code_en_dev", False):
                    messages.info(request, f"Mode développement : aucun vrai SMS envoyé. Votre code est {code}.")
            except ValueError as exc:
                messages.error(request, str(exc))
            except (tel.CodeError, SMSError) as exc:
                messages.error(request, str(exc))
        elif action == "verifier":
            try:
                tel.verifier_code(user, request.POST.get("code", ""))
                messages.success(request, "Numéro de téléphone vérifié ✔")
                return redirect("accounts:dashboard")
            except tel.CodeError as exc:
                messages.error(request, str(exc))
        return redirect("accounts:telephone")
    return render(request, "accounts/telephone.html", {
        "attente": tel.code_en_attente(user) if not user.telephone_verifie else None,
    })


# ---------------------------------------------------------------- tableau de bord et profils
@login_required
def dashboard(request):
    user = request.user
    if user.is_admin:
        # Amine branchera ici son tableau de bord admin (ADMIN_HOME_URL_NAME dans settings.py).
        return redirect(getattr(settings, "ADMIN_HOME_URL_NAME", "admin:index"))
    if user.is_candidat:
        candidatures = user.candidatures.select_related("offre", "note_ia").all()
        return render(
            request,
            "accounts/dashboard_candidat.html",
            {"candidatures": candidatures},
        )
    else:
        offres = user.offres.all()
        return render(
            request,
            "accounts/dashboard_recruteur.html",
            {"offres": offres},
        )


@login_required
def mon_profil(request):
    return render(request, "accounts/mon_profil.html")


@login_required
def modifier_profil(request):
    """Redirige vers le bon formulaire selon le type de compte connecté."""
    if request.user.is_candidat:
        return redirect("accounts:modifier_profil_candidat")
    if request.user.is_recruteur:
        return redirect("accounts:modifier_profil_recruteur")
    return redirect("admin:index")  # un admin gère son compte depuis l'interface d'administration


def _modifier(request, classe_profil, profil, message):
    """Un seul écran pour les infos du compte (CompteForm) + celles du profil métier."""
    compte_form = CompteForm(request.POST or None, instance=request.user)
    profil_form = classe_profil(request.POST or None, request.FILES or None, instance=profil)
    if request.method == "POST" and compte_form.is_valid() and profil_form.is_valid():
        compte_form.save()
        profil_form.save()
        if compte_form.email_modifie:
            try:
                verification.envoyer_email_verification(request.user)
                messages.info(request, "Nouvelle adresse e-mail : cliquez sur le lien que nous venons de vous envoyer pour la confirmer.")
            except Exception:
                messages.warning(request, "L'e-mail de confirmation n'a pas pu être envoyé. Réessayez plus tard.")
        if compte_form.telephone_modifie:
            messages.info(request, "Nouveau numéro : il doit être vérifié par SMS.")
            messages.success(request, message)
            return redirect("accounts:telephone")
        messages.success(request, message)
        return redirect("accounts:mon_profil")
    return render(request, "accounts/modifier_profil.html", {"compte_form": compte_form, "form": profil_form})


@login_required
def modifier_profil_candidat(request):
    if not request.user.is_candidat:
        return redirect("accounts:modifier_profil")
    return _modifier(request, CandidatProfileForm, request.user.candidat_profile, "Profil mis à jour.")


@login_required
def modifier_profil_recruteur(request):
    if not request.user.is_recruteur:
        return redirect("accounts:modifier_profil")
    return _modifier(request, RecruteurProfileForm, request.user.recruteur_profile, "Profil entreprise mis à jour.")


@login_required
def supprimer_compte(request):
    """Suppression définitive, confirmée par le mot de passe. Tout ce qui dépend du compte
    (profil, offres, candidatures, entretiens, notifications) est supprimé en cascade."""
    user = request.user
    if user.is_superuser:
        messages.error(request, "Un compte super-administrateur ne peut pas être supprimé ici.")
        return redirect("accounts:mon_profil")
    if request.method == "POST":
        if user.check_password(request.POST.get("mot_de_passe", "")):
            logout(request)
            user.delete()
            messages.success(request, "Votre compte et toutes vos données ont été supprimés.")
            return redirect("home")
        messages.error(request, "Mot de passe incorrect.")
    return render(request, "accounts/supprimer_compte.html")
