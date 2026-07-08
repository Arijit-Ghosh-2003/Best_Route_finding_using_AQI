"""Dijkstra (uniform-cost) route optimizer — AQI-aware.

Drop-in alternative to AStarOptimizer, mirroring how ACOOptimizer is wired: it
REUSES the entire A* pipeline (candidate-route fetching, AQI interpolation,
branching graph construction and every geo helper) and only replaces the graph
*search* step. Where A* orders its frontier by f(n) = g(n) + h(n), Dijkstra
orders purely by g(n) — i.e. it is A* with the heuristic h(n) = 0.

Both algorithms are optimal, so they return the *same* least-cost route; the
difference is efficiency: Dijkstra has no goal-directed heuristic, so it
typically expands more graph nodes (reported as `nodes_expanded`).
"""
from .astar_optimizer import AStarOptimizer


class DijkstraOptimizer(AStarOptimizer):
    ALGO_KEY = 'dijkstra'

    def astar(self, graph, points, start, goal, priority='balanced'):
        """Search-hook override: run Dijkstra instead of A*.

        Same signature and (path, cost, nodes_expanded) return contract as
        AStarOptimizer.astar, so the inherited pipeline is unaware of the swap.
        `points` and `priority` are ignored — Dijkstra needs no heuristic.
        """
        return self.dijkstra(graph, start, goal)
