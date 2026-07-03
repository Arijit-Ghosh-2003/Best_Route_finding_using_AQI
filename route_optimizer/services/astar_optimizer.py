"""A* Heuristic Search Optimizer — AQI-aware route finding."""
import heapq, math
import numpy as np
from .air_quality_service import AirQualityService
from .routing_service import RoutingService

class AStarOptimizer:
    PRIORITY_WEIGHTS = {
        'shortest':  (1.00, 0.00, 1),
        'balanced':  (0.55, 0.45, 1),
        'cleanest':  (0.15, 0.85, 2),
        'pm25':      (0.10, 0.90, 3),
        'pm10':      (0.10, 0.90, 3),
        'co':        (0.10, 0.90, 3),
        'o3':        (0.10, 0.90, 3),
        'so2':       (0.10, 0.90, 3),
    }
    DETOUR_CONFIGS = {
        'balanced': {'dist_frac': 0.15, 'max_km': 1.0, 'angle': 50, 'side': 'right'},
        'cleanest': {'dist_frac': 0.35, 'max_km': 3.0, 'angle': 80, 'side': 'left'},
        'pm25':     {'dist_frac': 0.30, 'max_km': 2.5, 'angle': 70, 'side': 'right'},
        'pm10':     {'dist_frac': 0.32, 'max_km': 2.8, 'angle': 75, 'side': 'left'},
        'co':       {'dist_frac': 0.28, 'max_km': 2.2, 'angle': 65, 'side': 'right'},
        'o3':       {'dist_frac': 0.31, 'max_km': 2.6, 'angle': 72, 'side': 'left'},
        'so2':      {'dist_frac': 0.29, 'max_km': 2.4, 'angle': 68, 'side': 'right'},
    }
    def __init__(self):
        self.aqi_service = AirQualityService()
        self.routing_service = RoutingService()

    def find_optimal_route(self, start_lat, start_lng, end_lat, end_lng, priority='balanced', num_waypoints=10):
        base = self.routing_service.get_route((start_lng,start_lat),(end_lng,end_lat))
        if not base: return None
        if priority == 'shortest': return self._build_result_for_route(base, priority)
        alt = self._fetch_detour_route(base, start_lat, start_lng, end_lat, end_lng, priority)
        candidates = [base] + ([alt] if alt else [])
        best, best_score = None, float('inf')
        for i, route in enumerate(candidates):
            r = self._score_route_with_astar(route, priority, "base" if i==0 else "detour")
            if r and r['astar_score'] < best_score:
                best_score = r['astar_score']; best = r
        return best

    def compare_routes(self, slat, slng, elat, elng):
        return {p: self.find_optimal_route(slat, slng, elat, elng, priority=p)
                for p in self.PRIORITY_WEIGHTS}

    def astar(self, graph, points, start, goal, priority='balanced'):
        all_nodes = set(graph.keys())
        for nbrs in graph.values(): all_nodes.update(nbrs.keys())
        g_cost = {n: float('inf') for n in all_nodes}
        g_cost[start] = 0.0
        came_from = {n: None for n in all_nodes}
        closed = set()
        open_heap = [(self._heuristic(points, start, goal, priority), 0.0, start)]
        while open_heap:
            _, g_curr, curr = heapq.heappop(open_heap)
            if curr in closed: continue
            closed.add(curr)
            if curr == goal: return self._reconstruct(came_from, goal, start), g_curr
            for nb, w in graph.get(curr, {}).items():
                if nb in closed: continue
                tg = g_curr + w
                if tg < g_cost.get(nb, float('inf')):
                    g_cost[nb] = tg; came_from[nb] = curr
                    h = self._heuristic(points, nb, goal, priority)
                    heapq.heappush(open_heap, (tg+h, tg, nb))
        return [start, goal], float('inf')

    def _heuristic(self, points, node, goal, priority):
        if node >= len(points) or goal >= len(points): return 0.0
        dist = self._haversine(points[node][0], points[node][1], points[goal][0], points[goal][1])
        d_w, a_w, _ = self.PRIORITY_WEIGHTS.get(priority, (0.55, 0.45, 1))
        return dist * (d_w + a_w * (50.0/500.0))

    def _edge_weight(self, dist_km, aqi_i, aqi_j, priority):
        d_w, a_w, exp = self.PRIORITY_WEIGHTS.get(priority, (0.55, 0.45, 1))
        aqi_norm = min(((aqi_i+aqi_j)/2.0)/500.0, 1.0)**exp
        return d_w*dist_km + a_w*aqi_norm*dist_km*2.0

    def _build_graph(self, points, aqi_data, priority):
        n = len(points)
        graph = {i:{} for i in range(n)}
        def aq(i): return float(aqi_data[i].get('aqi',100)) if i<len(aqi_data) and aqi_data[i] else 100.0
        for i in range(n-1):
            for j in range(i+1, min(i+6, n)):
                d = self._haversine(points[i][0],points[i][1],points[j][0],points[j][1])
                graph[i][j] = self._edge_weight(d, aq(i), aq(j), priority)
            if (n-1) not in graph[i]:
                d = self._haversine(points[i][0],points[i][1],points[n-1][0],points[n-1][1])
                graph[i][n-1] = self._edge_weight(d, aq(i), aq(n-1), priority)
        return graph

    def _score_route_with_astar(self, route, priority, label):
        sampled = self.routing_service.sample_route_points(route['coordinates'], num_samples=14)
        if not sampled: return None
        aqi_data = self.aqi_service.get_multiple_aqi_for_route(sampled)
        valid = [d['aqi'] for d in aqi_data if d and d.get('aqi',0)>0]
        avg_aqi = float(np.mean(valid)) if valid else 100.0
        graph = self._build_graph(sampled, aqi_data, priority)
        path, cost = self.astar(graph, sampled, 0, len(sampled)-1, priority)
        score = self._composite_score(route['distance'], avg_aqi, priority)
        return {'distance':route['distance'],'duration':route['duration'],
                'average_aqi':avg_aqi,'aqi_data':aqi_data,'geometry':route['geometry'],
                'coordinates':route['coordinates'],'sampled_points':sampled,
                'optimal_path_indices':path,'astar_cost':cost,'astar_score':score,'priority':priority}

    def _composite_score(self, dist, avg_aqi, priority):
        d_w, a_w, exp = self.PRIORITY_WEIGHTS.get(priority, (0.55, 0.45, 1))
        return d_w*dist + a_w*(min(avg_aqi/500.0,1.0)**exp)*dist*2.0

    def _fetch_detour_route(self, base, slat, slng, elat, elng, priority):
        cfg = self.DETOUR_CONFIGS.get(priority, self.DETOUR_CONFIGS['balanced'])
        dk = min(cfg['max_km'], base['distance']*cfg['dist_frac'])
        b = self._bearing(slat, slng, elat, elng)
        db = ((b+cfg['angle']) if cfg['side']=='right' else (b-cfg['angle']))%360
        wlat, wlng = self._dest((slat+elat)/2,(slng+elng)/2, dk, db)
        try:
            alt = self.routing_service.get_route_via_waypoint(
                (slng,slat),(wlng,wlat),(elng,elat))
            if alt and alt['distance'] > base['distance']*1.04: return alt
        except Exception as e:
            print(f"Detour routing failed: {e}")
        return None

    def _build_result_for_route(self, route, priority):
        sampled = self.routing_service.sample_route_points(route['coordinates'], num_samples=8)
        aqi_data = self.aqi_service.get_multiple_aqi_for_route(sampled)
        valid = [d['aqi'] for d in aqi_data if d and d.get('aqi',0)>0]
        avg_aqi = float(np.mean(valid)) if valid else 100.0
        return {'distance':route['distance'],'duration':route['duration'],'average_aqi':avg_aqi,
                'aqi_data':aqi_data,'geometry':route['geometry'],'coordinates':route['coordinates'],
                'sampled_points':sampled,'optimal_path_indices':list(range(len(sampled))),
                'astar_cost':route['distance'],'astar_score':route['distance'],'priority':priority}

    @staticmethod
    def _reconstruct(came_from, goal, start):
        path, curr = [], goal
        while curr is not None: path.append(curr); curr = came_from.get(curr)
        path.reverse()
        return path if path and path[0]==start else [start, goal]

    @staticmethod
    def _haversine(la1,lo1,la2,lo2):
        R=6371.0; p1,p2=math.radians(la1),math.radians(la2)
        dp,dl=math.radians(la2-la1),math.radians(lo2-lo1)
        a=math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
        return R*2*math.atan2(math.sqrt(a),math.sqrt(1-a))

    @staticmethod
    def _bearing(la1,lo1,la2,lo2):
        la1,la2=math.radians(la1),math.radians(la2); dl=math.radians(lo2-lo1)
        x=math.sin(dl)*math.cos(la2)
        y=math.cos(la1)*math.sin(la2)-math.sin(la1)*math.cos(la2)*math.cos(dl)
        return (math.degrees(math.atan2(x,y))+360)%360

    @staticmethod
    def _dest(lat,lon,dist,bearing):
        R=6371.0; b=math.radians(bearing); la,lo=math.radians(lat),math.radians(lon)
        nla=math.asin(math.sin(la)*math.cos(dist/R)+math.cos(la)*math.sin(dist/R)*math.cos(b))
        nlo=lo+math.atan2(math.sin(b)*math.sin(dist/R)*math.cos(la),math.cos(dist/R)-math.sin(la)*math.sin(nla))
        return math.degrees(nla),math.degrees(nlo)
