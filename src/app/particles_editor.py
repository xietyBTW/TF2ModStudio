"""
Редактор частиц: разобранный PCF, его правка, история и сборка

Живёт отдельно от сеанса предмета: эффект открывают из своего раздела, у него
своя история отмены и своя сцена с моделью для контрольных точек. От сеанса
нужны только пути к игре (`tf2_paths`) и очередь событий страницы (`_put`)

Доступ - `session().particles`; `api.py` зовёт его методы напрямую
"""

from __future__ import annotations

import os
import re
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

from src.app import export_names, gif_question
from src.app.edit_history import EditHistory
from src.app.particle_effects_catalog import EffectCatalog
from src.app.particle_simple_panel import SimplePanel
from src.data.translations import tr
from src.services import picture_check
from src.services.particle_editor.pcf_format import norm_mat
from src.shared.logging_config import get_logger
from src.shared.paths import export_dir
from src.shared.validators import validate_vpk_filename, vpk_file_name

if TYPE_CHECKING:
    from src.app.session import AppSession

logger = get_logger(__name__)


def _in_export(path: str) -> Path:
    """Относительный путь со страницы - внутри папки экспорта, а не от
    текущей папки процесса (её в собранном приложении никто не видит)"""
    p = Path(str(path))
    return p if p.is_absolute() else export_dir() / p


def qc_is_y_up(qc_path: str) -> bool:
    """`$upaxis Y` в QC - модель (персонаж) лежит в SMD осью Y вверх"""
    try:
        with open(qc_path, encoding='utf-8', errors='replace') as f:
            text = f.read()
    except OSError:
        return False
    return re.search(r'(?im)^\s*\$upaxis\s+"?y', text) is not None


def qc_is_player_item(qc_path: str) -> bool:
    """Косметика/реквизит игрока по `$modelname` (…/player/items/…)"""
    try:
        with open(qc_path, encoding='utf-8', errors='replace') as f:
            text = f.read()
    except OSError:
        return False
    found = re.search(r'(?im)^\s*\$modelname\s+"([^"]+)"', text)
    return bool(found and 'player/items/' in found.group(1).replace('\\', '/').lower())


def angles_y_up_to_z_up(angles) -> List[float]:
    """Углы Source (pitch, yaw, roll) после поворота Y-up -> Z-up"""
    from src.services.model_attachments import angle_matrix, concat_transforms, matrix_angles
    rot = [[1.0, 0.0, 0.0, 0.0], [0.0, 0.0, -1.0, 0.0], [0.0, 1.0, 0.0, 0.0]]
    return list(matrix_angles(concat_transforms(rot, angle_matrix(*angles))))


def obj_y_up_to_z_up(obj_text: str) -> str:
    """Поворот OBJ из Y-up в Z-up: (x, y, z) -> (x, −z, y), для вершин и нормалей"""
    out = []
    for line in obj_text.splitlines():
        parts = line.split()
        if len(parts) == 4 and parts[0] in ('v', 'vn'):
            try:
                x, y, z = (float(v) for v in parts[1:])
            except ValueError:
                out.append(line)
                continue
            out.append(f"{parts[0]} {x:.6f} {-z:.6f} {y:.6f}")
        else:
            out.append(line)
    return '\n'.join(out) + '\n'


def obj_shift(obj_text: str, delta) -> str:
    """Сдвиг вершин OBJ на −delta (нормали не трогаем)"""
    out = []
    for line in obj_text.splitlines():
        parts = line.split()
        if len(parts) == 4 and parts[0] == 'v':
            try:
                x, y, z = (float(v) for v in parts[1:])
            except ValueError:
                out.append(line)
                continue
            out.append(f"v {x - delta[0]:.6f} {y - delta[1]:.6f} {z - delta[2]:.6f}")
        else:
            out.append(line)
    return '\n'.join(out) + '\n'


#: Атрибут находки, которую не починить: материалов без текстуры хватает и у Valve
_ABOUT = {'material_missing': (None, 0, 'material')}


def _touched(entry: Optional[dict], fix: Optional[tuple]) -> bool:
    """
    Задела ли правка человека то, о чём находка

    entry - запись diff_systems по системе находки, нет её - находка общая
    (конфликт файлов) или система своя. fix - адрес атрибута находки
    (группа или None, номер модуля, имя, тип); без адреса судим по системе
    """
    if entry is None or entry['status'] == 'added':
        return True
    if entry['status'] == 'same':
        return False
    if fix is None:
        return True
    group, idx, name = fix[0], fix[1], fix[2]
    if group is None:
        return name in entry['attrs']
    mod = entry['modules'].get(group, {}).get(idx)
    return bool(mod) and (mod['status'] == 'added' or name in mod['attrs'])


def tree_nodes(tree: list) -> List[dict]:
    """Иерархия систем в вид для каталога: {key, name, kids}

    Вложенность в PCF настоящая (система тянет детей), и показывать её надо
    вложенностью же: в class_fx.pcf 104 системы, и плоским списком имён они
    читаются как свалка. Выбрать при этом можно любой узел - движок строит
    эффект от того, который назвали корнем

    Циклы обрывает system_hierarchy, поэтому обход конечен
    """
    return [{'key': name, 'name': name, 'kids': tree_nodes(kids)}
            for name, kids in tree]


class ParticlesEditor:
    """Открытый в редакторе эффект и всё, что с ним делают"""

    def __init__(self, host: "AppSession") -> None:
        self._host = host
        #: Разобранный PCF. Живёт между вызовами: правка параметров и сборка
        #: VPK работают с тем же деревом, что показано на экране
        self.pcf = None
        self._opened = ''          # откуда открыт показанный файл
        #: История правок эффекта: тот же стек снимков, что у предмета
        self.history = EditHistory(limit=self.HISTORY_LIMIT)
        #: Во время отката новые снимки не пишем - иначе он сам стал бы правкой
        self._restoring = False
        #: Номер последнего открытия файла: открытым становится он, а не тот,
        #: что разбирался дольше (см. `load_particles`)
        self._load_seq = 0
        self._load_lock = threading.Lock()
        #: Открытый эффект: после правок движку уходят его текстуры, а не
        #: все текстуры файла (у item_fx это 8,5 МБ на каждый Ctrl+Z)
        self._shown = ''
        #: Список эффектов игры слева - свой модуль, файл тут ни при чём
        self.effects = EffectCatalog(host)
        #: Крутилки простого режима поверх открытого PCF
        self.simple = SimplePanel(self)

    def load_particles(self, source: str, system: str = '',
                       installed: bool = False) -> Dict[str, Any]:
        """
        Разбирает PCF и отдаёт всё, что нужно рендереру, открытым сразу на
        системе `system` (пусто или нет такой - первый корень)

        Ответом, а не событием: страница всё равно ничего не может показать,
        пока не получит его целиком. Текстуры - только выбранного эффекта:
        у item_fx их 96, все вместе это 8,5 МБ PNG в ответе и полторы
        секунды распаковки VTF при первом открытии, а эффекту нужны две-три.
        Другие эффекты файла добирают свои (`particle_effect_materials`)

        Новый вызов обгоняет прежний ({'cancelled': True}): иначе файл,
        который разбирался дольше, становился открытым ПОСЛЕ того, что
        выбрали следом, и правки уходили не в тот файл, что на экране
        """
        paths = self._host.tf2_paths()
        if 'error' in paths:
            return paths

        from src.services import game_integrity, particle_files
        from src.services.particle_editor_service import (
            ParticleEditorService, diff_systems, system_hierarchy,
        )

        with self._load_lock:
            self._load_seq += 1
            mine = self._load_seq
        game = source.startswith('particles/')
        svc = ParticleEditorService()
        try:
            if game:
                svc.load_from_game(paths['root'], source)
                patched = game_integrity.is_patched(source)
                stock = svc.systems_json()
                if installed and patched:
                    # Править установленный мод: тот же файл, как он лежит
                    # в игре. Сток - оригинал, прочитанный выше
                    svc = ParticleEditorService()
                    with game_integrity.as_installed():
                        svc.load_from_game(paths['root'], source)
            else:
                source = particle_files.own_twin(source)
                svc.load_file(source)
                if particle_files.is_own(source):
                    # Свой файл в игру встаёт новым, а не на место
                    # игрового: потолка размера у него нет
                    svc._loaded_size = None
                    particle_files.load_textures(svc, source)
        except Exception as exc:                     # noqa: BLE001 - граница
            logger.warning(f"PCF {source} не разобран: {exc}")
            return {'error': str(exc) if game else
                    'Файл эффектов не читается: он повреждён или это не PCF'}

        systems = svc.systems_json()
        tree = tree_nodes(system_hierarchy(systems, order=svc.system_names()))
        # Ключ именно такой: этот словарь уходит в loadParticleData движка
        # как есть, а он читает rootName. Пустая сцена после загрузки
        # выглядит поломкой - что-то показываем сразу
        root = system if system in systems else (tree[0]['key'] if tree else '')
        if game:
            # Сток уже прочитан - разбирать его второй раз незачем. Системы
            # стока запоминаем: правки дальше сравниваются с ними, и у
            # установленного мода видно, чем он отличается от игры
            svc._stock_systems = stock
            diff = {name: entry['status']
                    for name, entry in diff_systems(systems, stock).items()}
        else:
            diff = None
        with self._load_lock:
            if mine != self._load_seq:
                return {'cancelled': True}
            self.pcf = svc
            self._opened = str(source)
        self._history_reset()
        self._shown = root
        return {
            'systems': systems,
            'materials': svc.materials_json(
                paths['root'], names=self._effect_materials(root, systems) if root else []),
            'tree': tree,
            # Что отличается от игры - метки в дереве. Открыли файл с диска
            # без игрового собрата - пусто
            'diff': self._particle_diff_all(systems) if diff is None else diff,
            'rootName': root,
            # Копия своего файла открыта как сам файл: сохранять на место
            'source': source,
            # Прелоадер вписал в игру свою версию: страница даёт выбрать
            'patched': game and patched,
            'installed': game and patched and installed,
        }

    def _shown_materials(self, tf2_root: str) -> Dict[str, dict]:
        """Текстуры открытого эффекта для движка после правки, эффект ещё не
        выбран - все текстуры файла. Чего не хватит другому эффекту, страница
        доберёт при его выборе (`particle_effect_materials`)"""
        names = self._effect_materials(self._shown) if self._shown else None
        return self.pcf.materials_json(tf2_root, names=names)

    def particle_effect_materials(self, system: str) -> Dict[str, Any]:
        """Текстуры эффекта для движка ({материал: info}) - добираются при
        выборе другой системы того же файла (см. `load_particles`)"""
        paths = self._host.tf2_paths()
        if self.pcf is None or 'error' in paths:
            return {'materials': {}, 'names': []}
        self._shown = system
        names = self._effect_materials(system)
        # names - что спрашивали: не найденное в игре движок запомнит как
        # «нет» и не будет спрашивать его снова на каждую правку
        return {'materials': self.pcf.materials_json(paths['root'], names=names),
                'names': names}

    def particle_params(self, system: str, lang: str = 'ru') -> List[dict]:
        """Крутилки простого режима для системы (см. particle_simple_panel)"""
        return self.simple.params(system, lang)

    def set_particle_param(self, system: str, key: str,
                           value: Any) -> Dict[str, Any]:
        """Пишет значение крутилки и отдаёт обновлённые системы"""
        return self.simple.set(system, key, value)

    def quick_particle_edit(self, system: str, kind: str, up: bool) -> Dict[str, Any]:
        """Быстрая правка всего эффекта: масштаб, плотность, темп"""
        return self.simple.quick(system, kind, up)

    def particle_system(self, system: str, lang: str = 'ru') -> Dict[str, Any]:
        """
        Полное содержимое системы для экспертного режима

        Всё, что есть в PCF: атрибуты самой системы и каждый модуль каждой
        группы со своими атрибутами. Правила показа те же, что в дереве
        приложения: служебные ключи (functionName, name, id) скрыты - они
        адресуют модуль, а не настраивают его, пустые forces/constraints не
        показываются, остальные группы видны всегда
        """
        from src.data import particle_docs
        from src.services.particle_editor_service import MODULE_GROUPS

        sys_json = self._one_system(system) if self.pcf else None
        if sys_json is None:
            return {}

        def attrs_of(attrs: dict) -> List[dict]:
            out = []
            for name in sorted(attrs):
                if name in ('functionname', 'name', 'id'):
                    continue
                tv = attrs[name]
                out.append({
                    'name': name, 't': tv['t'], 'v': tv['v'],
                    'help': particle_docs.attr_help(name, lang) or '',
                    # Атрибуты с фиксированным набором значений редактор
                    # показывает списком, а не голым числом
                    'enum': {str(k): particle_docs.enum_label(name, k, lang)
                             for k in (particle_docs.enum_values(name) or {})}
                            or None,
                })
            return out

        groups: List[dict] = [{
            'group': None,
            'modules': [{'index': 0, 'title': system, 'help': '',
                         'attrs': attrs_of(sys_json.get('attrs') or {})}],
        }]
        for group in MODULE_GROUPS:
            mods = sys_json.get(group) or []
            if not mods and group in ('forces', 'constraints'):
                continue
            groups.append({'group': group, 'modules': [
                {'index': i, 'title': m['functionName'],
                 'help': particle_docs.module_help(group, m['functionName'],
                                                   lang) or '',
                 'attrs': attrs_of(m.get('attrs') or {})}
                for i, m in enumerate(mods)
            ]})

        # Дети - тоже часть системы, и в дереве приложения у них своя ветка:
        # оттуда их цепляют и отцепляют. Параметров у ссылки нет, только имя
        groups.append({'group': 'children', 'modules': [
            {'index': i, 'title': c.get('childName', ''), 'help': '', 'attrs': []}
            for i, c in enumerate(sys_json.get('children') or [])
        ]})
        return {'name': system, 'groups': groups,
                'diff': self.particle_diff(system)}

    # Структура эффекта
    #
    # Всё, что меняет состав систем и модулей. Каждая операция отдаёт свежие
    # системы И дерево: добавленный модуль виден в свойствах, а созданная или
    # переименованная система - ещё и в каталоге слева

    def _particles_state(self, commit: bool = True, **extra: Any) -> Dict[str, Any]:
        """Свежий снимок для страницы после правки структуры"""
        from src.services.particle_editor_service import system_hierarchy

        if commit:
            self._history_commit()
        systems = self.pcf.systems_json()
        out: Dict[str, Any] = {
            'systems': systems,
            'tree': tree_nodes(system_hierarchy(
                systems, order=self.pcf.system_names())),
            'diff': self._particle_diff_all(systems),
        }
        out.update(extra)
        return out

    def _stock_systems(self) -> Optional[Dict[str, dict]]:
        """systems_json игровой версии файла. None - сравнивать не с чем"""
        # Уже разобран - игровой PCF второй раз не читаем
        cached = getattr(self.pcf, '_stock_systems', None)
        if cached is not None:
            return cached
        paths = self._host.tf2_paths()
        if 'error' in paths or not hasattr(self.pcf, 'stock'):
            return None
        stock = self.pcf.stock(paths['root'])
        if stock is None:
            return None
        cached = getattr(self.pcf, '_stock_systems', None)
        if cached is None:
            cached = self.pcf._stock_systems = stock.systems_json()
        return cached

    def _one_system(self, system: str) -> Optional[dict]:
        """Одна система в формате systems_json, без сборки всего файла"""
        if hasattr(self.pcf, 'system_json'):
            return self.pcf.system_json(system)
        return self.pcf.systems_json().get(system)

    def _particle_diff_all(self, systems: Dict[str, dict]) -> Dict[str, str]:
        """{система: added|changed|same} против игры. Пусто - стока нет

        Ответ запоминается вместе со снимком истории, к которому он относится:
        правка одной системы (simple_diff) пересчитывает только её
        """
        from src.services.particle_editor_service import diff_systems

        stock = self._stock_systems()
        out = ({} if stock is None else
               {name: entry['status'] for name, entry in diff_systems(systems, stock).items()})
        self._statuses = (self._history_now(), out)
        return out

    def _history_now(self):
        """Снимок истории, к которому относится состояние документа. None -
        истории нет, и запоминать что-то по ней нельзя"""
        if self.history.pos < 0:
            return None
        return self.history.at(self.history.pos)

    def simple_diff(self, touched: List[str]) -> Dict[str, str]:
        """Статусы «изменено» после правки систем `touched` (шаг истории уже
        записан). Пересчитываются только они: остальные с прошлого раза не
        менялись, если прошлый раз был ровно на предыдущем шаге истории.
        Иначе - полный пересчёт
        """
        from src.services.particle_editor_service import diff_systems

        known = getattr(self, '_statuses', None)
        now = self._history_now()
        # Правка ничего не поменяла - история не выросла, статусы те же
        if known is not None and now is not None and known[0] is now:
            return known[1]
        prev = self.history.at(self.history.pos - 1) if now is not None else None
        if known is None or now is None or known[0] is not prev or known[0] is None:
            return self._particle_diff_all(self.pcf.systems_json())
        stock = self._stock_systems()
        out = dict(known[1])
        if stock is not None:
            for name in touched:
                cur = self._one_system(name)
                if cur is None:
                    out.pop(name, None)
                    continue
                out[name] = diff_systems({name: cur}, stock)[name]['status']
        self._statuses = (now, out)
        return out

    def edit_reply(self, system: str, touched: List[str],
                   commit: bool = True) -> Dict[str, Any]:
        """Ответ точечной правки атрибутов: шаг истории, изменённые системы
        (`changed` - только они, страница вливает их в свои), статусы
        «изменено» и подробности выбранной системы для экспертного дерева

        Весь файл в JSON на каждое отпускание ползунка - это 2,3 МБ и 60 мс
        на `item_fx`, а превью к тому моменту уже показывает новое значение
        """
        if commit:
            self._history_commit()
        changed = {}
        for name in touched:
            sys_json = self._one_system(name)
            if sys_json is not None:
                changed[name] = sys_json
        return {'changed': changed,
                'diff': self.simple_diff(touched),
                'system_diff': self.particle_diff(system)}

    def particle_diff(self, system: str) -> Dict[str, Any]:
        """Чем система отличается от игры: атрибуты, модули, дочерние

        Пустой ответ (без `status`) - сравнивать не с чем: файл не из игры
        и одноимённого в ней нет. Сравнивается одна система, а не весь файл
        """
        from src.services.particle_editor_service import diff_systems

        stock = self._stock_systems()
        cur = self._one_system(system) if self.pcf is not None else None
        if stock is None or cur is None:
            return {}
        return diff_systems({system: cur}, stock).get(system) or {}

    def revert_particle_system(self, system: str) -> Dict[str, Any]:
        """Система как в игре - атрибуты, модули, дочерние"""
        if (err := self._need_pcf()):
            return err
        paths = self._host.tf2_paths()
        if not self.pcf.revert_system(paths.get('root', ''), system):
            return {'error': 'В игре такой системы нет - возвращать не к чему'}
        return self._particles_state(selected=system)

    def revert_particle_attr(self, system: str, group: Optional[str],
                             index: int, attr: str) -> Dict[str, Any]:
        """Один параметр как в игре (в игре его нет - убираем)"""
        if (err := self._need_pcf()):
            return err
        paths = self._host.tf2_paths()
        if not self.pcf.revert_attr(paths.get('root', ''), system,
                                          group, int(index), attr):
            return {'error': f'не удалось вернуть {attr}'}
        return self._particles_state(selected=system)

    # История правок
    #
    # Снимками, а не обратимыми командами: снимок автоматически покрывает и
    # будущие операции - забыть «откат» для новой правки невозможно

    #: Сколько шагов помним. Снимок explosion.pcf - около сотни килобайт
    HISTORY_LIMIT = 30

    def _history_reset(self) -> None:
        """Начальное состояние после загрузки PCF"""
        self.history.reset(self.pcf.snapshot() if self.pcf is not None else None)

    def _history_commit(self) -> None:
        """Фиксирует состояние ПОСЛЕ правки. Во время отката молчит"""
        if self._restoring or self.pcf is None or self.history.pos < 0:
            return
        snap = self.pcf.snapshot()
        if snap is not None:
            self.history.commit(snap)

    def particle_history(self) -> Dict[str, Any]:
        """Есть ли куда откатываться и возвращаться; `unsaved` - есть правки,
        которых нет ни в одном сохранённом файле (уход на другой их выбросит)"""
        return {**self.history.state(), 'unsaved': self.history.unsaved}

    def undo_particles(self, delta: int = -1) -> Dict[str, Any]:
        """Откат (-1) или возврат (+1) на шаг"""
        if (err := self._need_pcf()):
            return err
        pos = self.history.pos + int(delta)
        snap = self.history.at(pos)
        if snap is None:
            return {'error': 'дальше некуда'}

        self._restoring = True
        try:
            if not self.pcf.restore(snap):
                return {'error': 'не удалось восстановить состояние'}
            self.history.move_to(pos)
            out = self._particles_state()
        finally:
            self._restoring = False
        # Материалы отдаём вместе: откат мог вернуть или убрать свою текстуру
        paths = self._host.tf2_paths()
        if 'error' not in paths:
            out['materials'] = self._shown_materials(paths['root'])
        out.update(self.particle_history())
        return out

    def _need_pcf(self) -> Optional[Dict[str, Any]]:
        return None if self.pcf is not None else {'error': 'Сначала выберите эффект'}

    def particle_module_catalog(self, group: str) -> List[str]:
        """Что можно добавить в эту группу: ходовое сверху, дальше всё из игры"""
        from src.services.particle_editor_service import ParticleEditorService

        paths = self._host.tf2_paths()
        root = '' if 'error' in paths else paths['root']
        return ParticleEditorService.group_module_catalog(group, root)

    def add_particle_module(self, system: str, group: str,
                            function_name: str) -> Dict[str, Any]:
        if (err := self._need_pcf()):
            return err
        paths = self._host.tf2_paths()
        root = '' if 'error' in paths else paths['root']
        if not self.pcf.add_module(system, group, function_name, root):
            return {'error': f'не удалось добавить {function_name}'}
        return self._particles_state()

    def apply_particle_gizmo(self, system: str, edits: list, prepare: bool = False) -> Dict[str, Any]:
        """Итог перетаскивания ручек гизмо - одним шагом истории. prepare - только точка
        «начало эффекта» до первого сдвига всего эффекта: шаг запишет сам сдвиг"""
        if (err := self._need_pcf()):
            return err
        paths = self._host.tf2_paths()
        if prepare:
            res = self.pcf.ensure_effect_origin(system, paths.get('root', ''))
            return res if 'error' in res else self._particles_state(commit=False, **res)
        error = self.pcf.apply_gizmo_edits(
            system, edits or [], '' if 'error' in paths else paths['root'])
        return {'error': error} if error else self._particles_state()

    def remove_particle_module(self, system: str, group: str,
                               index: int) -> Dict[str, Any]:
        if (err := self._need_pcf()):
            return err
        if not self.pcf.remove_module(system, group, int(index)):
            return {'error': 'не удалось удалить модуль'}
        return self._particles_state()

    def particle_missing_attrs(self, system: str, group: Optional[str],
                               index: int, lang: str = 'ru') -> List[dict]:
        """
        Параметры, которых у модуля ещё нет

        Значение подставляется такое, как в эффектах игры - иначе первый же
        добавленный параметр вырубал бы эффект нулём
        """
        from src.data import particle_docs

        if self.pcf is None:
            return []
        paths = self._host.tf2_paths()
        root = '' if 'error' in paths else paths['root']
        found = self.pcf.missing_attrs(system, group, int(index), root)
        return [{'name': name, 't': tv.get('t'), 'v': tv.get('v'),
                 'help': particle_docs.attr_help(name, lang) or ''}
                for name, tv in sorted(found.items())]

    def add_particle_attr(self, system: str, group: Optional[str], index: int,
                          attr: str, attr_type: str, value: Any) -> Dict[str, Any]:
        if (err := self._need_pcf()):
            return err
        if not self.pcf.ensure_attr(system, group, int(index), attr,
                                          attr_type, value):
            return {'error': f'не удалось добавить {attr}'}
        return self._particles_state()

    def remove_particle_attr(self, system: str, group: Optional[str],
                             index: int, attr: str) -> Dict[str, Any]:
        """Удаляет параметр - значение возвращается к умолчанию движка"""
        if (err := self._need_pcf()):
            return err
        if not self.pcf.remove_attr(system, group, int(index), attr):
            return {'error': f'не удалось удалить {attr}'}
        return self._particles_state()

    # Копирование параметров

    def copy_particle_params(self, system: str, group: Optional[str] = None,
                             index: Optional[int] = None,
                             attr: Optional[str] = None) -> Dict[str, Any]:
        """
        Набор параметров для буфера обмена - формат панели приложения

        Что именно копируем, задаёт адрес:
          ничего            - вся система (при вставке спросят, заменять ли
                              её целиком);
          group             - все модули этой группы;
          group + index     - один модуль;
          + attr            - один параметр этого модуля (или самой системы,
                              если группы нет)
        """
        from src.services.particle_editor_service import MODULE_GROUPS

        if (err := self._need_pcf()):
            return err
        sys_json = self.pcf.systems_json().get(system)
        if sys_json is None:
            return {'error': f'система не найдена: {system}'}

        def clean(attrs: dict) -> dict:
            return {k: v for k, v in attrs.items()
                    if k not in ('functionname', 'name', 'id')}

        def module_at(g: str, i: int) -> Optional[dict]:
            try:
                return sys_json[g][int(i)]
            except (KeyError, IndexError, TypeError):
                return None

        payload: Dict[str, Any] = {'attrs': {}, 'modules': {}}

        # Один параметр - самый частый случай: перенести настройку, не трогая
        # остального в цели
        if attr is not None:
            if group is None:
                tv = (sys_json.get('attrs') or {}).get(attr)
                if tv is None:
                    return {'error': f'параметра нет: {attr}'}
                payload['attrs'][attr] = tv
                return {'payload': payload}
            mod = module_at(group, index or 0)
            if mod is None:
                return {'error': 'модуль не найден'}
            tv = (mod.get('attrs') or {}).get(attr)
            if tv is None:
                return {'error': f'параметра нет: {attr}'}
            payload['modules'][group] = [[mod['functionName'], {attr: tv}]]
            return {'payload': payload}

        if group is not None and index is not None:
            mod = module_at(group, index)
            if mod is None:
                return {'error': 'модуль не найден'}
            payload['modules'][group] = [
                [mod['functionName'], clean(mod.get('attrs') or {})]]
            return {'payload': payload}

        if group is not None:
            mods = sys_json.get(group) or []
            if not mods:
                return {'error': f'в группе {group} нет модулей'}
            payload['modules'][group] = [
                [m['functionName'], clean(m.get('attrs') or {})] for m in mods]
            return {'payload': payload}

        payload['full'] = True              # полный набор -> выбор при вставке
        payload['attrs'] = clean(sys_json.get('attrs') or {})
        for g in MODULE_GROUPS:
            for mod in sys_json.get(g) or []:
                payload['modules'].setdefault(g, []).append(
                    [mod['functionName'], clean(mod.get('attrs') or {})])
        return {'payload': payload}

    def paste_particle_params(self, system: str, payload: dict,
                              mode: str = 'overwrite',
                              lang: str = 'ru') -> Dict[str, Any]:
        """Вставляет скопированный набор. mode: overwrite | keep | replace"""
        if (err := self._need_pcf()):
            return err
        report: list = []
        ok = self.pcf.paste_params(system, payload or {}, mode=mode,
                                         report=report)
        reasons = [tr(lang, key, **values) for key, values in report]
        if not ok:
            return {'error': ' '.join(reasons[:3])
                             or tr(lang, 'particles_paste_nothing_applied')}
        return self._particles_state(report=reasons)

    # Системы: копии, имена, дети

    def duplicate_particle_system(self, system: str,
                                  new_name: str) -> Dict[str, Any]:
        if (err := self._need_pcf()):
            return err
        if not self.pcf.duplicate_system(system, new_name):
            return {'error': 'не удалось дублировать - возможно, имя занято'}
        return self._particles_state(selected=new_name)

    def rename_particle_system(self, system: str,
                               new_name: str) -> Dict[str, Any]:
        if (err := self._need_pcf()):
            return err
        if not self.pcf.rename_system(system, new_name):
            return {'error': 'не удалось переименовать - возможно, имя занято'}
        return self._particles_state(selected=new_name)

    def remove_particle_system(self, system: str) -> Dict[str, Any]:
        if (err := self._need_pcf()):
            return err
        if not self.pcf.remove_system(system):
            return {'error': 'не удалось удалить систему'}
        return self._particles_state()

    def particle_children(self, system: str) -> List[dict]:
        """Дочерние системы: их отцепляют по индексу"""
        if self.pcf is None:
            return []
        sys_json = self.pcf.systems_json().get(system) or {}
        return [{'index': i, 'name': c.get('childName', ''),
                 'delay': c.get('delay', 0.0)}
                for i, c in enumerate(sys_json.get('children') or [])]

    def add_particle_child(self, parent: str, child: str,
                           delay: float = 0.0) -> Dict[str, Any]:
        if (err := self._need_pcf()):
            return err
        if not self.pcf.add_child(parent, child, float(delay)):
            return {'error': 'не подцепить: система не найдена или вышел бы цикл'}
        return self._particles_state()

    def remove_particle_child(self, parent: str, index: int) -> Dict[str, Any]:
        if (err := self._need_pcf()):
            return err
        if not self.pcf.remove_child(parent, int(index)):
            return {'error': 'не удалось отцепить'}
        return self._particles_state()

    def add_particle_system(self, name: str = '') -> Dict[str, Any]:
        if (err := self._need_pcf()):
            return err
        made = self.pcf.add_system(name)
        if not made:
            return {'error': 'не удалось создать эффект - возможно, имя занято'}
        return self._particles_state(selected=made)

    def add_particle_layer(self, parent: str) -> Dict[str, Any]:
        """Готовый слой-подэффект: остаётся дать текстуру и покрутить"""
        if (err := self._need_pcf()):
            return err
        name = self.pcf.add_layer(parent)
        if not name:
            return {'error': 'не удалось добавить слой'}
        return self._particles_state(selected=name)

    def set_particle_attr(self, system: str, group: Optional[str], index: int,
                          attr: str, value: Any) -> Dict[str, Any]:
        """Правка одного атрибута из экспертного режима"""
        if (err := self._need_pcf()):
            return err
        if not self.pcf.set_attr(system, group, int(index), attr, value):
            return {'error': f'не удалось записать {attr}'}
        return self.edit_reply(system, [system])

    # Контрольные точки
    #
    # В игре положение точек задаёт код (где оружие, какого цвета килстрик),
    # в превью их выставляет человек. Само превью ими и управляет - здесь
    # только то, чего страница знать не может: какие точки эффекту нужны и
    # где на модели находятся её точки крепления

    def particle_control_points(self, system: str) -> Dict[str, Any]:
        """Номера точек, на которые ссылается эффект и его дочерние системы:
        {used, roles}. `roles` - {номер: роль} для подписи («откуда растёт»),
        только у точек, чью роль видно по модулю. `game_attach` - куда игра
        вешает точку 0 необычного (EffectCatalog.game_attach)"""
        from src.services.particle_editor.hierarchy import control_point_roles
        from src.services.particle_editor_service import (
            referenced_control_points,
        )

        if self.pcf is None:
            return {'used': [], 'roles': {}, 'game_attach': None}
        systems = self.pcf.systems_json()
        sys_json = systems.get(system)
        if sys_json is None:
            return {'used': [], 'roles': {}, 'game_attach': None}
        return {'used': referenced_control_points(sys_json, systems),
                'roles': {str(cp): role for cp, role
                          in control_point_roles(sys_json, systems).items()},
                'game_attach': self.effects.game_attach(system)}

    #: Порядок групп в списке моделей для точек: сперва то, на что вешают
    #: анюжуалы - игроки и косметика, - потом остальное
    _MODEL_GROUPS = ('player', 'hat', 'weapon', 'arms', 'other')

    def particle_models(self, lang: str = 'ru') -> List[dict]:
        """
        Модели из кэша декомпиляции - на них сажают контрольную точку

        Своей распаковки VPK здесь нет намеренно: Crowbar долгий, а модели
        попадают в кэш при обычной работе на вкладках оружия и шапок

        Запись - это модель игры, а не папка кэша: подпись из каталога (класс,
        название шапки или оружия), группа по пути модели, дубли по одному и
        тому же MDL схлопнуты
        """
        from src.services.model_attachments import list_decompiled_models_meta

        names = self._model_names(lang)
        seen: Dict[str, dict] = {}
        for m in list_decompiled_models_meta():
            # Без reference-SMD меш не собрать: в кэше лежат и папки одних
            # анимаций (__anims_*), предлагать их значит предлагать ошибку
            if not m['smd']:
                continue
            mdl = (m['mdl'] or m['label']).lower()
            group, label = self._model_group_and_name(mdl, m['label'], names, lang)
            key = mdl
            if key in seen:
                continue
            seen[key] = {'label': label, 'qc': m['qc'], 'group': group, 'mdl': mdl}
        order = {g: i for i, g in enumerate(self._MODEL_GROUPS)}
        return sorted(seen.values(),
                      key=lambda x: (order.get(x['group'], 99), x['label'].lower()))

    def _model_names(self, lang: str) -> Dict[str, str]:
        """{путь модели (нижний регистр): название из каталогов игры}"""
        from src.data.player_characters import PLAYER_CHARACTERS

        names: Dict[str, str] = {}
        for info in PLAYER_CHARACTERS.values():
            names[info['mdl_path'].lower()] = info.get(lang) or info.get('en', '')
        paths = self._host.tf2_paths()
        if 'error' not in paths:
            try:
                from src.data.hats_parser import parse_hats
                for h in parse_hats(paths['root'], lang):
                    names.setdefault(h.mdl_path.replace('\\', '/').lower(), h.name)
            except Exception as exc:                 # noqa: BLE001 - каталог не обязателен
                logger.debug(f"каталог шапок для списка моделей не прочитан: {exc}")
        try:
            from src.app.api import items
            for w in items(category='weapon', lang=lang):
                names.setdefault('c:' + str(w.get('key', '')).lower(), w.get('name', ''))
        except Exception as exc:                     # noqa: BLE001
            logger.debug(f"каталог оружия для списка моделей не прочитан: {exc}")
        return names

    @staticmethod
    def _model_group_and_name(mdl: str, label: str, names: Dict[str, str],
                              lang: str) -> Tuple[str, str]:
        """Группа и подпись модели по её пути в игре"""
        base = os.path.splitext(os.path.basename(mdl))[0]
        if mdl.startswith('models/player/') and mdl.count('/') == 2:
            return 'player', names.get(mdl, base)
        if '/items/taunts/' in mdl or base.startswith('taunt_') or '_prop' in base:
            return 'other', base            # реквизит насмешек - не косметика
        if '/items/' in mdl:
            name = names.get(mdl)
            # Стили шапки лежат отдельными моделями (`_style2`), а в каталоге
            # только первый: имя берём у него, номер стиля дописываем
            style = re.search(r'_style(\d+)$', base)
            if not name and style:
                first = re.sub(r'_style\d+', '_style1', mdl)
                name = names.get(first)
                if name:
                    name = tr(lang, 'label_style_n', name=name, n=style.group(1))
            return 'hat', name or base
        if base.endswith('_arms'):
            cls = base[2:-5] if base.startswith('c_') else base[:-5]
            who = names.get(f'models/player/{cls}.mdl', cls)
            return 'arms', tr(lang, 'label_hands_of', who=who)
        if mdl.startswith('models/weapons/') or base.startswith('c_'):
            return 'weapon', names.get('c:' + base, base)
        return 'other', base

    def particle_model_load(self, mode: str, key: str = '',
                            lang: str = 'ru') -> Dict[str, Any]:
        """
        Модель для точек по предмету каталога: класс, шапка, оружие

        Кэш декомпиляции - тот же, что у вкладок оружия и шапок
        (`ensure_decompiled`): что уже открывали, придёт сразу, остальное
        разберёт Crowbar. Это секунды-минуты, поэтому фоном: ответ - только
        «начали», сцена приезжает событием `cp_model`, ход - `progress`

        Args:
            mode: режим каталога (`scout_c_scattergun`, `scout_body`,
                  `scout_hands`, `hat`).
            key:  у шапки - путь MDL (у мультиклассовой - уже выбранного
                  класса), у остальных не нужен
        """
        from src.services import model_decompile_service
        from src.services.model_decompile_service import DecompileError

        paths = self._host.tf2_paths()
        if 'error' in paths:
            return paths
        try:
            weapon_key, candidates = self._cp_model_candidates(mode, key, paths['root'])
        except ValueError as exc:
            return {'error': str(exc)}
        if not candidates:
            return {'error': f'Для «{mode}» модель не найти'}

        seq = self._cp_model_seq = getattr(self, '_cp_model_seq', 0) + 1
        misc_vpk = paths['misc_vpk']
        # Подписи стадий - те же, что у 3D-превью: одна и та же работа
        from src.services.preview_3d_worker import Preview3DWorker
        t = Preview3DWorker._PROGRESS.get(lang, Preview3DWorker._PROGRESS['en'])

        def run() -> None:
            try:
                found = model_decompile_service.ensure_decompiled(
                    weapon_key, misc_vpk, candidates,
                    cancelled=lambda: self._cp_model_seq != seq,
                    on_progress=lambda stage: self._host._put(
                        'progress', text=t.get(stage.value, stage.value)))
            except DecompileError as exc:
                self._host._put('cp_model', error=str(exc))
                return
            if self._cp_model_seq != seq:
                return                       # выбрали другую - эта не нужна
            if found is None:
                self._host._put('cp_model', error=t['not_found'])
                return
            qc = self._qc_in(found.directory)
            if not qc:
                self._host._put('cp_model', error='QC после разбора не найден')
                return
            scene = self.particle_model_scene(qc)
            if 'error' in scene:
                self._host._put('cp_model', error=scene['error'])
                return
            self._host._put('cp_model', scene=scene, qc=qc)

        threading.Thread(target=run, daemon=True, name=f'cp-model-{seq}').start()
        return {'started': True}

    @staticmethod
    def _cp_model_candidates(mode: str, key: str, root: str):
        """(ключ кэша, пути MDL в VPK) - тем же правилом, что у 3D-превью
        (`smd_locator.mdl_candidates`), чтобы кэш был общий"""
        from src.data.item_kinds import kind_of
        from src.domain.preview.model_key import model_key_for
        from src.services.model_locator import mdl_candidates

        # У шапки модель - выбор в каталоге, у остальных её знает режим
        is_hat = kind_of(mode).is_hat
        ref = key if is_hat else model_key_for(mode)
        if not ref:
            raise ValueError('У шапки нужен путь модели' if is_hat else f'У «{mode}» нет модели')
        return ref, mdl_candidates(mode, ref, root)

    @staticmethod
    def _qc_in(directory: str) -> Optional[str]:
        """QC разобранной модели: по мете кэша, иначе единственный *.qc"""
        import glob
        import json

        meta = os.path.join(directory, '_cache_meta.json')
        try:
            with open(meta, encoding='utf-8') as f:
                name = json.load(f).get('qc_filename')
            if name and os.path.isfile(os.path.join(directory, name)):
                return os.path.join(directory, name)
        except (OSError, ValueError):
            pass
        found = sorted(glob.glob(os.path.join(directory, '*.qc')))
        return found[0] if found else None

    def particle_model_scene(self, qc: str) -> Dict[str, Any]:
        """
        Меш модели и её точки крепления для сцены превью

        Оси Source сохраняем: эффект живёт в них же, иначе точка крепления
        уехала бы относительно частиц. В игре анюжуал висит именно на
        attachment, а не в произвольной точке
        """
        import shutil
        import tempfile
        from pathlib import Path

        from src.services.model_attachments import (
            attachments_from_qc, default_part_smds, reference_smd_for_qc,
            root_bone_from_qc,
        )
        from src.services.model_materials import resolve_model_textures
        from src.services.smd_to_obj_service import SmdToObjService

        smd = reference_smd_for_qc(qc)
        if not smd:
            return {'error': 'у этой модели нет reference-SMD'}

        tmp = tempfile.mkdtemp(prefix='tf2sg_cpmodel_')
        try:
            obj_path = str(Path(tmp) / 'model.obj')
            ok, mat_names = SmdToObjService.convert(
                smd, obj_path, keep_source_axes=True,
                extra_smd_paths=default_part_smds(qc, smd))
            if not ok or not Path(obj_path).is_file():
                return {'error': 'не удалось собрать меш модели'}
            obj = Path(obj_path).read_text(encoding='utf-8')
        except Exception as exc:                     # noqa: BLE001 - граница
            logger.warning(f"меш модели для точек не построен: {exc}")
            return {'error': str(exc)}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

        paths = self._host.tf2_paths()
        textures: Dict[str, Any] = {}
        try:
            # Без текстур модель просто серая - это не повод отказывать
            textures = resolve_model_textures(
                qc, mat_names, '' if 'error' in paths else paths['root']) or {}
        except Exception as exc:                     # noqa: BLE001
            logger.debug(f"текстуры модели не найдены: {exc}")

        # unusual_* вперёд: именно на них игра вешает эффекты
        found = attachments_from_qc(qc)
        order = sorted(found, key=lambda a: (
            not a.name.lower().startswith('unusual'), a.name.lower()))
        # Персонажи собраны с `$upaxis Y`: их SMD лежит осью Y вверх, а сцена
        # частиц - Source, Z вверх. Без поворота разведчик лежал на полу и
        # свечение «на игроке» садилось на лежачего. Поворот тот же, что
        # делает studiomdl: (x, y, z) -> (x, −z, y). Точки крепления - так же.
        # Косметика собрана против того же скелета и тоже лежит Y вверх, хотя
        # `$upaxis` Crowbar ей не пишет (bip_head у harmburg - (0, 75.7, −2.9)):
        # верх шапки смотрел вбок
        y_up = qc_is_y_up(qc) or qc_is_player_item(qc)
        if y_up:
            obj = obj_y_up_to_z_up(obj)

        def point(a):
            return {'name': a.name, 'bone': a.bone,
                    'pos': ([a.pos[0], -a.pos[2], a.pos[1]] if y_up else list(a.pos)),
                    'angles': angles_y_up_to_z_up(a.angles) if y_up else list(a.angles)}

        # Корневая кость - куда игра вешает анюжуал косметики
        # (`attach_to_rootbone 1`): у шапки это bip_head на высоте головы, и
        # точка 0 в нуле сцены стояла бы у ног
        root = root_bone_from_qc(qc)
        points = [point(a) for a in order]
        root_pt = point(root) if root else None

        # Косметику ставим точкой подвеса в ноль сцены: новые шапки собраны на
        # высоте головы (bip_head на ~75), старые - вокруг нуля, и без сдвига
        # шапка висела под потолком, а камера смотрела в пустой пол. Игрока и
        # оружие не трогаем: игрок стоит на сетке, оружие и так у нуля
        if qc_is_player_item(qc):
            anchor = next((p for p in points
                           if p['name'].lower() in ('unusual', 'unusual_0')),
                          root_pt)
            if anchor:
                delta = list(anchor['pos'])
                obj = obj_shift(obj, delta)
                for p in points + ([root_pt] if root_pt else []):
                    p['pos'] = [a - b for a, b in zip(p['pos'], delta)]
        return {
            'obj': obj,
            'textures': textures,
            'attachments': points,
            'root': root_pt,
        }

    # Текстуры эффекта
    #
    # Материал в PCF - путь к VMT; картинка к нему приезжает уже развёрнутой
    # в PNG. Заменить её можно двумя способами, и разница принципиальная:
    # своя картинка добавляет в мод НОВЫЙ файл (в казуале обход sv_pure его
    # не подхватит), а перевод на существующий материал игры работает везде

    def _effect_materials(self, system: str,
                          systems: Optional[Dict[str, dict]] = None) -> List[str]:
        """
        Материалы выбранного эффекта: сам корень плюс все дочерние

        Именно эффекта, а не файла: в одном PCF десятки систем, и показывать
        карточку от чужого эффекта - предлагать заменить не ту текстуру.
        Порядок обхода сохраняем, повторы убираем. `systems` - уже собранные
        системы, если они под рукой (сборка заново - десятки миллисекунд)
        """
        systems = self.pcf.systems_json() if systems is None else systems
        out: List[str] = []
        seen: set = set()
        visited: set = set()
        pending = [system]
        while pending:
            name = pending.pop(0)
            if name in visited:
                continue
            visited.add(name)
            s = systems.get(name)
            if s is None:
                continue
            mat = (s.get('attrs') or {}).get('material', {}).get('v')
            if mat and mat not in seen:
                seen.add(mat)
                out.append(mat)
            pending.extend(ch.get('childName')
                           for ch in (s.get('children') or []))
        return out

    def particle_materials(self, system: str = '') -> List[dict]:
        """Материалы эффекта с их картинками - карточки 2D"""
        from src.services.particle_editor.materials import additive_card_url
        paths = self._host.tf2_paths()
        if self.pcf is None or 'error' in paths:
            return []
        if system:
            self._shown = system
        names = (self._effect_materials(system) if system
                 else self.pcf.material_names())
        # Распаковываем только карточки эффекта, а не все текстуры файла
        found = self.pcf.materials_json(paths['root'], names=names)
        out: List[dict] = []
        for name in names:
            info = found.get(name) or {}
            url = info.get('dataUrl') or ''
            out.append({
                'name': name,
                'dataUrl': additive_card_url(url) if url and info.get('additive') else url,
                'width': info.get('width', 0),
                'height': info.get('height', 0),
                # Покадровая анимация: своя картинка её собьёт, и об этом
                # надо предупредить до замены, а не после
                'sheet': bool(info.get('sheet')),
                'custom': self.pcf.is_custom_material(name),
            })
        return out

    def _materials_result(self) -> Dict[str, Any]:
        """Материалы и системы после правки - движку нужно и то, и другое"""
        self._history_commit()
        paths = self._host.tf2_paths()
        root = '' if 'error' in paths else paths['root']
        systems = self.pcf.systems_json()
        return {
            'systems': systems,
            'materials': self._shown_materials(root),
            'diff': self._particle_diff_all(systems),
        }

    def set_particle_texture(self, material: str, path: str,
                             max_size: int = 512, fit_gifs: bool = False) -> Dict[str, Any]:
        """Заменяет текстуру материала своей картинкой. Гифку, которую игра не
        прочитает, - после согласия (`fit_gifs`)"""
        if (err := self._need_pcf()):
            return err
        if (trouble := picture_check.trouble(path)):
            return {'error': trouble}
        from src.services.particle_editor import texture_replace
        size = None if fit_gifs else texture_replace.animation_size(path, max_size)
        if size and (long_gif := gif_question.item(path, size)):
            return {'confirm_gifs': [long_gif]}
        paths = self._host.tf2_paths()
        if 'error' in paths:
            return paths
        try:
            res = self.pcf.set_material_texture(
                material, path, paths['root'], max_size=int(max_size))
        except Exception as exc:                     # noqa: BLE001 - граница
            logger.warning(f"текстура {material}: {exc}")
            return {'error': str(exc)}
        if res is None:
            return {'error': 'не удалось применить текстуру (см. журнал)'}
        return self._materials_result()

    def reset_particle_texture(self, material: str) -> Dict[str, Any]:
        """Возвращает текстуру игры (свою перезапись убираем)"""
        if (err := self._need_pcf()):
            return err
        if self.pcf.reset_material_texture(material) is None:
            return {'error': 'у этого материала нет своей текстуры'}
        return self._materials_result()

    def game_particle_materials(self) -> List[str]:
        """Материалы всех эффектов игры - выбор вместо своей картинки"""
        from src.services.particle_editor_service import ParticleEditorService

        paths = self._host.tf2_paths()
        if 'error' in paths:
            return []
        return ParticleEditorService.game_effect_materials(paths['root'])

    def set_particle_material_to_game(self, material: str,
                                      game_material: str) -> Dict[str, Any]:
        """Переводит эффект на существующий материал игры"""
        if (err := self._need_pcf()):
            return err
        if not self.pcf.set_material_to_game(material, game_material):
            return {'error': 'не удалось заменить материал'}
        return self._materials_result()

    def rename_particle_material(self, material: str,
                                 new_material: str) -> Dict[str, Any]:
        """
        Меняет путь материала у всех систем, где он встречается

        Нужно, чтобы своя текстура не перезаписывала стоковый материал: с
        собственным путём замена перестаёт менять картинку у других эффектов
        игры
        """
        if (err := self._need_pcf()):
            return err
        new_material = (new_material or '').strip()
        # Путь станет файлом мода: `..` увёл бы его мимо папки сборки, а
        # кириллицу vpk.exe портит
        if (not re.fullmatch(r'[\w\-. \\/]+', new_material, re.ASCII)
                or '..' in new_material):
            return {'error': 'Путь материала - латиницей, цифрами, _ и /'}
        if not new_material.lower().endswith('.vmt'):
            new_material += '.vmt'
        taken = {norm_mat(m) for m in self.pcf.material_names()}
        if ((self.pcf.is_custom_material(material) and norm_mat(new_material) in taken)
                or not self.pcf.rename_material(material, new_material)):
            return {'error': 'не удалось переименовать - возможно, путь занят'}
        return self._materials_result()

    def use_particle_texture_colors(self, system: str) -> Dict[str, Any]:
        """Снимает подкраску: эффект показывает родные цвета текстур"""
        if (err := self._need_pcf()):
            return err
        removed = self.pcf.use_texture_colors(system)
        out = self._materials_result()
        out['removed'] = removed
        return out

    # Файл: проверка, сохранение, сборка

    def particle_lint(self, system: str = '', lang: str = 'ru') -> Dict[str, Any]:
        """
        Проверка перед сборкой: что в эффекте сломает его в игре

        Те же правила, что в панели приложения. Часть находок чинится
        автоматически - у них есть адрес атрибута и правильное значение
        """
        from src.data.translations import TRANSLATIONS
        from src.services import particle_lint

        if (err := self._need_pcf()):
            return err
        t = TRANSLATIONS.get(lang, TRANSLATIONS['en'])
        found = self._lint_own(system)
        paths = self._host.tf2_paths()
        if 'error' not in paths:
            found += particle_lint.check_game_conflicts(
                paths['root'], self.pcf.pcf_vpk_path())
        return {'findings': [{
            'rule': f.rule,
            'system': f.system,
            'message': t.get(f.message_key, f.message_key).format(**f.params),
            'fixable': f.fixable,
        } for f in found]}

    def _lint_own(self, system: str = '') -> list:
        """
        Находки только по тому, что человек поменял против игры

        Игровой огонь горящего игрока скрыт от его же камеры нарочно, а
        правило «эффект скрыт от камеры» звало это поломкой, и первая кнопка
        окна «Исправить и собрать» показывала бы человеку свой огонь перед
        глазами. Атрибут со значением как у Valve не проверяем, даже если в
        системе правлено другое
        """
        from src.services import particle_lint

        from src.services.particle_editor_service import diff_systems

        systems = self.pcf.systems_json()
        stock = self._stock_systems()
        diff = {} if stock is None else diff_systems(systems, stock)
        paths = self._host.tf2_paths()
        materials = None if 'error' in paths else self.pcf.materials_json(
            paths['root'], names=[
                s['attrs']['material']['v'] for name, s in systems.items()
                if 'material' in s['attrs']
                and (diff.get(name) or {}).get('status') != 'same'])
        found = particle_lint.check_systems(systems, system or '', materials)
        return [f for f in found
                if _touched(diff.get(f.system), f.fix or _ABOUT.get(f.rule))]

    def fix_particle_lint(self, system: str = '') -> Dict[str, Any]:
        """Чинит всё, что чинится автоматически, и говорит сколько"""
        from src.services import particle_lint

        if (err := self._need_pcf()):
            return err
        fixed = particle_lint.apply_fixes(self.pcf, self._lint_own(system))
        return self._particles_state(fixed=fixed)

    def save_particles(self, path: str, overwrite: bool = False) -> Dict[str, Any]:
        """Сохраняет правленый PCF отдельным файлом"""
        if (err := self._need_pcf()):
            return err
        from src.services import particle_files

        dest = _in_export(path)
        owner = f'particles:{self._opened}'
        # Свой файл правят на месте, про остальные спрашиваем, как про моды
        taken = export_names.question(str(dest.parent), dest.name, owner,
                                      overwrite or particle_files.is_own(str(dest)))
        if taken:
            return taken
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            self.pcf.save(str(dest))
            if particle_files.is_own(str(dest)):
                particle_files.save_textures(self.pcf, str(dest))
        except Exception as exc:                     # noqa: BLE001 - граница
            return {'error': str(exc)}
        export_names.remember(str(dest.parent), dest.name, owner)
        self.history.mark_saved()
        return {'path': str(dest), 'size': self.pcf.serialized_size()}

    def export_particles_vpk(self, name: str = 'particles_mod.vpk', lang: str = 'ru',
                             overwrite: bool = False) -> Dict[str, Any]:
        """
        Собирает VPK-мод: правленый PCF и заменённые текстуры

        Предупреждение о переполнении отдаём отдельным полем: в казуале
        обход sv_pure не грузит PCF больше оригинального, и файл, выросший
        на пару килобайт, просто не заработает - молчать об этом нельзя
        """
        if (err := self._need_pcf()):
            return err
        safe = vpk_file_name(name, 'particles_mod.vpk')
        valid, trouble = validate_vpk_filename(safe)
        if not valid:
            return {'error': trouble}
        dest = export_dir() / safe
        owner = f'particles:{self._opened}'
        taken = export_names.question(str(dest.parent), safe, owner, overwrite)
        if taken:
            return taken
        dest.parent.mkdir(parents=True, exist_ok=True)
        from src.services.particle_editor.export import manifest_files

        try:
            paths = self._host.tf2_paths()
            extra = manifest_files(self.pcf, paths.get('root', ''))
            out = self.pcf.export_vpk(str(dest), language=lang, extra_files=extra)
        except Exception as exc:                     # noqa: BLE001 - граница
            logger.warning(f"сборка VPK частиц не удалась: {exc}")
            return {'error': str(exc)}
        export_names.remember(str(dest.parent), safe, owner)
        self.history.mark_saved()
        return {
            'manifest': bool(extra),
            'path': str(out),
            'textures_vpk': getattr(self.pcf, 'last_textures_vpk', None),
            'overflow': self.pcf.casual_size_overflow(),
        }

    def particle_param_reference(self, for_ai: bool = False, lang: str = 'en',
                                 supported: Optional[dict] = None) -> Dict[str, Any]:
        """
        Справочник параметров модулей в JSON

        Нужен, чтобы собрать набор параметров снаружи (в том числе языковой
        моделью) и вставить его сюда через буфер обмена. Вариант «для ИИ»
        кладёт внутрь и само задание
        """
        import json

        from src.services.particle_editor_service import ParticleEditorService

        paths = self._host.tf2_paths()
        root = '' if 'error' in paths else paths['root']
        try:
            # Материалы всех эффектов игры, а не одного открытого файла:
            # задание велит ИИ брать текстуру только из этого списка
            materials = (ParticleEditorService.game_effect_materials(root)
                         if root else None) or (
                self.pcf.material_names() if self.pcf is not None else None)
            data = ParticleEditorService.param_reference(
                root, supported=supported, with_prompt=bool(for_ai),
                materials=materials, lang=lang)
            dest = export_dir() / 'particle_params.json'
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                            encoding='utf-8')
        except Exception as exc:                     # noqa: BLE001 - граница
            return {'error': str(exc)}
        return {'path': str(dest)}
