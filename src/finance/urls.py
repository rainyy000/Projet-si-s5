from django.urls import path

from . import views

app_name = "finance"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("invoices/", views.invoice_list, name="invoice_list"),
    path("invoices/<int:pk>/", views.invoice_detail, name="invoice_detail"),
    path("invoices/<int:pk>/pdf/", views.invoice_pdf, name="invoice_pdf"),
    path("payments/", views.payment_list, name="payment_list"),
    path("payments/new/", views.payment_create, name="payment_create"),
    path("payments/<int:pk>/", views.payment_detail, name="payment_detail"),
    path("payments/<int:pk>/allocate/", views.payment_allocate, name="payment_allocate"),
    path("payments/<int:pk>/reverse/", views.payment_reverse, name="payment_reverse"),
    path("payments/<int:pk>/receipt.pdf", views.receipt_pdf, name="receipt_pdf"),
    path("deposits/", views.deposit_list, name="deposit_list"),
    path("deposits/new/", views.deposit_create, name="deposit_create"),
    path("deposits/<int:pk>/", views.deposit_detail, name="deposit_detail"),
    path("deposits/<int:pk>/receive/", views.deposit_receive, name="deposit_receive"),
    path("deposits/<int:pk>/deduct/", views.deposit_deduct, name="deposit_deduct"),
    path("deposits/<int:pk>/close/", views.deposit_close, name="deposit_close"),
    path("my/invoices/", views.my_invoices, name="my_invoices"),
]
