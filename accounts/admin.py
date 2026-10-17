from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import CandidatProfile, RecruteurProfile, User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ("username", "email", "first_name", "last_name", "user_type", "is_staff")
    list_filter = ("user_type", "is_staff", "is_superuser", "is_active")
    fieldsets = UserAdmin.fieldsets + (
        ("Type de profil", {"fields": ("user_type",)}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Type de profil", {"fields": ("user_type",)}),
    )


@admin.register(CandidatProfile)
class CandidatProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "telephone", "formation")
    search_fields = ("user__username", "user__email", "competences")


@admin.register(RecruteurProfile)
class RecruteurProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "entreprise", "secteur")
    search_fields = ("entreprise", "user__username")
