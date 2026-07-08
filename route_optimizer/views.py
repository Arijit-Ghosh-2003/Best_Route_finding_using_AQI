import json, logging
from django.shortcuts import render
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from .services.astar_optimizer import AStarOptimizer
from .services.aco_optimizer import ACOOptimizer
from .services.dijkstra_optimizer import DijkstraOptimizer
from .services.air_quality_service import AirQualityService
from .services.routing_service import RoutingService
from .models import Route

logger = logging.getLogger(__name__)
_optimizer          = None
_aco_optimizer      = None
_dijkstra_optimizer = None
_aqi_svc            = None
_routing            = None

def get_optimizer():
    global _optimizer
    if _optimizer is None: _optimizer = AStarOptimizer()
    return _optimizer

def get_aco_optimizer():
    global _aco_optimizer
    if _aco_optimizer is None: _aco_optimizer = ACOOptimizer()
    return _aco_optimizer

def get_dijkstra_optimizer():
    global _dijkstra_optimizer
    if _dijkstra_optimizer is None: _dijkstra_optimizer = DijkstraOptimizer()
    return _dijkstra_optimizer

def select_optimizer(algorithm):
    """Pick optimizer + (db_key, display_label) from the requested algorithm."""
    if algorithm == 'aco':
        return get_aco_optimizer(), 'aco', 'Ant Colony Optimization'
    if algorithm == 'dijkstra':
        return get_dijkstra_optimizer(), 'dijkstra', 'Dijkstra (Uniform-Cost)'
    return get_optimizer(), 'astar', 'A* Heuristic Search'

def get_aqi_service():
    global _aqi_svc
    if _aqi_svc is None: _aqi_svc = AirQualityService()
    return _aqi_svc

def get_routing():
    global _routing
    if _routing is None: _routing = RoutingService()
    return _routing

def index(request):
    return render(request, 'route_optimizer/index.html', {
        'title': 'India AQI Route Optimizer — A* Search',
        'algorithm': 'A* (A-Star) Heuristic Search',
    })

def about(request):
    return render(request, 'route_optimizer/about.html')

@csrf_exempt
@require_http_methods(["POST"])







def find_route(request):
    try:
        data      = json.loads(request.body)
        start_lat = float(data['start_lat'])
        start_lng = float(data['start_lng'])
        end_lat   = float(data['end_lat'])
        end_lng   = float(data['end_lng'])
        priority  = data.get('priority', 'balanced')
        algorithm = data.get('algorithm', 'astar')

        optimizer, algo_key, algo_label = select_optimizer(algorithm)
        result = optimizer.find_optimal_route(
            start_lat, start_lng, end_lat, end_lng, priority=priority)
        if not result:
            return JsonResponse({'error': 'Could not find a route. Please check your API keys in .env file.'}, status=400)

        try:
            Route.objects.create(
                start_lat=start_lat, start_lng=start_lng,
                end_lat=end_lat, end_lng=end_lng,
                priority=priority, algorithm=algo_key,
                distance=result.get('distance', 0),
                duration=result.get('duration', 0),
                average_aqi=result.get('average_aqi', 0),
                route_geometry=json.dumps(result.get('geometry', {})),
            )
        except Exception as e:
            logger.warning(f"DB persist failed: {e}")

        return JsonResponse({
            'success': True, 'algorithm': algo_label,
            'priority': priority,
            'distance': round(result['distance'], 3),
            'duration': round(result['duration'], 2),
            'average_aqi': round(result['average_aqi'], 1),
            'astar_score': round(result.get('astar_score', 0), 4),
            'nodes_expanded': result.get('nodes_expanded', 0),
            'geometry': result['geometry'],
            'aqi_data': result.get('aqi_data', []),
            'optimal_path_indices': result.get('optimal_path_indices', []),
        })
    except ValueError as e:
        error_msg = str(e)
        if 'API_KEY' in error_msg or 'not configured' in error_msg:
            return JsonResponse({'error': f'Configuration error: {error_msg}'}, status=503)
        return JsonResponse({'error': f'Invalid parameters: {error_msg}'}, status=400)
    except Exception as e:
        logger.exception(e)
        error_msg = str(e)
        if 'Authorization' in error_msg or '401' in error_msg:
            return JsonResponse({'error': 'API authentication failed. Check your API keys in the .env file.'}, status=503)
        return JsonResponse({'error': error_msg}, status=500)

@csrf_exempt
@require_http_methods(["POST"])
def compare_routes(request):
    try:
        data = json.loads(request.body)
        optimizer, _algo_key, algo_label = select_optimizer(data.get('algorithm', 'astar'))
        results = optimizer.compare_routes(
            float(data['start_lat']), float(data['start_lng']),
            float(data['end_lat']),   float(data['end_lng']),
        )
        comparison = {}
        for p, r in results.items():
            comparison[p] = {
                'distance': round(r['distance'], 3),
                'duration': round(r['duration'], 2),
                'average_aqi': round(r['average_aqi'], 1),
                'astar_score': round(r.get('astar_score', 0), 4),
                'nodes_expanded': r.get('nodes_expanded', 0),
                'geometry': r.get('geometry'),
            } if r else None
        return JsonResponse({'success': True, 'algorithm': algo_label, 'comparison': comparison})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

@require_http_methods(["GET"])
def get_aqi(request):
    try:
        lat, lng = float(request.GET['lat']), float(request.GET['lng'])
        data = get_aqi_service().get_aqi_for_location(lat, lng)
        return JsonResponse({'success': True, 'aqi_data': data})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

@require_http_methods(["GET"])
def geocode(request):
    try:
        result = get_routing().geocode_address(request.GET.get('address', ''))
        if result:
            return JsonResponse({'success': True, 'lng': result[0], 'lat': result[1]})
        return JsonResponse({'error': 'Address not found'}, status=404)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

@require_http_methods(["GET"])
def reverse_geocode(request):
    try:
        lat, lng = float(request.GET['lat']), float(request.GET['lng'])
        addr = get_routing().reverse_geocode(lng, lat)
        return JsonResponse({'success': True, 'address': addr or 'Unknown'})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

@require_http_methods(["GET"])
def route_history(request):
    try:
        routes = Route.objects.order_by('-created_at')[:20]
        data = [{'id': r.id, 'priority': r.priority, 'distance': r.distance,
                 'average_aqi': r.average_aqi, 'created_at': r.created_at.isoformat()}
                for r in routes]
        return JsonResponse({'success': True, 'routes': data})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)
