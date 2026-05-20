from django.urls import path
from . import views

app_name = 'agents'

urlpatterns = [
    path('', views.home, name='home'),
    path('lab2/', views.lab2_search, name='lab2'),
    path('lab3/', views.lab3_rag, name='lab3'),
]
