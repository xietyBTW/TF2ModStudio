"""
Стресс-тест одежды на руках: садит все вещи класса на модель рук, гнёт её
самыми разными кадрами анимаций от первого лица и считает, сколько пикселей
испорчено. Рисует как игра, без изнанки

Числа - проценты видимых пикселей рук и ткани:
  hole  на месте руки пустота
  open  пустота внутри рукава, видно его изнанку
  poke  рука прорвала ткань
  tear  ткань вытянута или сжата сильнее, чем с её собственными весами
  thin  ткань сжата вдвое и больше, какие бы веса ни были. Так виден фантик на
        запястье: с собственными весами вещи он такой же, и tear о нём молчит
  arm   рука заметно сдвинута относительно голой

Запуск:
  python scripts/arm_wear_stress.py                       # все классы, минуты три
  python scripts/arm_wear_stress.py spy --poses 12        # один класс подробнее
  python scripts/arm_wear_stress.py spy --find dressperado
  python scripts/arm_wear_stress.py spy --view v_watch_spy    # рука с часами
"""
import argparse
import copy
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")      # процессов и так по числу ядер
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np

from src.config.app_config import AppConfig
from src.data import viewmodel_anims
from src.services import model_decompile_service, smd_service, viewmodel_worker
from src.services.arm_wear import arms, build, catalog, companions, fit, garment, surface, tuck, twist
from src.services.game_vpk_reader import GameVpkReader
from src.services.mdl_anims import MdlAnims

COLUMNS = ("hole", "open", "poke", "tear", "thin", "arm")
#: viewmodel_fov 100, чтобы в кадр попал и локоть, по вертикали
W, H, FOV = 200, 125, 83.6
FOCAL = (H / 2) / np.tan(np.radians(FOV / 2))
_DELTA = 4                  # флаг STUDIO_DELTA: добавка к другой анимации, а не поза
_NEAR = 0.7                 # ближняя плоскость


def camera(point):
    """Вправо, вверх, вперёд"""
    return np.stack([-point[..., 0], point[..., 2], -point[..., 1]], -1)


def rotations(angles):
    (sr, sp, sy), (cr, cp, cy) = (np.moveaxis(f(angles), -1, 0) for f in (np.sin, np.cos))
    return np.stack([np.stack([cp * cy, sr * sp * cy - cr * sy, cr * sp * cy + sr * sy], -1),
                     np.stack([cp * sy, sr * sp * sy + cr * cy, cr * sp * sy - sr * cy], -1),
                     np.stack([-sp, sr * cp, cr * cp], -1)], -2)


def worlds(anims, frames):
    out = np.tile(np.eye(4), (len(frames), len(anims.bones), 1, 1))
    out[..., :3, :3], out[..., :3, 3] = rotations(frames[..., 3:]), frames[..., :3]
    for i, bone in enumerate(anims.bones):
        if bone.parent >= 0:
            out[:, i] = out[:, bone.parent] @ out[:, i]
    return out


def flat(tri):
    return np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])


def front(tri):
    return (flat(tri) * tri.mean(1)).sum(1) < 0


def cut(tri):
    """Треугольники у самой камеры мельчит, иначе они пропали бы целиком: игра
    отрезает от них только то, что за ближней плоскостью. С номерами исходных"""
    number, corners = np.arange(len(tri)), np.tile(np.eye(3), (len(tri), 1, 1))
    for _ in range(4):
        depth = camera(corners @ tri[number])[..., 2]
        halfway = (depth.min(1) <= _NEAR) & (depth.max(1) > _NEAR)
        if not halfway.any():
            break
        a, b, c = np.moveaxis(corners[halfway], 1, 0)
        ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
        corners = np.concatenate([corners[~halfway], *(np.stack(t, 1) for t in (
            (a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)))])
        number = np.concatenate([number[~halfway], *[number[halfway]] * 4])
    return number, corners


def draw(tri):
    """(номер треугольника или -1, доли углов) на каждый пиксель"""
    source, corners = cut(tri)
    seen = camera(corners @ tri[source])
    ok = (seen[..., 2] > _NEAR).all(1)
    seen = np.where(ok[:, None, None], seen, 1.0)
    x = W / 2 + seen[..., 0] / seen[..., 2] * FOCAL
    y = H / 2 - seen[..., 1] / seen[..., 2] * FOCAL
    ok &= (x.max(1) > 0) & (x.min(1) < W) & (y.max(1) > 0) & (y.min(1) < H)
    longest = np.max([np.hypot(x[:, i] - x[:, i - 1], y[:, i] - y[:, i - 1]) for i in range(3)], 0)
    # Точек на треугольник столько, чтобы не осталось пропусков, по размерам группами
    steps = np.ceil(longest * 1.25).clip(1, 400).astype(int)
    steps = np.where(steps > 8, (steps + 7) // 8 * 8, steps)
    found = []
    for count in np.unique(steps[ok]):
        rows = np.flatnonzero(ok & (steps == count))
        u, v = np.mgrid[:count + 1, :count + 1].reshape(2, -1)
        u, v = (a[u + v <= count] for a in (u, v))
        where = np.stack([1 - (u + v + 2 / 3) / (count + 1), (u + 1 / 3) / (count + 1), (v + 1 / 3) / (count + 1)], 1)
        px, py = ((a[rows] @ where.T).ravel().astype(int) for a in (x, y))
        inside = (px >= 0) & (px < W) & (py >= 0) & (py < H)
        found.append([a[inside] for a in (py * W + px, ((1 / seen[rows][..., 2]) @ where.T).ravel(),
                                          np.repeat(rows, len(where)), np.tile(where, (len(rows), 1)))])
    owner, place = np.full(W * H, -1), np.zeros((W * H, 3))
    if found:
        pixel, near, number, where = (np.concatenate(a) for a in zip(*found))
        order = np.lexsort((-near, pixel))
        pixel, first = np.unique(pixel[order], return_index=True)
        own = number[order[first]]
        owner[pixel] = source[own]
        place[pixel] = np.einsum("nk,nkc->nc", where[order[first]], corners[own])
    return owner, place


def stretch(rest, pose):
    """(наибольшее, наименьшее) растяжение треугольников"""
    def sides(tri):
        a, b = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
        length = np.maximum(np.linalg.norm(a, axis=1), 1e-6)
        return length, (a * b).sum(1) / length, np.maximum(np.linalg.norm(np.cross(a, b), axis=1) / length, 1e-6)

    (l0, x0, y0), (l1, x1, y1) = sides(rest), sides(pose)
    a, d = l1 / l0, y1 / y0
    b = (x1 - a * x0) / y0
    total = a * a + b * b + d * d
    root = np.sqrt(np.maximum(total ** 2 - 4 * (a * d) ** 2, 0))
    return np.sqrt((total + root) / 2), np.sqrt(np.maximum((total - root) / 2, 1e-9))


class Hands:
    def __init__(self, tf2_class, root, poses, view=""):
        tf = os.path.join(root, "tf")
        self.misc, self.root = os.path.join(tf, "tf2_misc_dir.vpk"), root
        self.reader = GameVpkReader([os.path.join(tf, "tf2_textures_dir.vpk"), self.misc])
        mdl = next((m for m in companions.MODELS.get(tf2_class, ()) if view and view in m), "")
        folder = model_decompile_service.ensure_decompiled(
            f"__vm_{view}" if mdl else f"__arms_{tf2_class}", self.misc,
            [mdl or viewmodel_anims.arms_mdl(tf2_class)]).directory
        main = smd_service.find_reference_smd(folder, view if mdl else "arms")
        look = companions.view(mdl, tf2_class, self.reader) if mdl else build.View(viewmodel_anims.animations_mdl(tf2_class))
        self.bodies = [arms.read(p, held=look.held) for p in (main, *viewmodel_worker._default_body_parts(folder, main))]
        player = garment.read(self.reader, f"models/player/{viewmodel_anims.CLASS_MODEL_STEM[tf2_class]}.mdl")
        self.skin = fit.Skin(player, self.bodies, look.watch)
        self.helpers = twist.helpers(look.moves, self.reader)
        self.turn = twist.Twist(self.helpers, self.skin.joints)
        self.index = {b: i for i, b in enumerate([*self.skin.joints, *self.turn.joints])}
        self.poses = self._pick(MdlAnims(self.reader.read(look.moves)), poses)
        bare = [self._bend(m, self.bodies, None) for _name, m in self.poses]
        self.bare = [draw(t[front(t)])[0] >= 0 for t in bare]

    def _pick(self, anims, count):
        """Стойки и самые непохожие на них кадры: сгиб кисти и ракурс видимой руки"""
        joints = list(self.skin.joints.values())
        number = {b.name.lower(): i for i, b in enumerate(anims.bones)}
        rest = np.array([np.linalg.inv(j.world) for j in joints])
        at = [number.get(j.name.lower(), -1) for j in joints]
        own = {j.name.lower(): i for i, j in enumerate(joints)}
        names, mats, looks = [], [], []
        for name, offset in anims.anims.items():
            if anims._int(offset + 12) & _DELTA:
                continue
            frames = anims.frames(name)
            pick = np.unique(np.linspace(0, len(frames) - 1, min(len(frames), 12)).astype(int))
            world = worlds(anims, frames[pick])
            pose = np.stack([world[:, k] @ rest[i] if k >= 0 else np.tile(np.eye(4), (len(pick), 1, 1))
                             for i, k in enumerate(at)]
                            + [self._helper(world, frames[pick], h, number) for h in self.helpers], 1)
            look = []
            for side in (s for s in "rl" if f"bip_hand_{s}" in own):
                hand, arm = pose[:, own[f"bip_hand_{side}"]], pose[:, own[f"bip_lowerarm_{side}"], :3, :3]
                place = camera(hand[:, :3, :3] @ joints[own[f"bip_hand_{side}"]].world[:3, 3] + hand[:, :3, 3])
                half = place[:, 2] / FOCAL * 1.1
                shown = (place[:, 2] > 2) & (abs(place[:, 0]) < half * W / 2) & (abs(place[:, 1]) < half * H / 2)
                turn = arm.transpose(0, 2, 1) @ hand[:, :3, :3]
                look.append(np.where(shown[:, None], np.concatenate(
                    [turn.reshape(-1, 9), camera(arm).reshape(-1, 9) * 0.4, np.ones((len(pick), 1))], 1), 0))
            names += [f"{name} {k}" for k in pick]
            mats += list(pose)
            looks += list(np.concatenate(look, 1))
        looks = np.array(looks)
        seen = np.flatnonzero(looks.any(1))
        chosen = [i for i in seen if names[i].endswith("idle 0")][:4] or [seen[0]]
        while len(chosen) < count:
            far = np.min([np.linalg.norm(looks[seen] - looks[c], axis=1) for c in chosen], 0)
            chosen.append(seen[int(far.argmax())])
        return [(names[i], mats[i]) for i in chosen]

    def _helper(self, world, frames, bone, number):
        """Кость скрутки в кадрах анимации"""
        local = np.tile(np.eye(4), (len(frames), 1, 1))
        turn = bone.follow(twist.quaternion(frames[:, number[bone.hand.lower()], 3:]))
        local[:, :3, :3], local[:, :3, 3] = rotations(np.stack(twist.euler(turn.T), -1)), bone.position
        rest = next(j.world for j in self.skin.joints.values() if j.name == bone.hand)
        return world[:, number[bone.parent.lower()]] @ local @ np.linalg.inv(rest)

    def _bend(self, pose, bodies, keep):
        """Видимые треугольники рук в позе"""
        out = []
        for i, body in enumerate(bodies):
            corner = np.repeat(~body.prop() if keep is None else keep[i] & ~body.prop(), 3)
            bone, weight = tuck._table(body.links, self.index)
            out.append(surface.skinned(pose, body.position[corner], body.normal[corner], bone[corner],
                                       weight[corner])[0].reshape(-1, 3, 3))
        return np.concatenate(out)

    def check(self, model):
        """{поза: проценты по COLUMNS}. Пусто - вещь рук не касается"""
        own, follow = [], self.skin._bend.follow
        self.skin._bend.follow = lambda at, weight: own.append(weight) or follow(at, weight)
        try:
            piece = self.skin.seat(garment.read(self.reader, model))
        finally:
            del self.skin._bend.follow
        if piece is None:
            return {}
        bodies = copy.deepcopy(self.bodies)
        for body in bodies:
            tuck.refine(body, piece)
            self.turn.refine(body)
        before = copy.deepcopy(bodies)
        keep = [tuck.tuck(body, piece) for body in bodies]
        for body in (*bodies, *before):
            self.turn.join(body)
        # Вместо развёртки номер треугольника и место в нём: по ним видно, где
        # лежала бы ткань с собственными весами, пока её не мельчили
        count = len(piece.position)
        spot = np.column_stack([np.arange(count) // 3, np.tile(np.eye(3), (count // 3, 1))])
        look = self.turn.wear(build.lined(replace(piece, uv=spot), self.skin.joints))
        owner, share = look.uv[:, 0].round().astype(int), look.uv[:, 1:]
        cloth = look.position, look.normal, *tuck._table(look.links, self.index)
        plain_cloth = piece.position, piece.normal, *tuck._table(arms.sparse(own[0], self.skin._bend.order), self.index)
        rest = look.position.reshape(-1, 3, 3)
        still = np.tile(np.eye(4), (len(self.index), 1, 1))
        covered = _over(self._bend(still, bodies, keep), rest, 0.05, 3.0)
        out = {}
        for (name, pose), bare in zip(self.poses, self.bare):
            arm, plain = self._bend(pose, bodies, keep), self._bend(pose, before, keep)
            worn = surface.skinned(pose, *cloth)[0].reshape(-1, 3, 3)
            alone = surface.skinned(pose, *plain_cloth)[0].reshape(-1, 3, 3)[owner]
            alone = np.einsum("nk,nkc->nc", share, alone).reshape(-1, 3, 3)
            values = _measure(arm, plain, rest, worn, alone, bare, covered)
            if values:
                out[name] = values
        return out


def _over(tri, cloth, inside, outside):
    """Над какими треугольниками ткань лежит целиком"""
    facing = np.repeat(surface.unit(flat(cloth))[:, None], 3, 1)
    way = np.repeat(surface.unit(flat(tri)), 3, 0)
    height = surface.along(tri.reshape(-1, 3), way, cloth, facing, inside, outside).height
    return np.isfinite(height).reshape(-1, 3).all(1)


def _measure(arm, plain, rest, worn, alone, bare, covered):
    tri = np.concatenate([arm, worn])
    shown = front(tri)
    owner, place = draw(np.where(shown[:, None, None], tri, 1e9))
    pixel = np.flatnonzero(owner >= 0)
    if len(pixel) < 80:                 # руки в кадре почти нет
        return None
    hollow = (owner < 0) & (draw(tri)[0] >= 0)
    owner, place = owner[pixel], place[pixel]
    is_arm = owner < len(arm)
    (high, low), (high0, low0) = stretch(rest, worn), stretch(rest, alone)
    torn = ((high > 1.5) & (high > high0 * 1.25)) | ((low < 0.5) & (low < low0 * 0.8))
    thin = (low < 0.5) & (high < 1.5)
    moved = np.linalg.norm(arm - plain, axis=2)
    visible = np.unique(owner[is_arm])
    visible = visible[covered[visible]]
    poke = np.isin(owner, visible[_over(arm[visible], worn, 1.5, 0.05)]).sum() if len(visible) else 0
    cloth = owner[~is_arm] - len(arm)
    counts = ((hollow & bare).sum(), (hollow & ~bare).sum(), poke, torn[cloth].sum(), thin[cloth].sum(),
              ((moved[owner[is_arm]] * place[is_arm]).sum(1) > 0.5).sum())
    return [round(100.0 * float(c) / len(pixel), 1) for c in counts]


def models(tf2_class, root, misc):
    """{модель: имя вещи и стиля}"""
    out = {}
    for item in catalog.items(tf2_class, root, misc):
        for style in item["styles"]:
            out.setdefault(style["model"], " ".join(filter(None, (item["name"], style["name"]))))
    return out


def run(job):
    """Одна доля вещей класса: [(класс, вещь, {поза: проценты})]"""
    tf2_class, root, poses, find, view, part, parts = job
    hands = Hands(tf2_class, root, poses, view)
    wanted = [(m, n) for m, n in models(tf2_class, root, hands.misc).items() if find in n.lower()]
    return [(tf2_class, name, hands.check(model)) for model, name in wanted[part::parts]]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("classes", nargs="*", default=[], metavar="класс")
    parser.add_argument("--poses", type=int, default=5)
    parser.add_argument("--find", default="", help="часть английского названия вещи")
    parser.add_argument("--view", default="", help="модель вместо рук класса, где у руки свой меш")
    parser.add_argument("--worst", type=int, default=5)
    args = parser.parse_args()
    root = AppConfig.get_tf2_game_folder()
    classes = args.classes or list(viewmodel_anims.CLASS_MODEL_STEM)
    parts = 1 if args.find else 2
    jobs = [(c, root, args.poses, args.find.lower(), args.view, i, parts) for c in classes for i in range(parts)]
    with ProcessPoolExecutor(min(len(jobs), max(1, (os.cpu_count() or 2) - 1))) as pool:
        rows = [(c, name, pose, values) for part in pool.map(run, jobs)
                for c, name, got in part for pose, values in got.items()]
    if not rows:
        print("Таких вещей на руках нет")
        return
    print(f"{'среднее':10}" + "".join(f"{c:>8}" for c in COLUMNS))
    for c in (*classes, None):
        own = np.array([v for k, _n, _p, v in rows if c in (None, k)])
        if len(own):
            print(f"{c or 'все':10}" + "".join(f"{v:8.2f}" for v in own.mean(0)))
    for i, column in enumerate(COLUMNS):
        print(f"\n{column}, худшие")
        for c, name, pose, values in sorted(rows, key=lambda r: -r[3][i])[:args.worst]:
            print(f"  {values[i]:5.1f}  {c} | {name} | {pose}")


if __name__ == "__main__":
    main()
