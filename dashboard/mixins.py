from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.shortcuts import redirect


class StaffRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Réserve une vue aux comptes administrateurs (is_staff, superuser ou type « admin »)."""

    def test_func(self):
        return self.request.user.is_admin

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            messages.error(self.request, "Cette page est réservée aux administrateurs.")
            return redirect("accounts:dashboard")
        return super().handle_no_permission()


class ListeFiltreeMixin:
    """Pagination + conservation des filtres dans les liens de pagination."""

    paginate_by = 15

    def get_context_data(self, **kwargs):
        contexte = super().get_context_data(**kwargs)
        parametres = self.request.GET.copy()
        parametres.pop("page", None)
        contexte["query_sans_page"] = parametres.urlencode()
        contexte["q"] = self.request.GET.get("q", "").strip()
        return contexte
