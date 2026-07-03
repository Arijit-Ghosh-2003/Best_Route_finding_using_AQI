import openrouteservice
from django.conf import settings
import numpy as np

class RoutingService:
    def __init__(self):
        self.client = openrouteservice.Client(key=settings.ORS_API_KEY)
    def get_route(self, start_coords, end_coords, profile='driving-car'):
        try:
            route = self.client.directions(
                coordinates=[start_coords, end_coords], profile=profile,
                format='geojson', instructions=True, elevation=False)
            return self._parse_route_data(route)
        except Exception as e:
            print(f"Route error: {e}"); return None
    def get_route_via_waypoint(self, start_coords, waypoint_coords, end_coords, profile='driving-car'):
        try:
            route = self.client.directions(
                coordinates=[start_coords, waypoint_coords, end_coords],
                profile=profile, format='geojson', instructions=True,
                elevation=False, radiuses=[350, 350, 350])
            return self._parse_route_data(route)
        except Exception as e:
            print(f"Waypoint routing failed: {e}"); return None
    def geocode_address(self, address):
        try:
            result = self.client.pelias_search(text=address, focus_point=[88.3639, 22.5726])
            if result and result.get('features'):
                coords = result['features'][0]['geometry']['coordinates']
                return tuple(coords)
        except Exception as e:
            print(f"Geocode error: {e}")
        return None
    def reverse_geocode(self, lng, lat):
        try:
            result = self.client.pelias_reverse(point=(lng, lat))
            if result and result.get('features'):
                return result['features'][0]['properties'].get('label', 'Unknown')
        except Exception as e:
            print(f"Reverse geocode error: {e}")
        return None
    def sample_route_points(self, coordinates, num_samples=10):
        if len(coordinates) <= num_samples:
            return [(c[1], c[0]) for c in coordinates]
        indices = np.linspace(0, len(coordinates)-1, num_samples, dtype=int)
        return [(coordinates[i][1], coordinates[i][0]) for i in indices]
    def _parse_route_data(self, route_geojson):
        if not route_geojson or 'features' not in route_geojson: return None
        f = route_geojson['features'][0]
        props = f['properties']; geom = f['geometry']
        return {
            'distance': props.get('summary', {}).get('distance', 0) / 1000,
            'duration': props.get('summary', {}).get('duration', 0) / 60,
            'coordinates': geom['coordinates'], 'geometry': geom,
            'steps': props.get('segments', [{}])[0].get('steps', []),
        }
