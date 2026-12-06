"""Administration technique Django (/django-admin/), réservée aux super-administrateurs techniques.
L'équipe BNB travaille dans la Console (/console/)."""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from . import models as M


@admin.register(M.User)
class BnbUserAdmin(UserAdmin):
    list_display = ('username', 'display_name', 'kind', 'role', 'account', 'is_active', 'last_login')
    list_filter = ('kind', 'role', 'is_active')
    fieldsets = UserAdmin.fieldsets + (('BNB', {'fields': ('kind', 'role', 'account', 'shop', 'display_name', 'phone')}),)


class VariantInline(admin.TabularInline):
    model = M.Variant
    extra = 0


@admin.register(M.Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('name', 'shop', 'price', 'published', 'blocked', 'created')
    list_filter = ('published', 'blocked', 'shop')
    search_fields = ('name', 'ref')
    inlines = [VariantInline]


class ItemInline(admin.TabularInline):
    model = M.OrderItem
    extra = 0


@admin.register(M.Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('num', 'shop', 'customer_name', 'status', 'pay', 'paid', 'total', 'liv', 'created')
    list_filter = ('status', 'pay', 'paid', 'liv')
    search_fields = ('num', 'customer_name', 'customer_phone')
    inlines = [ItemInline]


@admin.register(M.Shop)
class ShopAdmin(admin.ModelAdmin):
    list_display = ('name', 'account', 'type', 'commune', 'status', 'listed', 'created')
    list_filter = ('status', 'type')
    search_fields = ('name', 'phone')


@admin.register(M.WalletEntry)
class WalletAdmin(admin.ModelAdmin):
    list_display = ('created', 'shop', 'type', 'label', 'amount', 'status')
    list_filter = ('type',)
    readonly_fields = ('fp',)


@admin.register(M.Warranty)
class WarrantyAdmin(admin.ModelAdmin):
    list_display = ('name', 'serial', 'shop', 'client', 'phone', 'start', 'months')
    search_fields = ('serial', 'phone', 'client', 'name')


@admin.register(M.Repair)
class RepairAdmin(admin.ModelAdmin):
    list_display = ('num', 'name', 'shop', 'client', 'status', 'under_warranty', 'created')
    list_filter = ('status', 'under_warranty')
    search_fields = ('num', 'serial', 'phone', 'client')


for m in (M.PlatformConfig, M.Plan, M.Account, M.TeamMember, M.Agent, M.Sale, M.Transfer, M.LoyaltyMember, M.AuditLog, M.ValidationStep, M.LegacyDoc):
    admin.site.register(m)
