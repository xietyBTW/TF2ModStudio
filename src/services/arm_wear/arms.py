"""Меш рук класса: чтение и запись reference SMD с сохранением нетронутых строк"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Collection, Dict, List, Mapping, NamedTuple, Optional, Sequence, Tuple, TypeVar

import numpy as np

from src.data.viewmodel_anims import ARMS_PROP_MATERIALS
from src.services import smd_pose
from src.services.arm_wear.surface import halve, islands, unit
from src.shared.byte_lru import ByteLru


Links = List[Tuple[int, float]]
_MAX_LINKS = 3              # studiomdl берёт не больше трёх костей на вершину
_ROW = "  %d " + "%.6f " * 8 + "%d "
_T = TypeVar("_T")
_ready = ByteLru(6)         # штук, а не байт: у класса их две, для рук и для вещей на них


@dataclass(frozen=True)
class Joint:
    name: str
    parent: int
    world: np.ndarray       # 4x4 позы покоя


class Alike(NamedTuple):
    """Деталь рук, которая уже как у персонажа"""
    inner: bool             # под рукавом: манжета рубашки
    spare: float            # на сколько она толще, чем у него


@dataclass
class Body:
    """Один SMD модели рук. Углы треугольников подряд, как в Garment"""
    path: str                             # имя файла: оно у всех копий разборки одно
    head: str                             # всё до секции triangles
    joints: Dict[int, Joint]
    material: List[str]                   # по треугольникам
    rows: List[str]                       # строка SMD каждого угла, у поправленного пустая: соберёт её запись
    position: np.ndarray                  # (3T, 3)
    normal: np.ndarray                    # (3T, 3)
    uv: np.ndarray                        # (3T, 2)
    links: List[Links]
    part: np.ndarray                      # (T,) связная деталь: перчатка, рукав, кисть
    given: List[str]                      # материалы, как они записаны в файле
    origin: np.ndarray                    # (T,) номер треугольника в файле
    bases: Mapping[str, str]              # {материал части: материал рук}
    alike: Dict[int, Alike] = field(default_factory=dict)      # {деталь (part): ...}, см. sleeve
    held: Collection[str] = ARMS_PROP_MATERIALS               # материалы того, что лежит в руке, строчные

    def copy(self) -> "Body":
        """Правится отдельно. Веса угла никто не меняет, их только заменяют"""
        return replace(self, material=list(self.material), rows=list(self.rows), links=list(self.links), alike=dict(self.alike),
                       position=self.position.copy(), normal=self.normal.copy(), uv=self.uv.copy())

    def stamp(self) -> int:
        return hash((self.path, self.head, *self.material, *self.given, *self.rows, *self.bases.items(), repr(self.alike),
                     self.position.tobytes(), self.normal.tobytes(), self.uv.tobytes(), *sorted(self.held)))

    def prop(self) -> np.ndarray:
        """Треугольники ракеты в руке солдата и часов шпиона: они в этом же меше, но не рука"""
        return np.array([name.lower() in self.held for name in self.material], bool)

    def named(self, t: int) -> str:
        """Материал треугольника для файла: отданный части остаётся за ней"""
        given = self.given[self.origin[t]]
        return given if self.bases.get(given, given) == self.material[t] else self.material[t]

    def move(self, corner: int, position: Sequence[float], links: Links) -> None:
        self.position[corner] = position
        self.links[corner] = links
        self.rows[corner] = ""

    def wrap(self, corner: int, uv: Sequence[float]) -> None:
        self.uv[corner] = uv
        self.rows[corner] = ""

    def refine(self, wanted: Callable[[np.ndarray, np.ndarray], np.ndarray], passes: int = 3) -> None:
        """Делит пополам рёбра, на которые указал `wanted(начала, концы)`

        Решение зависит только от концов ребра, поэтому соседние треугольники
        делятся одинаково и щелей между ними нет. Предмет в руке остаётся как есть
        """
        for _ in range(passes):
            start = np.arange(len(self.rows))
            end = start - start % 3 + (start + 1) % 3
            cut = wanted(self.position[start], self.position[end]).reshape(-1, 3)
            cut[self.prop()] = False
            if not cut.any():
                return
            self.split(cut)

    def split(self, cut: np.ndarray) -> None:
        """`cut[t, k]` - делить ли ребро k, k+1"""
        a, b, parent = halve(cut)
        whole = a == b
        position = (self.position[a] + self.position[b]) / 2
        normal = np.where(whole[:, None], self.normal[a], unit(self.normal[a] + self.normal[b]))
        uv = (self.uv[a] + self.uv[b]) / 2
        self.rows = [self.rows[i] if own else "" for i, own in zip(a.tolist(), whole.tolist())]
        self.position, self.normal, self.uv, self.links = position, normal, uv, halved(self.links, a, b)
        self.material = [self.material[t] for t in parent]
        self.part, self.origin = self.part[parent], self.origin[parent]


def kept(what: tuple, bodies: Sequence[Body], make: Callable[[List[Body]], Tuple[List[Body], _T]]) -> Tuple[List[Body], _T]:
    """`make(bodies)`: (руки, что к ним посчитано). Считается это секунды и от вещей не
    зависит, поэтому последнее лежит готовым. `what` - от чего ещё зависит ответ"""
    key = (*what, *(body.stamp() for body in bodies))
    if (found := _ready.get(key)) is None:
        found = make([body.copy() for body in bodies])
        _ready.put(key, found, 1)
    return [body.copy() for body in found[0]], found[1]


def blend_links(pairs: Sequence[Tuple[Links, float]]) -> Links:
    """Веса нескольких вершин одним списком: три главные кости, сумма 1"""
    total: Dict[int, float] = {}
    for links, share in pairs:
        for b, w in links:
            if w * share > 0:
                total[int(b)] = total.get(int(b), 0.0) + float(w * share)
    best = sorted(total.items(), key=lambda p: (-p[1], p[0]))[:_MAX_LINKS]
    whole = sum(w for _b, w in best)
    return [(b, w / whole) for b, w in best]


def halved(links: Sequence[Links], a: np.ndarray, b: np.ndarray) -> List[Links]:
    """Веса углов после surface.halve"""
    out = [links[i] for i in a.tolist()]
    # Середина ребра приходится на несколько углов
    ready: Dict[Tuple[int, int], Links] = {}
    cut = np.flatnonzero(a != b)
    for c, i, j in zip(cut.tolist(), a[cut].tolist(), b[cut].tolist()):
        if (i, j) not in ready:
            ready[i, j] = blend_links([(links[i], 1.0), (links[j], 1.0)])
        out[c] = ready[i, j]
    return out


def numbered(joints: Mapping[int, Joint]) -> Dict[str, int]:
    """Номера костей по именам, имена строчные"""
    return {j.name.lower(): b for b, j in joints.items()}


def main_bones(links: Sequence[Links]) -> np.ndarray:
    """(N,) за какую кость каждый угол держится сильнее всего"""
    return np.array([max(own, key=lambda p: p[1])[0] for own in links], int)


def dense(links: Sequence[Links], order: Sequence[int]) -> np.ndarray:
    """Веса таблицей (вершина, кость): столбцы в порядке `order`"""
    column = {b: i for i, b in enumerate(order)}
    out = np.zeros((len(links), len(column)))
    for i, own in enumerate(links):
        for b, w in own:
            out[i, column[b]] += w
    return out


def sparse(weight: np.ndarray, order: Sequence[int]) -> List[Links]:
    """Обратно в списки: три главные кости, сумма 1"""
    best = np.argsort(-weight, axis=1, kind="stable")[:, :_MAX_LINKS]
    part = np.take_along_axis(weight, best, 1)
    part = np.where(part > 1e-4, part, 0.0)
    part /= part.sum(1, keepdims=True)
    return [[(int(order[b]), float(w)) for b, w in zip(bones, own) if w > 0] for bones, own in zip(best, part)]


def lines(mesh, corner: np.ndarray) -> List[str]:
    """Углы `corner` строками SMD, `mesh` - Body или Piece"""
    values = np.column_stack([mesh.position, mesh.normal, mesh.uv])[corner].tolist()
    return [_ROW % (links[0][0], *own, len(links)) + " ".join([f"{b} {w:.6f}" for b, w in links])
            for own, links in zip(values, (mesh.links[c] for c in corner.tolist()))]


def read(path: str, bases: Optional[Mapping[str, str]] = None,
         held: Collection[str] = ARMS_PROP_MATERIALS) -> Body:
    """`bases` - {материал части: материал рук, от которого она отделена}: вещь
    садится на руки одинаково, делили их на части или нет. `held` - см. Body"""
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    at = next(i for i, line in enumerate(lines) if line.strip() == "triangles")
    material: List[str] = []
    rows: List[str] = []
    i = at + 1
    while i + 3 < len(lines) and lines[i].strip() != "end":
        material.append(lines[i].strip())
        rows += lines[i + 1:i + 4]
        i += 4
    numbers = [r.split() for r in rows]
    values = np.array([n[1:9] for n in numbers], float).reshape(-1, 8)
    bases = bases or {}
    return Body(path=Path(path).name, head="\n".join(lines[:at]) + "\n", joints=_joints(path),
                material=[bases.get(m, m) for m in material], rows=rows, position=values[:, :3], normal=values[:, 3:6],
                uv=values[:, 6:], links=[_links(n) for n in numbers],
                part=islands(values[:, :3])[::3],
                given=material, origin=np.arange(len(material)), bases=bases, held=held)


def write(body: Body, path: str, keep: np.ndarray, extra: Sequence[str] = ()) -> None:
    """`keep` - какие треугольники оставить, `extra` - готовые блоки новых"""
    out, rows = [body.head, "triangles\n"], list(body.rows)
    fresh = np.flatnonzero(np.repeat(keep, 3) & np.array([not text for text in rows], bool))
    for c, text in zip(fresh.tolist(), lines(body, fresh)):
        rows[c] = text
    for t in np.flatnonzero(keep):
        out.append("\n".join([body.named(t), *rows[3 * t:3 * t + 3]]) + "\n")
    out += [block + "\n" for block in extra]
    Path(path).write_text("".join([*out, "end\n"]), encoding="utf-8")


def _links(parts: Sequence[str]) -> Links:
    """Без списка весов угол целиком на кости из начала строки"""
    count = int(parts[9]) if len(parts) > 9 else 0
    found = [(int(parts[10 + 2 * k]), float(parts[11 + 2 * k])) for k in range(count)]
    rest = 1.0 - sum(w for _b, w in found)
    if rest > 1e-4:
        found.append((int(parts[0]), rest))
    return found


def _joints(path: str) -> Dict[int, Joint]:
    table = smd_pose.parse_node_table(path)
    worlds = smd_pose.world_matrices({b: p for b, (_n, p) in table.items()}, smd_pose.parse_frame0(path))
    out = {}
    for b, (name, parent) in table.items():
        if b in worlds:
            m = np.eye(4)
            m[:3] = np.array(worlds[b]).reshape(3, 4)
            out[b] = Joint(name, parent, m)
    return out
