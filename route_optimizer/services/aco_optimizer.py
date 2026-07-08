"""Ant Colony Optimization (ACO) route optimizer — AQI-aware.

Drop-in alternative to AStarOptimizer. It REUSES the entire A* pipeline
(candidate-route fetching, AQI sampling, graph construction, composite
scoring and every geo helper) and only replaces the graph *search* step:
instead of A*'s heuristic best-first search, a colony of artificial ants
stochastically builds start→goal paths, reinforcing low-cost edges with
pheromone so the colony converges on a low (distance + AQI) route.

The search is a **Max-Min Ant System (MMAS)** variant (Stützle & Hoos, 2000):
  * only the best ants deposit pheromone (iteration-best + global-best), and
  * every trail is clamped to a band [tau_min, tau_max].
Plain "every ant deposits" Ant System converges prematurely onto the first
decent path it finds; the min/max bounds keep exploration alive so the colony
reliably reaches the true optimum on these small route graphs.

Because ACOOptimizer subclasses AStarOptimizer and overrides `astar()`,
`find_optimal_route`, `compare_routes` and `_score_route` all work unchanged
and simply consume ACO's result.
"""
import random
from .astar_optimizer import AStarOptimizer


class ACOOptimizer(AStarOptimizer):
    ALGO_KEY = 'aco'
    # ── ACO / MMAS hyper-parameters ─────────────────────────────────────────
    N_ANTS         = 25     # ants released per iteration
    N_ITERATIONS   = 80     # colony generations
    ALPHA          = 1.0    # pheromone (trail) influence
    BETA           = 1.5    # visibility (1/cost) influence
    RHO            = 0.15   # pheromone evaporation rate (0..1)
    Q              = 1.0    # pheromone deposited per unit of 1/cost
    TAU0           = 10.0   # initial trail — MMAS starts high (≈tau_max) to explore widely
    TAU_MIN_RATIO  = 50.0   # tau_min = tau_max / TAU_MIN_RATIO  (MMAS band)
    SEED           = 42     # fixed seed → reproducible runs (None for random)

    def astar(self, graph, points, start, goal, priority='balanced'):
        """Search hook override: run ACO instead of A*.

        Same signature and (path, cost) return contract as
        AStarOptimizer.astar, so the inherited pipeline is unaware of the swap.
        """
        return self.aco_search(graph, points, start, goal, priority)

    def aco_search(self, graph, points, start, goal, priority='balanced'):
        """Find a low-cost start→goal path over the pre-weighted graph (MMAS)."""
        rng = random.Random(self.SEED)
        # visibility eta = 1/cost for every directed edge (higher = more desirable)
        eta = {i: {j: 1.0 / (w + 1e-9) for j, w in nbrs.items()}
               for i, nbrs in graph.items()}
        tau = {i: {j: self.TAU0 for j in nbrs} for i, nbrs in graph.items()}
        tau_max = self.TAU0
        tau_min = self.TAU0 / self.TAU_MIN_RATIO

        best_path, best_cost = None, float('inf')
        walks = 0   # ant path-constructions performed (search-effort counter)
        for _ in range(self.N_ITERATIONS):
            iter_best_path, iter_best_cost = None, float('inf')
            for _ in range(self.N_ANTS):
                walks += 1
                path, cost = self._walk(graph, eta, tau, start, goal, rng)
                if path is None:
                    continue
                if cost < iter_best_cost:
                    iter_best_cost, iter_best_path = cost, path
                if cost < best_cost:
                    best_cost, best_path = cost, path
            if iter_best_path is None:
                continue
            # evaporate every trail
            for i in tau:
                for j in tau[i]:
                    tau[i][j] *= (1.0 - self.RHO)
            # only the elite ants reinforce their trails (iteration-best + global-best)
            for path, cost in ((iter_best_path, iter_best_cost),
                               (best_path, best_cost)):
                deposit = self.Q / max(cost, 1e-9)
                for a, b in zip(path, path[1:]):
                    if b in tau.get(a, {}):
                        tau[a][b] += deposit
            # MMAS: recompute band from the best cost and clamp all trails into it
            tau_max = 1.0 / (self.RHO * max(best_cost, 1e-9))
            tau_min = tau_max / self.TAU_MIN_RATIO
            for i in tau:
                for j in tau[i]:
                    tau[i][j] = min(tau_max, max(tau_min, tau[i][j]))

        if best_path is None:
            return [start, goal], float('inf'), walks
        return best_path, best_cost, walks

    def _walk(self, graph, eta, tau, start, goal, rng):
        """One ant builds a start→goal path via pheromone-biased roulette choice."""
        path, cost, curr = [start], 0.0, start
        visited = {start}
        while curr != goal:
            nbrs = graph.get(curr, {})
            choices = [j for j in nbrs if j not in visited]   # graph is forward-only
            if not choices:
                return None, float('inf')                     # dead end (shouldn't happen)
            weights = [(tau[curr][j] ** self.ALPHA) * (eta[curr][j] ** self.BETA)
                       for j in choices]
            nxt = self._roulette(choices, weights, rng)
            cost += graph[curr][nxt]
            path.append(nxt); visited.add(nxt); curr = nxt
        return path, cost

    @staticmethod
    def _roulette(choices, weights, rng):
        """Weighted random pick (roulette-wheel selection)."""
        total = sum(weights)
        if total <= 0:
            return rng.choice(choices)
        r = rng.random() * total
        upto = 0.0
        for c, w in zip(choices, weights):
            upto += w
            if upto >= r:
                return c
        return choices[-1]
