from rest_framework import serializers
from typing import TYPE_CHECKING, Dict, Any
from decimal import Decimal
from django.contrib.auth import authenticate
from rest_framework.exceptions import AuthenticationFailed
from .utils import send_verification_email
import cloudinary.uploader
from rest_framework import serializers

# from django.contrib.auth import get_user_model
# User = get_user_model()


from .models import (
    # Category as CategoryType,
    Product as ProductType,
    Cart as CartType,
    Product_cart as ProductCartType,
    User as UserType,
    Order as OrderTypes,
    OrderedProduct as OrderproductTypes,
    Receipt as ReceiptType,
)

# =====================================================================
# USER SERIALIZERS
# =====================================================================


class GetUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserType
        fields = ["id", "name", "phone", "email", "image"]


class CreateUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserType
        fields = [
            "id",
            "name",
            "username",
            "phone",
            "email",
            "image",
            "password",
            "created_at",
            "updated_at",
        ]

        read_only_fields = ["id", "created_at", "updated_at"]
        extra_kwargs = {"password": {"write_only": True}}

    def create(self, validated_data: Dict[str, Any]) -> UserType:
        # Extracting password and removing it with .pop() to  Prevents Storing Raw Passwords
        password = validated_data.pop("password", None)

        # Hardcode core account flags directly into payload: force is_verified=False to require email verification, and is_active=True so Django's auth system can recognize the account during login.
        validated_data["is_verified"] = False
        validated_data["is_active"] = (
            True  # Ensure active so your login can read it later
        )

        # 2. Create the user instance with your remaining custom fields
        user = UserType.objects.create(**validated_data)

        # 3. Use Django's built-in tool to safely hash and set the password
        if password:
            user.set_password(password)
            user.save()

        # 4. ◄ NEW TRIGGER: Fire the frontend verification link immediately!
        send_verification_email(user)

        return user


class updateUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserType
        fields = [
            "name",
            "username",
            "phone",
            "email",
            "image",
            "password",
        ]
        extra_kwargs = {"password": {"write_only": True, "required": False}}

    def update(self, instance: "UserType", validated_data: Dict[str, Any]) -> UserType:
        # 1. Pop password before super().update() runs — prevents storing it as plain text
        password = validated_data.pop("password", None)

        # 2. If a new profile image is being uploaded, delete the old one from Cloudinary
        #    to avoid accumulating orphaned files that cost storage money
        new_image = validated_data.get("image")
        if new_image and instance.image:
            old_public_id = instance.image.name
            try:
                cloudinary.uploader.destroy(old_public_id)
            except Exception as e:
                print("DELETE FAILED:", e)

        # 3. Hash and apply the new password if one was provided
        if password:
            instance.set_password(password)

        # 4. Let the parent update() handle all remaining fields and call .save()
        return super().update(instance, validated_data)


# class UpdateUserSerializer(serializers.ModelSerializer):
#     class Meta:
#         model = UserType
#         fields = [
#             "name",
#             "username",
#             "phone",
#             "email",
#             "image",
#             "password",
#         ]
#         extra_kwargs = {"password": {"write_only": True, "required": False}}

#     def update(self, instance: "UserType", validated_data: Dict[str, Any]) -> UserType:
#         # 1. Pop the password so super().update() doesn't write plain text
#         password = validated_data.pop("password", None)

#         # 2. Handle Cloudinary cleanup
#         new_image = validated_data.get("image")
#         if new_image and instance.image:
#             old_public_id = instance.image.name
#             try:
#                 cloudinary.uploader.destroy(old_public_id)
#             except Exception as e:
#                 print("DELETE FAILED:", e)

#         # 3. Hash password safely if a new one was provided
#         if password:
#             instance.set_password(password)

#         # 4. Let super().update() update remaining fields (name, phone, image) and call .save()
#         return super().update(instance, validated_data)


class LoginSerializer(serializers.Serializer):
    # 1. Define the input fields required for logging in
    email = serializers.CharField(write_only=True)
    password = serializers.CharField(
        write_only=True,
        style={
            "input_type": "password"
        },  # Helps browsable API render a password dot-field
    )

    def validate(self, attrs):
        email = attrs.get("email")
        password = attrs.get("password")

        # 1. Django's authenticate() checks the credentials against the database.
        # user = authenticate(username=email, password=password)
        #    Returns None if wrong — never raises an exception itself.
        #    The "username" kwarg here is just authenticate()'s generic parameter
        #    name; it's matched against whatever USERNAME_FIELD ("email") is.
        user = authenticate(username=email, password=password)

        # 2. Reject invalid credentials — one message for both wrong email and wrong password
        #    (combining them prevents attackers from knowing which field was wrong)
        if not user:
            raise AuthenticationFailed("Invalid email or password.")

        # 3. Reject deactivated accounts
        if not user.is_active:
            raise AuthenticationFailed("This user account has been deactivated.")

        # 4. Reject unverified accounts, but also resend the verification email
        #    so the user isn't stuck if their original link expired
        if not user.is_verified:
            send_verification_email(user)
            raise AuthenticationFailed(
                "Your email is not verified. "
                "A new verification link has been sent to your email."
            )

        # 5. Attach the user object so the view can access it via serializer.validated_data["user"]
        attrs["user"] = user
        return attrs


# =====================================================================
# PRODUCT SERIALIZERS
# =====================================================================


class GetProductSerializer(serializers.ModelSerializer):
    category = serializers.CharField(source="category.name", read_only=True)
    sizes = serializers.SerializerMethodField()

    class Meta:
        model = ProductType
        fields = [
            "id",
            "name",
            "price",
            "category",
            "sizes",
            "defaultSize",
            "image",
            "new_hit",
            "quantity",
        ]

    def get_sizes(self, obj):
        return ["S", "M", "L", "XL"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.image and (
            str(instance.image).startswith("http://")
            or str(instance.image).startswith("https://")
        ):
            data["image"] = str(instance.image)
        return data


class AdminGetProduct(serializers.ModelSerializer):
    category = serializers.CharField(source="category.name", read_only=True)
    sizes = serializers.SerializerMethodField()

    class Meta:
        model = ProductType
        fields = [
            "id",
            "name",
            "price",
            "category",
            "sizes",
            "defaultSize",
            "image",
            "new_hit",
            "quantity",
            "created_at",
            "updated_at",
        ]

    def get_sizes(self, obj):
        return ["S", "M", "L", "XL"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.image and (
            str(instance.image).startswith("http://")
            or str(instance.image).startswith("https://")
        ):
            data["image"] = str(instance.image)
        return data


class CreatProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductType
        fields = [
            "name",
            "price",
            "category",
            "defaultSize",
            "image",
            "new_hit",
            "quantity",
        ]

    def validate_price(self, value: Decimal) -> Decimal:
        # Step: Enforce zero-negative threshold pricing business logic
        if value <= 0:
            raise serializers.ValidationError(
                "Price must be a positive value greater than zero."
            )
        return value

    def create(self, validated_data: Dict[str, Any]) -> ProductType:

        return ProductType.objects.create(**validated_data)


class upddateProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductType
        fields = [
            "name",
            "price",
            "category",
            "defaultSize",
            "image",
            "new_hit",
            "quantity",
        ]

    def update(
        self, instance: "ProductType", validated_data: Dict[str, Any]
    ) -> "ProductType":
        # Delete old image from Cloudinary if a new one is being uploaded
        new_image = validated_data.get("image")
        if new_image and instance.image:
            old_public_id = instance.image.name
            try:
                cloudinary.uploader.destroy(old_public_id)
            except Exception:
                pass  # Don't crash the update if deletion fails

        return super().update(instance, validated_data)


# =====================================================================
# CART SERIALIZERS
# =====================================================================


class ProductCartDetailsSerializer(serializers.ModelSerializer):
    product_details = GetProductSerializer(source="product", read_only=True)
    line_total = serializers.SerializerMethodField()

    class Meta:
        model = ProductCartType
        fields = [
            "id",
            "product",
            "product_details",
            "quantity",
            "size",
            "line_total",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def get_line_total(self, obj):
        quantity = obj.quantity or 1
        return (obj.product.price * quantity).quantize(Decimal("0.01"))


class AddToCartSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductCartType
        fields = ["id", "product", "cart", "quantity", "size"]
        read_only_fields = ["id"]
        # DRF auto-generates a UniqueTogetherValidator for the model's
        # (product, cart, size) constraint, which would reject an existing
        # item before create() can increment it. create() handles the merge.
        validators = []

    def validate_quantity(self, value):
        if value is None or value <= 0:
            raise serializers.ValidationError("Quantity must be at least 1.")
        return value

    def create(self, validated_data):
        # Adding an existing (product, cart, size) combination increments
        # its quantity instead of violating the model's unique constraint.
        product = validated_data["product"]
        cart = validated_data["cart"]
        size = validated_data.get("size") or product.defaultSize
        quantity = validated_data.get("quantity", 1)

        item = ProductCartType.objects.filter(
            product=product, cart=cart, size=size
        ).first()
        if item:
            item.quantity = (item.quantity or 0) + quantity
            item.save(update_fields=["quantity"])
            return item

        validated_data["size"] = size
        validated_data["quantity"] = quantity
        return ProductCartType.objects.create(**validated_data)


class CartSerializer(serializers.ModelSerializer):
    items = ProductCartDetailsSerializer(
        source="product_cart_set", many=True, read_only=True
    )
    total_price = serializers.SerializerMethodField()

    class Meta:
        model = CartType
        fields = ["id", "user", "items", "total_price"]
        read_only_fields = ["id", "user"]

    def get_total_price(self, obj):
        items = obj.product_cart_set.select_related("product").all()
        total = sum(
            ((item.quantity or 1) * item.product.price for item in items),
            Decimal("0"),
        )
        return total.quantize(Decimal("0.01"))


class CartCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = CartType
        fields = ["id", "user"]
        read_only_fields = ["id"]


# =====================================================================
# ORDER SERIALIZERS
# =====================================================================


class AddOrderSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderTypes
        fields = ["id", "user", "status", "total_price", "created_at"]
        read_only_fields = ["id", "status", "total_price", "created_at"]

    def create(self, validated_data):
        # Snapshot the user's cart into a permanent order, then empty the cart.
        user = validated_data["user"]
        cart = CartType.objects.filter(user=user).first()
        cart_items = []
        if cart:
            cart_items = list(
                ProductCartType.objects.filter(cart=cart).select_related("product")
            )

        # The cart allows the same product in multiple sizes, but
        # OrderedProduct is unique per (product, order). Collapse those cart
        # lines into a single line per product, summing the quantities, so
        # checkout satisfies the unique_product_order constraint and keeps the
        # total units correct.
        aggregated = {}
        for item in cart_items:
            entry = aggregated.get(item.product_id)
            if entry is None:
                entry = {"product": item.product, "quantity": 0}
                aggregated[item.product_id] = entry
            entry["quantity"] += item.quantity or 1

        total = sum(
            (row["quantity"] * row["product"].price for row in aggregated.values()),
            Decimal("0"),
        )
        order = OrderTypes.objects.create(user=user, total_price=total)

        for row in aggregated.values():
            OrderproductTypes.objects.create(
                order=order,
                product=row["product"],
                quantity=row["quantity"],
                price_at_purchase=row["product"].price,
            )

        if cart:
            ProductCartType.objects.filter(cart=cart).delete()

        return order


class GetOrderedProduct(serializers.ModelSerializer):
    product_details = GetProductSerializer(source="product", read_only=True)

    class Meta:
        model = OrderproductTypes
        fields = [
            "id",
            "product",
            "product_details",
            "quantity",
            "price_at_purchase",
        ]


class ReceiptSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReceiptType
        fields = [
            "id",
            "order",
            "flw_transaction_id",
            "tx_ref",
            "amount_paid",
            "currency",
            "status",
            "created_at",
        ]


class GetOrderSerializer(serializers.ModelSerializer):
    user_email = serializers.ReadOnlyField()
    order_items = GetOrderedProduct(many=True, read_only=True)
    receipts = ReceiptSerializer(many=True, read_only=True)

    class Meta:
        model = OrderTypes
        fields = [
            "id",
            "user",
            "user_email",
            "status",
            "total_price",
            "created_at",
            "updated_at",
            "order_items",
            "receipts",
        ]
