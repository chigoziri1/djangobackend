from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import BaseUserCreationForm, UserChangeForm

from .models import (
    Cart,
    Category,
    Order,
    OrderedProduct,
    Product,
    Product_cart,
    Receipt,
    User,
)


# =====================================================================
# USER ADMIN
# The custom User model uses email as USERNAME_FIELD, so the stock
# UserCreationForm (which expects a username) has to be adapted.
# =====================================================================


class CustomUserCreationForm(BaseUserCreationForm):
    class Meta(BaseUserCreationForm.Meta):
        model = User
        fields = ("email", "name", "phone", "username")


class CustomUserChangeForm(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = User
        fields = "__all__"


@admin.register(User)
class CustomUserAdmin(BaseUserAdmin):
    form = CustomUserChangeForm
    add_form = CustomUserCreationForm
    model = User

    ordering = ("email",)
    list_display = ("email", "name", "phone", "is_staff", "is_verified", "is_active")
    list_filter = ("is_staff", "is_superuser", "is_active", "is_verified")
    search_fields = ("email", "name", "phone")

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal info", {"fields": ("name", "username", "phone", "image")}),
        (
            "Permissions",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "is_verified",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "name",
                    "phone",
                    "username",
                    "password1",
                    "password2",
                ),
            },
        ),
    )
    readonly_fields = ("last_login", "date_joined")
    filter_horizontal = ("groups", "user_permissions")


# =====================================================================
# CATALOG
# =====================================================================


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "name")
    search_fields = ("name",)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "name",
        "price",
        "category",
        "defaultSize",
        "quantity",
        "new_hit",
        "created_at",
    )
    list_filter = ("category", "new_hit", "defaultSize")
    search_fields = ("name", "category__name")
    list_editable = ("price", "quantity", "new_hit")
    readonly_fields = ("created_at", "updated_at")


# =====================================================================
# CART
# =====================================================================


class ProductCartInline(admin.TabularInline):
    model = Product_cart
    extra = 0
    readonly_fields = ("created_at",)


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ("id", "user")
    search_fields = ("user__email", "user__name")
    inlines = [ProductCartInline]


@admin.register(Product_cart)
class ProductCartAdmin(admin.ModelAdmin):
    list_display = ("id", "cart", "product", "quantity", "size", "created_at")
    list_filter = ("size",)
    search_fields = ("product__name", "cart__user__email")


# =====================================================================
# ORDERS & RECEIPTS
# =====================================================================


class OrderedProductInline(admin.TabularInline):
    model = OrderedProduct
    extra = 0


class ReceiptInline(admin.TabularInline):
    model = Receipt
    extra = 0
    readonly_fields = ("created_at",)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user_email",
        "status",
        "total_price",
        "created_at",
        "updated_at",
    )
    list_filter = ("status",)
    search_fields = ("user__email", "user__name")
    readonly_fields = ("created_at", "updated_at")
    inlines = [OrderedProductInline, ReceiptInline]


@admin.register(OrderedProduct)
class OrderedProductAdmin(admin.ModelAdmin):
    list_display = ("id", "order", "product", "quantity", "price_at_purchase")
    search_fields = ("order__id", "product__name")


@admin.register(Receipt)
class ReceiptAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "order",
        "user",
        "flw_transaction_id",
        "status",
        "amount_paid",
        "currency",
        "created_at",
    )
    list_filter = ("status", "currency")
    search_fields = ("flw_transaction_id", "tx_ref", "user__email")
    readonly_fields = ("created_at",)
