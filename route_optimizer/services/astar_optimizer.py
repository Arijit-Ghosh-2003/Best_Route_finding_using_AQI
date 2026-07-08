"""A* Heuristic Search Optimizer — AQI-aware route finding.

Route selection is driven by the A* path cost over an AQI-weighted graph.
For each candidate route (the shortest base route plus geometric detours) we
sample points, look up an inverse-distance-weighted AQI from nearby monitoring
stations, build a chain graph, and run A*.  The candidate with the lowest A*
cost wins.  For the `cleanest` priority the cost is dominated by AQI, so the
least-polluted route is chosen even when it is longer than the shortest route.
"""
import heapq, math
import numpy as np
from .air_quality_service import AirQualityService
from .routing_service import RoutingService

class AStarOptimizer:
    # (distance_weight, aqi_weight) — should sum to 1.0
    PRIORITY_WEIGHTS = {
        'shortest': (1.00, 0.00),
        'balanced': (0.50, 0.50),
        'cleanest': (0.05, 0.95),
        'pm25':     (0.05, 0.95),
        'pm10':     (0.05, 0.95),
        'co':       (0.05, 0.95),
        'o3':       (0.05, 0.95),
        'so2':      (0.05, 0.95),
    }
    DETOUR_CONFIGS = {
        'balanced': {'dist_frac': 0.15, 'max_km': 1.0, 'angle': 50},
        'cleanest': {'dist_frac': 0.35, 'max_km': 3.0, 'angle': 80},
        'pm25':     {'dist_frac': 0.30, 'max_km': 2.5, 'angle': 70},
        'pm10':     {'dist_frac': 0.32, 'max_km': 2.8, 'angle': 75},
        'co':       {'dist_frac': 0.28, 'max_km': 2.2, 'angle': 65},
        'o3':       {'dist_frac': 0.31, 'max_km': 2.6, 'angle': 72},
        'so2':      {'dist_frac': 0.29, 'max_km': 2.4, 'angle': 68},
    }
    NUM_SAMPLES = 14
    GRAPH_K = 4        # branching factor: each node links to its next K samples
    ALGO_KEY = 'astar' # identifies this optimizer's search in results (subclasses override)

    def __init__(self):
        self.aqi_service = AirQualityService()
        self.routing_service = RoutingService()

    def find_optimal_route(self, start_lat, start_lng, end_lat, end_lng, priority='balanced', num_waypoints=10):
        base = self.routing_service.get_route((start_lng, start_lat), (end_lng, end_lat))
        if not base:
            return None
        stations = self._get_stations(start_lat, start_lng, end_lat, end_lng)
        ref_km = max(self._haversine(start_lat, start_lng, end_lat, end_lng), 1.0)
        if priority == 'shortest':
            return self._build_result_for_route(base, priority, stations)
        candidates = [base] + self._fetch_detour_candidates(base, start_lat, start_lng, end_lat, end_lng, priority)
        best, best_cost = None, float('inf')
        for route in candidates:
            r = self._score_route(route, priority, stations, ref_km)
            if r and r['astar_cost'] < best_cost:
                best_cost, best = r['astar_cost'], r
        return best

    def compare_routes(self, slat, slng, elat, elng):
        return {p: self.find_optimal_route(slat, slng, elat, elng, priority=p)
                for p in self.PRIORITY_WEIGHTS}

    def compare_algorithms(self, slat, slng, elat, elng, priority='cleanest'):
        """Run both search algorithms on the same graph and report path cost and
        the number of nodes each expands — A* should expand <= Dijkstra."""
        base = self.routing_service.get_route((slng, slat), (elng, elat))
        if not base:
            return None
        stations = self._get_stations(slat, slng, elat, elng)
        ref_km = max(self._haversine(slat, slng, elat, elng), 1.0)
        sampled = self.routing_service.sample_route_points(base['coordinates'], num_samples=self.NUM_SAMPLES)
        aqi_data = self.aqi_service.aqi_for_points(sampled, stations)
        graph = self._build_graph(sampled, aqi_data, priority, ref_km)
        goal = len(sampled) - 1
        a_path, a_cost, a_exp = self.astar(graph, sampled, 0, goal, priority)
        d_path, d_cost, d_exp = self.dijkstra(graph, 0, goal)
        return {'priority': priority, 'nodes': len(sampled),
                'astar':    {'cost': round(a_cost, 4), 'nodes_expanded': a_exp, 'path': a_path},
                'dijkstra': {'cost': round(d_cost, 4), 'nodes_expanded': d_exp, 'path': d_path}}

    # ── A* core ──────────────────────────────────────────────────────────────
    def astar(self, graph, points, start, goal, priority='balanced'):
        all_nodes = set(graph.keys())
        for nbrs in graph.values(): all_nodes.update(nbrs.keys())
        g_cost = {n: float('inf') for n in all_nodes}
        g_cost[start] = 0.0
        came_from = {n: None for n in all_nodes}
        closed = set(); expanded = 0
        open_heap = [(self._heuristic(points, start, goal, priority), 0.0, start)]
        while open_heap:
            _, g_curr, curr = heapq.heappop(open_heap)
            if curr in closed: continue
            closed.add(curr); expanded += 1
            if curr == goal:
                return self._reconstruct(came_from, goal, start), g_curr, expanded
            for nb, w in graph.get(curr, {}).items():
                if nb in closed: continue
                tg = g_curr + w
                if tg < g_cost.get(nb, float('inf')):
                    g_cost[nb] = tg; came_from[nb] = curr
                    h = self._heuristic(points, nb, goal, priority)
                    heapq.heappush(open_heap, (tg + h, tg, nb))
        return [start, goal], float('inf'), expanded

    def dijkstra(self, graph, start, goal):
        # Uniform-cost search — identical to astar() but with heuristic h(n)=0, so
        # it explores strictly by accumulated edge cost and needs no coordinates.
        # Optimal like A*, but typically expands more nodes.
        all_nodes = set(graph.keys())
        for nbrs in graph.values(): all_nodes.update(nbrs.keys())
        dist = {n: float('inf') for n in all_nodes}
        dist[start] = 0.0
        came_from = {n: None for n in all_nodes}
        visited = set(); expanded = 0
        heap = [(0.0, start)]
        while heap:
            d_curr, curr = heapq.heappop(heap)
            if curr in visited: continue
            visited.add(curr); expanded += 1
            if curr == goal:
                return self._reconstruct(came_from, goal, start), d_curr, expanded
            for nb, w in graph.get(curr, {}).items():
                if nb in visited: continue
                nd = d_curr + w
                if nd < dist.get(nb, float('inf')):
                    dist[nb] = nd; came_from[nb] = curr
                    heapq.heappush(heap, (nd, nb))
        return [start, goal], float('inf'), expanded

    def _heuristic(self, points, node, goal, priority):
        if node >= len(points) or goal >= len(points): return 0.0
        d_w, _ = self.PRIORITY_WEIGHTS.get(priority, (0.5, 0.5))
        # Admissible: ignores the non-negative AQI term, uses only straight-line distance.
        return d_w * self._haversine(points[node][0], points[node][1], points[goal][0], points[goal][1])

    def _edge_weight(self, dist_km, aqi_i, aqi_j, priority, ref_km):
        d_w, a_w = self.PRIORITY_WEIGHTS.get(priority, (0.5, 0.5))
        aqi_norm = min(((aqi_i + aqi_j) / 2.0) / 500.0, 1.0)
        # AQI term is a per-hop pollution level (NOT scaled by segment distance),
        # normalised by ref_km so it is comparable to the distance term.  With an
        # equal sample count per route, the summed AQI term tracks average AQI.
        return d_w * dist_km + a_w * aqi_norm * ref_km

    def _build_graph(self, points, aqi_data, priority, ref_km):
        # Branching graph: each sampled point links to its next GRAPH_K neighbours,
        # giving the search real alternatives so A* and Dijkstra can be compared.
        # Both still return the same optimal path; A* expands fewer nodes.
        n = len(points)
        graph = {i: {} for i in range(n)}
        def aq(i):
            return float(aqi_data[i]['aqi']) if i < len(aqi_data) and aqi_data[i] else 100.0
        for i in range(n - 1):
            for j in range(i + 1, min(i + 1 + self.GRAPH_K, n)):
                d = self._haversine(points[i][0], points[i][1], points[j][0], points[j][1])
                graph[i][j] = self._edge_weight(d, aq(i), aq(j), priority, ref_km)
        return graph

    def _score_route(self, route, priority, stations, ref_km):
        sampled = self.routing_service.sample_route_points(route['coordinates'], num_samples=self.NUM_SAMPLES)
        if not sampled: return None
        aqi_data = self.aqi_service.aqi_for_points(sampled, stations)
        valid = [d['aqi'] for d in aqi_data if d and d.get('aqi', 0) > 0]
        avg_aqi = float(np.mean(valid)) if valid else 100.0
        graph = self._build_graph(sampled, aqi_data, priority, ref_km)
        # self.astar is overridden by subclasses (Dijkstra / ACO) to swap the search.
        path, cost, expanded = self.astar(graph, sampled, 0, len(sampled) - 1, priority)
        return {'distance': route['distance'], 'duration': route['duration'],
                'average_aqi': avg_aqi, 'aqi_data': aqi_data, 'geometry': route['geometry'],
                'coordinates': route['coordinates'], 'sampled_points': sampled,
                'optimal_path_indices': path, 'astar_cost': cost, 'astar_score': round(cost, 4),
                'algorithm': self.ALGO_KEY, 'nodes_expanded': expanded, 'priority': priority}

    def _build_result_for_route(self, route, priority, stations):
        sampled = self.routing_service.sample_route_points(route['coordinates'], num_samples=self.NUM_SAMPLES)
        aqi_data = self.aqi_service.aqi_for_points(sampled, stations)
        valid = [d['aqi'] for d in aqi_data if d and d.get('aqi', 0) > 0]
        avg_aqi = float(np.mean(valid)) if valid else 100.0
        return {'distance': route['distance'], 'duration': route['duration'], 'average_aqi': avg_aqi,
                'aqi_data': aqi_data, 'geometry': route['geometry'], 'coordinates': route['coordinates'],
                'sampled_points': sampled, 'optimal_path_indices': list(range(len(sampled))),
                'astar_cost': route['distance'], 'astar_score': round(route['distance'], 4),
                'algorithm': self.ALGO_KEY, 'nodes_expanded': len(sampled), 'priority': priority}

    # ── Candidate generation ─────────────────────────────────────────────────
    def _get_stations(self, slat, slng, elat, elng, pad=0.05):
        lat1, lng1 = min(slat, elat) - pad, min(slng, elng) - pad
        lat2, lng2 = max(slat, elat) + pad, max(slng, elng) + pad
        try:
            return self.aqi_service.get_stations_in_bounds(lat1, lng1, lat2, lng2)
        except Exception as e:
            print(f"Station fetch failed: {e}")
            return []

    def _fetch_detour_candidates(self, base, slat, slng, elat, elng, priority):
        cfg = self.DETOUR_CONFIGS.get(priority, self.DETOUR_CONFIGS['balanced'])
        dk = min(cfg['max_km'], base['distance'] * cfg['dist_frac'])
        if dk <= 0:
            return []
        b = self._bearing(slat, slng, elat, elng)
        mid_lat, mid_lng = (slat + elat) / 2.0, (slng + elng) / 2.0
        out = []
        for side in ('left', 'right'):
            db = ((b + cfg['angle']) if side == 'right' else (b - cfg['angle'])) % 360
            wlat, wlng = self._dest(mid_lat, mid_lng, dk, db)
            try:
                alt = self.routing_service.get_route_via_waypoint(
                    (slng, slat), (wlng, wlat), (elng, elat))
                if alt and alt['distance'] > base['distance'] * 1.02:
                    out.append(alt)
            except Exception as e:
                print(f"Detour ({side}) failed: {e}")
        return out

    # ── Helpers ──────────────────────────────────────────────────────────────
    @staticmethod
    def _reconstruct(came_from, goal, start):
        path, curr = [], goal
        while curr is not None:
            path.append(curr); curr = came_from.get(curr)
        path.reverse()
        return path if path and path[0] == start else [start, goal]

    @staticmethod
    def _haversine(la1, lo1, la2, lo2):
        R = 6371.0; p1, p2 = math.radians(la1), math.radians(la2)
        dp, dl = math.radians(la2 - la1), math.radians(lo2 - lo1)
        a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
        return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    @staticmethod
    def _bearing(la1, lo1, la2, lo2):
        la1, la2 = math.radians(la1), math.radians(la2); dl = math.radians(lo2 - lo1)
        x = math.sin(dl) * math.cos(la2)
        y = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(dl)
        return (math.degrees(math.atan2(x, y)) + 360) % 360

    @staticmethod
    def _dest(lat, lon, dist, bearing):
        R = 6371.0; b = math.radians(bearing); la, lo = math.radians(lat), math.radians(lon)
        nla = math.asin(math.sin(la) * math.cos(dist / R) + math.cos(la) * math.sin(dist / R) * math.cos(b))
        nlo = lo + math.atan2(math.sin(b) * math.sin(dist / R) * math.cos(la),
                              math.cos(dist / R) - math.sin(la) * math.sin(nla))
        return math.degrees(nla), math.degrees(nlo)
