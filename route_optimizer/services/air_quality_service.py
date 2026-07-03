import requests, time, math
from django.conf import settings

_STATION_CACHE = {}      # bbox key -> (stations, timestamp)
_STATION_TTL = 1800      # 30 minutes

class AirQualityService:
    BASE_URL = "https://api.waqi.info"
    def __init__(self):
        self.api_key = getattr(settings, 'WAQI_API_KEY', '')

    def get_aqi_for_location(self, lat, lng):
        if not self.api_key:
            raise ValueError("WAQI_API_KEY not configured. Set it in your .env file.")
        default = {'aqi': 100, 'lat': lat, 'lng': lng}
        try:
            url = f"{self.BASE_URL}/feed/geo:{lat};{lng}/?token={self.api_key}"
            resp = requests.get(url, timeout=8); resp.raise_for_status()
            data = resp.json()
            if data.get('status') == 'ok':
                d = data['data']; iaqi = d.get('iaqi', {})
                return {'aqi': self._to_num(d.get('aqi'), 100),
                        'pm25': iaqi.get('pm25', {}).get('v'),
                        'pm10': iaqi.get('pm10', {}).get('v'),
                        'co':   iaqi.get('co',   {}).get('v'),
                        'o3':   iaqi.get('o3',   {}).get('v'),
                        'so2':  iaqi.get('so2',  {}).get('v'),
                        'lat': lat, 'lng': lng}
            print(f"AQI unavailable ({lat},{lng}): {data.get('data', 'Unknown error')}")
        except Exception as e:
            print(f"AQI error ({lat},{lng}): {e}")
        return default

    def get_multiple_aqi_for_route(self, points):
        return [self.get_aqi_for_location(lat, lng) for lat, lng in points]

    # ── Station-based AQI field (inverse-distance-weighted interpolation) ─────
    def get_stations_in_bounds(self, lat1, lng1, lat2, lng2):
        """Return [{lat, lng, aqi}] for every monitoring station in the bbox.

        Cached per rounded bounding box for _STATION_TTL seconds so a single
        Compare-All request (8 priorities) hits WAQI only once.
        """
        if not self.api_key:
            raise ValueError("WAQI_API_KEY not configured. Set it in your .env file.")
        key = (round(lat1, 2), round(lng1, 2), round(lat2, 2), round(lng2, 2))
        hit = _STATION_CACHE.get(key)
        if hit and time.time() - hit[1] < _STATION_TTL:
            return hit[0]
        stations = []
        try:
            url = (f"{self.BASE_URL}/map/bounds/"
                   f"?latlng={lat1},{lng1},{lat2},{lng2}&token={self.api_key}")
            resp = requests.get(url, timeout=8); resp.raise_for_status()
            data = resp.json()
            if data.get('status') == 'ok':
                for s in data.get('data', []):
                    aqi = self._to_num(s.get('aqi'), None)   # WAQI sends "-" when no reading
                    if aqi is None or s.get('lat') is None or s.get('lon') is None:
                        continue
                    stations.append({'lat': float(s['lat']), 'lng': float(s['lon']), 'aqi': aqi})
        except Exception as e:
            print(f"Station fetch error: {e}")
        _STATION_CACHE[key] = (stations, time.time())
        return stations

    def interpolate_aqi(self, lat, lng, stations, power=2):
        """Inverse-distance-weighted AQI at a point from surrounding stations."""
        if not stations:
            return 100.0
        num = den = 0.0
        for s in stations:
            d = self._haversine(lat, lng, s['lat'], s['lng'])
            if d < 0.05:                      # essentially standing at the station
                return s['aqi']
            w = 1.0 / (d ** power)
            num += w * s['aqi']; den += w
        return num / den if den else 100.0

    def aqi_for_points(self, points, stations):
        """Interpolated AQI for a list of (lat, lng) points — no per-point API calls."""
        return [{'aqi': round(self.interpolate_aqi(lat, lng, stations), 1), 'lat': lat, 'lng': lng}
                for lat, lng in points]

    @staticmethod
    def _to_num(v, default=100.0):
        try:
            return float(v)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _haversine(la1, lo1, la2, lo2):
        R = 6371.0; p1, p2 = math.radians(la1), math.radians(la2)
        dp, dl = math.radians(la2 - la1), math.radians(lo2 - lo1)
        a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
        return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
