"""
Строки стилей игровой таблицы скинов в сборке

Правило одно для всех моделей: материал, добавленный в стиль, свой только
у этого стиля, остальные общие с базой. Таблицу задаёт Valve, поэтому
сборка переписывает ячейки строк стилей (style_cells):
  • материал не в стиле, а Valve его там меняет (кровь катаны) - в ячейку
    базовый материал: человек убрал карточку и ждёт в игре базу;
  • материал в стиле со своей картинкой, а Valve его там не меняет - своё
    имя `<материал>_<стиль>`, иначе картинке негде лежать в моде.
Материал в стиле без своей картинки остаётся игровым оригиналом стиля, а
на своей геометрии - базой: игровая картинка нарисована под стоковую
развёртку (PreviewTextureState.underlay и answer)
"""

from typing import Callable, Dict, Iterator, List, Optional, Tuple

from src.data.item_kinds import kind_of
from src.shared.constants import EXTRA_TEX_USE_GAME_ORIGINAL, EXTRA_TEX_USE_MAIN, Team
from src.domain.preview.texture_state import is_decor


def applies(mode: str) -> bool:
    """У кого бывают стили строкой скина: оружие и шапки (hat_skins)"""
    kind = kind_of(mode)
    return kind.is_weapon or kind.is_hat


def answer(t, material: str) -> Optional[str]:
    """Ответ сборке на материал: на своей геометрии строка стиля без своей
    картинки получает базу, остальное решает build_answer"""
    slot = t.build_slot(material)
    if slot and slot[1] and t.custom_geometry() and not t.own_at(*slot):
        return t.underlay(*slot)
    return t.build_answer(material)


def _style_rows(p) -> Iterator[Tuple[int, int, str]]:
    """(стиль, строка таблицы, команда строки) у стилей игровой таблицы:
    у стиля бывает несколько одинаковых строк и своя синяя"""
    table = p.textures.table
    if p.own_styles or p.custom_vpk_mode or not table:
        return
    for _label, style in (p.textures.skin_info or {}).get('styles') or ():
        style = int(style)
        rows = set(table.style_rows(style)) | {table.blu_row(style)}
        for row in sorted(rows - {0}):
            if row < len(table):
                yield style, row, Team.BLU if table.red_row(row) != row else Team.RED


def style_cells(p) -> Tuple[Dict[int, Dict[int, str]], Dict[str, str]]:
    """({строка: {столбец: материал}}, {новый материал: картинка}) - что
    переписать в строках стилей $texturegroup и чем заполнить новые имена"""
    t = p.textures
    head = t.table.rows[0] if t.table else []
    # Синюю строку стиля сравниваем с синей базой: с красной у линзы каски
    # всегда расходилось, и своя синяя картинка стиля в мод не попадала
    blue_head = t.table.rows[1] if t.table and t.table.is_team_row(1) else head
    cells: Dict[int, Dict[int, str]] = {}
    files: Dict[str, str] = {}
    for style, row, team in _style_rows(p):
        chosen = p.skin_chosen.get(style) or set()
        line = t.table.rows[row]
        own_head = blue_head if team == Team.BLU else head
        for card in t.material_names:
            col = t.col_of(card)
            if is_decor(card) or not 0 <= col < min(len(head), len(own_head), len(line)):
                continue
            base, valve = own_head[col], line[col]
            if card not in chosen:
                if valve.lower() != base.lower():
                    cells.setdefault(row, {})[col] = base
                continue
            own = t.own_at(card, row, team) or t.inherited(card, row, team)
            if own and valve.lower() == base.lower():
                name = f"{head[col]}_{p.style_suffix(style)}{'_blue' if team == Team.BLU else ''}".lower()
                cells.setdefault(row, {})[col] = name
                files[name] = own
    return cells, files


def shown_material(p, mode: str, card: str) -> str:
    """Материал шапки, который рисует карточка в открытой строке скина, '' -
    тот же, что в базе. Стиль и своя строка предмета ведут каждый в свой VMT"""
    t = p.textures
    row, col = t.style_row, t.col_of(card) if card else 0
    if not (kind_of(mode).is_hat and row and 0 <= row < len(t.table) and col >= 0):
        return ''
    name = t.table.name_at(row, col)
    return name if name and name.lower() != t.table.name_at(0, col).lower() else ''


def own_row_kept(p) -> Dict[int, Dict[str, str]]:
    """Картинки строки, которая и есть предмет (бронзовый значок): для него это
    база, и смена геометрии того же предмета их не снимает"""
    own = int(getattr(p.worn_item, 'skin', 0) or 0)
    return {r: dict(m) for r, m in p.textures.skin_overrides.items() if own and r == own}


def own_row_keys(p, mode: str, by_card: Dict[str, dict]) -> Dict[str, dict]:
    """Настройки карточек под именами материалов сборки. У предмета со своей
    строкой скина главная карточка ('') - не главный материал модели: у него
    это материал соседнего предмета"""
    own = int(getattr(p.worn_item, 'skin', 0) or 0)
    if not own or p.textures.style_row != own:
        return dict(by_card)
    return {shown_material(p, mode, card) or card: value for card, value in by_card.items()}


def gold_images(p, mode: str, is_gold: Callable[[str], bool]) -> Dict[str, str]:
    """
    {материал `_gold` строки стиля: своя картинка} у шапок

    Сборка считает такое имя австралием и о нём не спрашивает, а у медали это
    её обычная строка (ESL, первое место)
    """
    out: Dict[str, str] = {}
    if not kind_of(mode).is_hat:
        return out
    for _style, row, _team in _style_rows(p):
        for name in p.textures.table.rows[row]:
            slot = p.textures.build_slot(name) if is_gold(name) else None
            own = p.textures.own_at(*slot) if slot and slot[1] == row else None
            if own:
                out[name] = own
    return out


def materials_to_ask(p) -> List[str]:
    """
    Материалы строк стилей, которые есть что положить в мод

    Сборка спрашивает материалы базовой строки, а материал, который есть
    только в строке стиля (`c_energydrink_purp` Критоколы), обходила - своя
    картинка стиля в мод не попадала. Ячейки, которые style_cells заменит,
    в модели уже не встретятся
    """
    t = p.textures
    if not t.table:
        return []
    cells, _files = style_cells(p)
    head = {n.lower() for n in t.table.rows[0]}
    names: List[str] = []
    for _style, row, _team in _style_rows(p):
        names += [n for col, n in enumerate(t.table.rows[row])
                  if col not in cells.get(row, {})
                  and n.lower() not in head and n not in names]
    return [n for n in names if not t.is_variant_material(n)
            and answer(t, n) not in (None, EXTRA_TEX_USE_MAIN, EXTRA_TEX_USE_GAME_ORIGINAL)]
