from django.urls import path, include
urlpatterns = [
    path('', include('route_optimizer.urls')),
]
