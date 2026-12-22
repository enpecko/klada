from django.urls import path

from . import views


urlpatterns = [
    path("", views.leaderboard, name="leaderboard"),
    path("kladici/<int:player_id>/klady/", views.player_awards, name="player_awards"),
    path("kladici/<int:player_id>/zavody/", views.player_races, name="player_races"),
    path("zavody/<int:event_id>/", views.event_detail, name="event_detail"),
]
