import requests
from django.conf import settings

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
                return {'aqi': d.get('aqi', 100),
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
