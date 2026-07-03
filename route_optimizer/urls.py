from django.urls import path
from . import views
app_name = 'route_optimizer'
urlpatterns = [
    path('',                        views.index,          name='index'),
    path('about/',                  views.about,          name='about'),
    path('api/find-route/',         views.find_route,     name='find_route'),
    path('api/compare-routes/',     views.compare_routes, name='compare_routes'),
    path('api/aqi/',                views.get_aqi,        name='get_aqi'),
    path('api/geocode/',            views.geocode,        name='geocode'),
    path('api/reverse-geocode/',    views.reverse_geocode,name='reverse_geocode'),
    path('api/history/',            views.route_history,  name='route_history'),
]
