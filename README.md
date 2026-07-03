# Kolkata AQI Route Optimizer — A* Edition

## Features
- Search by place/landmark NAME only (no lat/lng needed)
- Auto-suggest dropdown as you type (Nominatim geocoding)
- Swap origin ⇄ destination button
- 8 route priority modes (balanced, cleanest, PM2.5, PM10, CO, O3, SO2, shortest)
- AQI color dots on Leaflet map
- Compare All — shows all 8 priorities in one table

## Setup
```bash
python -m venv venv
venv\Scripts\activate          # Windows
pip install -r requirements.txt
copy .env.example .env          # fill in API keys
'python manage.py migrate'
'python manage.py runserver'
```
Open http://127.0.0.1:8000/

## API Keys (both free)
- ORS: https://openrouteservice.org/dev/#/signup
- WAQI: https://aqicn.org/data-platform/token/
