from django.db import models
class Route(models.Model):
    PRIORITY_CHOICES = [
        ('shortest', 'Shortest'), ('balanced', 'Balanced'),
        ('cleanest', 'Cleanest Air'), ('pm25', 'Min PM2.5'),
        ('pm10', 'Min PM10'), ('co', 'Min CO'), ('o3', 'Min O3'), ('so2', 'Min SO2'),
    ]
    ALGORITHM_CHOICES = [('astar', 'A* Heuristic Search'),
                         ('aco', 'Ant Colony Optimization'),
                         ('dijkstra', 'Dijkstra (legacy)')]
    start_lat      = models.FloatField()
    start_lng      = models.FloatField()
    end_lat        = models.FloatField()
    end_lng        = models.FloatField()
    priority       = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default='balanced')
    algorithm      = models.CharField(max_length=20, choices=ALGORITHM_CHOICES, default='astar')
    distance       = models.FloatField(default=0)
    duration       = models.FloatField(default=0)
    average_aqi    = models.FloatField(default=0)
    route_geometry = models.TextField(blank=True, default='')
    created_at     = models.DateTimeField(auto_now_add=True)
    class Meta: ordering = ['-created_at']
    def __str__(self):
        return f"[{self.algorithm.upper()}] {self.priority} | {self.distance:.2f} km | AQI {self.average_aqi:.0f}"
