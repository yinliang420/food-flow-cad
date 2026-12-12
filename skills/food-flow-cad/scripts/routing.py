"""Search among authorized openings and route orthogonal legs within each room."""

from collections import defaultdict
from heapq import heappop, heappush
from itertools import pairwise, product
import math

from validate import _on_segment, _point, _point_in_polygon, _points, _segment_intersection

EPS = 1e-6


def edges(ring):
    return pairwise(ring + ring[:1])


def boundary(p, ring):
    return any(_on_segment(a, b, p, EPS) for a, b in edges(ring))


def bounds(points):
    x, y = zip(*points)
    return min(x), min(y), max(x), max(y)


def overlaps(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def penalty(a, b, used):
    cost = 0.0
    for c, d in used:
        relation, point = _segment_intersection(a, b, c, d, EPS)
        # On an A1 plot, near-coincident parallel segments can merge visually.
        if relation == "none":
            for axis in (0, 1):
                if a[axis] == b[axis] and c[axis] == d[axis] and abs(a[axis] - c[axis]) < 380:
                    lo, hi = sorted((a[1 - axis], b[1 - axis]))
                    left, right = sorted((c[1 - axis], d[1 - axis]))
                    cost += 2 * max(0.0, min(hi, right) - max(lo, left))
        if relation == "overlap":
            cost += 2500 + math.dist(a, b)
        elif relation == "proper" or (relation == "touch" and not (point in (a, b) and point in (c, d))):
            cost += 1200
    return cost


class Room:
    def __init__(self, zone, polygon, walls, obstacles, occupied, windows):
        self.windows = windows
        self.zone = zone
        self.poly = polygon
        self.box = bounds(polygon)
        x0, y0, x1, y1 = self.box
        self.gap = min(550.0, (x1 - x0) / 10, (y1 - y0) / 10)
        self.walls = [w for w in walls if overlaps(self.box, bounds(w))]
        self.blocks = [o for o in obstacles if overlaps(self.box, bounds(o))]
        self.used = [s for s in occupied if overlaps(self.box, bounds(s))]
        if "label" in zone:
            x, y = zone["label"]
            w = min((x1 - x0) * 0.36, max(400, len(zone.get("name", "")) * 300))
            h = min((y1 - y0) * 0.12, 540)
            self.blocks.append([(x - w, y - h), (x + w, y - h), (x + w, y + h), (x - w, y + h)])
        self.barriers = [*self.walls, *(e for o in self.blocks for e in edges(o))]

    def free(self, p):
        return (
            _point_in_polygon(p, self.poly, EPS)
            and not boundary(p, self.poly)
            and not any(_point_in_polygon(p, o, EPS) for o in self.blocks)
            and not any(_on_segment(a, b, p, EPS) for a, b in self.walls)
        )

    def anchor(self):
        key = self.zone["id"]
        if "anchor" in self.zone:
            pt = _point(self.zone["anchor"], key, "anchor")
            if not self.free(pt):
                raise ValueError(f"区域 {key} 的 anchor 不在内部或落入障碍物")
            return pt
        x0, y0, x1, y1 = self.box
        mid = ((x0 + x1) / 2, (y0 + y1) / 2)

        def available(p):
            return self.free(p) and not any(
                _on_segment(a, b, p, EPS) and p not in (a, b) for a, b in self.used
            )

        if available(mid):
            return mid
        samples = [
            (x0 + (x1 - x0) * i / 12, y0 + (y1 - y0) * j / 12) for i, j in product(range(1, 12), repeat=2)
        ]
        for p in sorted(samples, key=lambda q: math.dist(q, mid)):
            if available(p):
                return p
        raise ValueError(f"区域 {key} 内找不到可用交接点，请核实障碍物与 anchor")

    def clear(self, a, b):
        for c, d in edges(self.poly):
            relation, p = _segment_intersection(a, b, c, d, EPS)
            if relation != "none" and not (relation == "touch" and p in (a, b)):
                return False
        if not _point_in_polygon(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), self.poly, EPS):
            return False
        # A verified pass-through may be drawn on a continuous wall centreline.
        # Only allow a leg to terminate exactly at its actual insertion point.
        for c, d in self.barriers:
            relation, p = _segment_intersection(a, b, c, d, EPS)
            if relation == "none":
                continue
            if relation == "touch" and p in (a, b) and p in self.windows and (c, d) in self.walls:
                continue
            return False
        return True

    def walk(self, start, end):
        """Search an interior grid with offsets at walls, room corners and equipment."""
        if start == end:
            return 0.0, [start]
        if any(_point_in_polygon(p, o, EPS) for p in (start, end) for o in self.blocks):
            return None
        if (
            (start[0] == end[0] or start[1] == end[1])
            and self.clear(start, end)
            and not penalty(start, end, self.used)
        ):
            return math.dist(start, end), [start, end]
        axes = [{start[i], end[i]} for i in (0, 1)]
        for i in (0, 1):
            lo, hi = self.box[i], self.box[i + 2]
            values = {p[i] for p in self.poly}
            values.update(p[i] for segment in self.barriers for p in segment)
            values.update([start[i], end[i]])
            for v in values:
                axes[i].update(n for n in (v - self.gap, v + self.gap) if lo < n < hi)
        if len(axes[0]) * len(axes[1]) > 40000:
            raise ValueError(f"区域 {self.zone['id']} 的设备边界过密，请简化避障轮廓")
        nodes = {p for p in product(*axes) if self.free(p)}
        nodes.update([start, end])
        graph = defaultdict(list)
        for axis in (0, 1):
            rows = defaultdict(list)
            for p in nodes:
                rows[p[axis]].append(p)
            for row in rows.values():
                for a, b in pairwise(sorted(row)):
                    if self.clear(a, b):
                        cost = math.dist(a, b) + penalty(a, b, self.used)
                        graph[a].append((b, axis, cost))
                        graph[b].append((a, axis, cost))
        queue = [(0.0, start, -1)]
        best = {(start, -1): 0.0}
        prev = {}
        while queue:
            cost, p, axis = heappop(queue)
            if cost > best[p, axis]:
                continue
            if p == end:
                points = [end]
                while p != start:
                    p, before = prev[p, axis]
                    if before != axis:
                        points.append(p)
                    axis = before
                return cost, list(reversed(points))
            for q, d, length in graph[p]:
                new = cost + length + (250 if axis not in (-1, d) else 0)
                if new < best.get((q, d), math.inf):
                    best[q, d] = new
                    prev[q, d] = (p, axis)
                    heappush(queue, (new, q, d))
        return None


def openings(geometry, polys, kind):
    graph = defaultdict(list)
    for gate in geometry.get("fixtures", []):
        allowed = gate.get("allowed_kinds")
        if allowed is not None and (not isinstance(allowed, list) or kind not in allowed):
            continue
        typ = gate["kind"]
        if typ not in ("door", "swing", "double", "shutter", "pass") or (
            typ == "pass" and kind in ("people", "cleaning")
        ):
            continue
        p = tuple(gate["at"])
        halves = [z for z, ring in polys.items() if boundary(p, ring)]
        if len(halves) != 2:
            continue
        # Both rooms must share an edge, not merely touch at a corner.
        a, b = halves
        if not any(
            _segment_intersection(c, d, e, f, EPS)[0] == "overlap"
            for c, d in edges(polys[a])
            if _on_segment(c, d, p, EPS)
            for e, f in edges(polys[b])
            if _on_segment(e, f, p, EPS)
        ):
            continue
        for source, target in [(a, b), (b, a)]:
            if gate.get("only_from") in (None, source):
                graph[source].append((target, gate["id"], p))
    return graph


def plan_path(geometry, zone_ids, kind, *, forbidden=None, occupied=None):
    if not zone_ids:
        raise ValueError("请指定工序房间")
    zones = {z["id"]: z for z in geometry["zones"]}
    forbidden = set(forbidden or [])
    for key in zone_ids:
        if key not in zones or key in forbidden:
            raise ValueError(f"不存在或禁止进入的房间 {key}")
    polygons = {key: _points(z["polygon"], key, "polygon", 3) for key, z in zones.items()}
    for key, ring in polygons.items():
        if len(ring) < 3:
            raise ValueError(f"区域 {key} 闭合边界无效")
    rooms = {}
    windows = {
        tuple(f["at"])
        for f in geometry.get("fixtures", [])
        if f["kind"] == "pass" and f.get("existing") is True
    }
    graph = openings(geometry, polygons, kind)
    walls = [tuple(tuple(p) for p in wall) for wall in geometry.get("walls", [])]
    obstacles = [_points(o, "设备", "obstacles", 3) for o in geometry.get("obstacles", [])]
    used = [(tuple(a), tuple(b)) for path in occupied or [] for a, b in pairwise(path)]

    def room(key):
        if key not in rooms:
            rooms[key] = Room(zones[key], polygons[key], walls, obstacles, used, windows)
        return rooms[key]

    start = zone_ids[0]
    origin = room(start).anchor()
    destination = room(zone_ids[-1]).anchor()
    # Keep the current process index in the state. An intermediate stop only
    # requires traversing that room unless a specific handover point is given.
    queue = [(0.0, 0, start, origin, [origin], [], [start])]
    best = {}
    finished = None
    progress = 0
    while queue:
        cost, index, current, pt, chain, gates, passed = heappop(queue)
        if cost >= best.get((index, current, pt), math.inf) or (finished and cost >= finished[0]):
            continue
        best[index, current, pt] = cost
        progress = max(progress, index)
        if index == len(zone_ids) - 1:
            result = room(current).walk(pt, destination)
            if result and (not finished or cost + result[0] < finished[0]):
                finished = (cost + result[0], chain + result[1][1:], gates, passed)
            continue
        goal = zone_ids[index + 1]
        for nxt, door, portal in graph[current]:
            if nxt in forbidden or door in gates:
                continue
            if nxt != goal and (zones[nxt].get("transit") is not True or nxt in zone_ids[index + 2 :]):
                continue
            result = room(current).walk(pt, portal)
            if result is None:
                continue
            next_pt = portal
            new = cost + result[0]
            leg = chain + result[1][1:]
            step = index + int(nxt == goal)
            if nxt == goal and "anchor" in zones[nxt] and step < len(zone_ids) - 1:
                next_pt = room(nxt).anchor()
                inside = room(nxt).walk(portal, next_pt)
                if inside is None:
                    continue
                leg += inside[1][1:]
                new += inside[0]
            heappush(queue, (new, step, nxt, next_pt, leg, gates + [door], passed + [nxt]))
    if not finished:
        i = min(progress, len(zone_ids) - 2)
        names = " 到 ".join(zones[k].get("name", k) for k in zone_ids[i : i + 2])
        shared = {zone_ids[i], zone_ids[i + 1]}
        for gate in geometry.get("fixtures", []):
            p = tuple(gate["at"])
            if (
                all(boundary(p, polygons[z]) for z in shared)
                and p not in windows
                and any(_on_segment(a, b, p, EPS) for a, b in walls)
            ):
                raise ValueError(f"{names} 的开口 {gate['id']} 位于连续实墙上，请核对门洞及墙线")
        raise ValueError(
            f"{names} 没有符合线路类型 {kind} 的开口路径，请核对门禁、设备、墙线与开口中心是否在共享边上"
        )
    _, points, via, visited = finished
    return {"points": [list(p) for p in points], "via": via, "visited": visited}
