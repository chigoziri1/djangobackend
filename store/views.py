from decimal import Decimal
import requests
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from .models import Cart, Order, Product, Product_cart, Receipt, Sizes, User
from .serializers import (
    AddOrderSerializer,
    AddToCartSerializer,
    AdminGetProduct,
    CartSerializer,
    CreatProductSerializer,
    CreateUserSerializer,
    GetOrderSerializer,
    GetProductSerializer,
    GetUserSerializer,
    LoginSerializer,
    upddateProductSerializer,
    updateUserSerializer,
)
from .utils import (
    PaymentInitializationError,
    initialize_payment,
    send_password_reset_email,
    send_verification_email,
)


def _decode_user_from_uid_token(uid: str, token: str):
    """Decode a base64 user ID and validate its one-time token."""
    if not uid or not token:
        return None
    try:
        user_id = force_str(urlsafe_base64_decode(uid))
        user = User.objects.get(pk=user_id)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        return None

    if not default_token_generator.check_token(user, token):
        return None
    return user


# =====================================================================
# AUTH & USER VIEWS
# =====================================================================


class CreateUser(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = CreateUserSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        Cart.objects.get_or_create(user=user)
        return Response(
            {
                "message": "Account created successfully. Please check your email to verify your account.",
                "user": GetUserSerializer(user).data,
            },
            status=status.HTTP_201_CREATED,
        )


class ActivateAccountView(APIView):
    permission_classes = [AllowAny]

    def _activate(self, uid: str, token: str):
        user = _decode_user_from_uid_token(uid, token)
        if not user:
            return Response(
                {"error": "Invalid or expired verification link."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if user.is_verified:
            return Response(
                {"message": "Account is already verified."},
                status=status.HTTP_200_OK,
            )

        user.is_verified = True
        user.save(update_fields=["is_verified"])
        return Response(
            {"message": "Account verified successfully."},
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        uid = request.data.get("uid") or request.query_params.get("uid")
        token = request.data.get("token") or request.query_params.get("token")
        return self._activate(uid, token)

    def get(self, request):
        uid = request.query_params.get("uid")
        token = request.query_params.get("token")
        return self._activate(uid, token)


class ResendVerificationView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        email = (request.data.get("email") or "").strip()

        if not email:
            return Response(
                {"error": "Email is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = User.objects.filter(email__iexact=email).first()
        if user and not user.is_verified:
            send_verification_email(user)

        # Same response whether or not the account exists, so this endpoint
        # can't be used to discover which emails are registered.
        return Response(
            {
                "message": "If that account still needs verification, "
                "a new link has been sent.",
            },
            status=status.HTTP_200_OK,
        )


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        refresh = RefreshToken.for_user(user)
        return Response(
            {
                "refresh": str(refresh),
                "access": str(refresh.access_token),
                "user": GetUserSerializer(user).data,
            },
            status=status.HTTP_200_OK,
        )


class UserUpdateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(GetUserSerializer(request.user).data, status=status.HTTP_200_OK)

    def put(self, request):
        return self._update(request, partial=True)

    def patch(self, request):
        return self._update(request, partial=True)

    def _update(self, request, partial: bool):
        serializer = updateUserSerializer(
            request.user, data=request.data, partial=partial
        )
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(GetUserSerializer(user).data, status=status.HTTP_200_OK)


class PasswordResetRequestView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        email = request.data.get("email")
        if not email:
            return Response(
                {"error": "Email is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = User.objects.filter(email=email).first()
        if user:
            send_password_reset_email(user)

        return Response(
            {
                "message": "If an account with that email exists, a password reset link has been sent."
            },
            status=status.HTTP_200_OK,
        )


class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        uid = request.data.get("uid") or request.query_params.get("uid")
        token = request.data.get("token") or request.query_params.get("token")
        new_password = request.data.get("new_password") or request.data.get("password")

        if not new_password:
            return Response(
                {"error": "New password is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = _decode_user_from_uid_token(uid, token)
        if not user:
            return Response(
                {"error": "Invalid or expired password reset link."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user.set_password(new_password)
        user.save(update_fields=["password"])
        return Response(
            {"message": "Password has been reset successfully."},
            status=status.HTTP_200_OK,
        )


# =====================================================================
# PRODUCT VIEWS
# =====================================================================


class ProductCreateView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request):
        serializer = CreatProductSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        product = serializer.save()
        return Response(
            {
                "message": "Product created successfully.",
                "product": AdminGetProduct(product).data,
            },
            status=status.HTTP_201_CREATED,
        )


class ProductUpdateView(APIView):
    permission_classes = [IsAdminUser]

    def put(self, request, product_id: int):
        return self._update(request, product_id, partial=False)

    def patch(self, request, product_id: int):
        return self._update(request, product_id, partial=True)

    def _update(self, request, product_id: int, partial: bool):
        product = get_object_or_404(Product, id=product_id)
        serializer = upddateProductSerializer(
            product, data=request.data, partial=partial
        )
        serializer.is_valid(raise_exception=True)
        updated_product = serializer.save()
        return Response(
            AdminGetProduct(updated_product).data,
            status=status.HTTP_200_OK,
        )


class ProductListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        products = Product.objects.select_related("category").all()
        category = request.query_params.get("category")
        search = request.query_params.get("search")
        new_hit = request.query_params.get("new_hit")

        if category:
            products = products.filter(category__name__iexact=category)
        if search:
            products = products.filter(name__icontains=search)
        if new_hit is not None and new_hit.lower() in {"true", "1"}:
            products = products.filter(new_hit=True)

        serializer = GetProductSerializer(products, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class ProductDetailView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, product_id: int):
        product = get_object_or_404(
            Product.objects.select_related("category"), id=product_id
        )
        return Response(GetProductSerializer(product).data, status=status.HTTP_200_OK)


# =====================================================================
# CART VIEWS
# =====================================================================


class CartDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        cart, _ = Cart.objects.get_or_create(user=request.user)
        return Response(CartSerializer(cart).data, status=status.HTTP_200_OK)


class CartAddItemView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        cart, _ = Cart.objects.get_or_create(user=request.user)
        payload = request.data.copy()
        payload["cart"] = cart.id

        serializer = AddToCartSerializer(data=payload)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(CartSerializer(cart).data, status=status.HTTP_201_CREATED)


class CartDecrementItemView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, item_id: int):
        return self._decrement(request, item_id)

    def patch(self, request, item_id: int):
        return self._decrement(request, item_id)

    def _decrement(self, request, item_id: int):
        cart_item = get_object_or_404(Product_cart, id=item_id, cart__user=request.user)
        cart = cart_item.cart

        if cart_item.quantity > 1:
            cart_item.quantity -= 1
            cart_item.save(update_fields=["quantity"])
        else:
            cart_item.delete()

        return Response(CartSerializer(cart).data, status=status.HTTP_200_OK)


class CartRemoveItemView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, item_id: int):
        return self._remove(request, item_id)

    def post(self, request, item_id: int):
        return self._remove(request, item_id)

    def _remove(self, request, item_id: int):
        cart_item = get_object_or_404(Product_cart, id=item_id, cart__user=request.user)
        cart = cart_item.cart
        cart_item.delete()
        return Response(CartSerializer(cart).data, status=status.HTTP_200_OK)


class CartSyncView(APIView):
    """
    Replace the authenticated user's cart with the posted item list.

    The frontend keeps the cart in local storage and calls this after every
    change so the database always mirrors what the customer sees. Duplicate
    (product, size) rows are summed.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        raw_items = request.data.get("items")
        if not isinstance(raw_items, list):
            return Response(
                {"error": "items must be a list."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        cart, _ = Cart.objects.get_or_create(user=request.user)

        aggregated = {}
        for raw in raw_items:
            try:
                product_id = int(raw.get("product"))
                quantity = int(raw.get("quantity", 1))
            except (TypeError, ValueError, AttributeError):
                continue
            if quantity < 1:
                continue

            product = Product.objects.filter(id=product_id).first()
            if not product:
                continue

            size = raw.get("size") or product.defaultSize
            if size not in Sizes.values:
                size = product.defaultSize

            key = (product.id, size)
            if key in aggregated:
                aggregated[key]["quantity"] += quantity
            else:
                aggregated[key] = {
                    "product": product,
                    "size": size,
                    "quantity": quantity,
                }

        with transaction.atomic():
            Product_cart.objects.filter(cart=cart).delete()
            for row in aggregated.values():
                Product_cart.objects.create(
                    cart=cart,
                    product=row["product"],
                    size=row["size"],
                    quantity=row["quantity"],
                )

        return Response(CartSerializer(cart).data, status=status.HTTP_200_OK)


# =====================================================================
# ORDER VIEWS
# =====================================================================


class OrderCheckoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            with transaction.atomic():
                serializer = AddOrderSerializer(data={"user": request.user.id})
                serializer.is_valid(raise_exception=True)
                order = serializer.save()

                if order.total_price <= 0:
                    # Roll back the order and keep the cart intact.
                    raise PaymentInitializationError(
                        "Your cart is empty; there is nothing to check out."
                    )

                payment = initialize_payment(order, request.user)
        except PaymentInitializationError as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = GetOrderSerializer(order).data
        data["payment_link"] = payment["link"]
        data["tx_ref"] = payment["tx_ref"]
        return Response(data, status=status.HTTP_201_CREATED)


class OrderPayView(APIView):
    """Create (or refresh) a payment link for an existing pending order."""

    permission_classes = [IsAuthenticated]

    def post(self, request, order_id: int):
        order = get_object_or_404(Order, id=order_id, user=request.user)

        if order.status != Order.StatusChoices.PENDING:
            return Response(
                {"error": f"Order is already {order.status.lower()}."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            payment = initialize_payment(order, request.user)
        except PaymentInitializationError as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "order_id": order.id,
                "payment_link": payment["link"],
                "tx_ref": payment["tx_ref"],
            },
            status=status.HTTP_200_OK,
        )


class OrderHistoryListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        orders = (
            Order.objects.filter(user=request.user)
            .prefetch_related("order_items__product__category")
            .order_by("-created_at")
        )
        return Response(
            GetOrderSerializer(orders, many=True).data, status=status.HTTP_200_OK
        )


class OrderDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, order_id: int):
        order = get_object_or_404(
            Order.objects.prefetch_related("order_items__product__category"),
            id=order_id,
            user=request.user,
        )
        return Response(GetOrderSerializer(order).data, status=status.HTTP_200_OK)


# =====================================================================
# PAYMENT VIEWS
# =====================================================================


class PaymentVerifyView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return self._verify(request)

    def post(self, request):
        return self._verify(request)

    def _verify(self, request):
        transaction_id = request.query_params.get("transaction_id") or request.data.get(
            "transaction_id"
        )
        order_id = request.query_params.get("order_id") or request.data.get("order_id")

        if not transaction_id:
            return Response(
                {"error": "transaction_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not settings.FLW_SECRET_KEY:
            return Response(
                {"error": "Payment gateway secret key is not configured."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        url = f"https://api.flutterwave.com/v3/transactions/{transaction_id}/verify"
        headers = {"Authorization": f"Bearer {settings.FLW_SECRET_KEY}"}

        try:
            flw_response = requests.get(url, headers=headers, timeout=15)
            payload = flw_response.json()
        except requests.RequestException as exc:
            return Response(
                {"error": f"Failed to verify payment with Flutterwave: {exc}"},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        if flw_response.status_code != 200 or payload.get("status") != "success":
            return Response(
                {"error": payload.get("message", "Payment verification failed.")},
                status=status.HTTP_400_BAD_REQUEST,
            )

        flw_data = payload.get("data", {})
        flw_status = flw_data.get("status")
        tx_ref = flw_data.get("tx_ref")
        amount_paid = Decimal(str(flw_data.get("amount", "0")))
        currency = flw_data.get("currency")

        if order_id:
            order = get_object_or_404(Order, id=order_id, user=request.user)
        else:
            order = (
                Order.objects.filter(
                    user=request.user, status=Order.StatusChoices.PENDING
                )
                .order_by("-created_at")
                .first()
            )
            if not order:
                return Response(
                    {"error": "No matching pending order found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

        if flw_status == "successful" and amount_paid >= order.total_price:
            receipt_status = Receipt.StatusChoices.SUCCESSFUL
            order.status = Order.StatusChoices.PAID
            order.save(update_fields=["status", "updated_at"])
        else:
            receipt_status = Receipt.StatusChoices.FAILED

        receipt, _ = Receipt.objects.update_or_create(
            flw_transaction_id=str(transaction_id),
            defaults={
                "order": order,
                "user": request.user,
                "tx_ref": tx_ref,
                "amount_paid": amount_paid,
                "currency": currency,
                "status": receipt_status,
            },
        )

        if receipt_status != Receipt.StatusChoices.SUCCESSFUL:
            return Response(
                {"error": "Payment was not successful or amount was insufficient."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "message": "Payment verified successfully.",
                "order_id": order.id,
                "status": order.status,
                "receipt_id": receipt.id,
                # Full order (items + receipts) so the confirmation page can
                # show what was bought and the payment details.
                "order": GetOrderSerializer(order).data,
            },
            status=status.HTTP_200_OK,
        )
