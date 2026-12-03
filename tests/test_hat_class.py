"""Чья модель мультиклассовой шапки в кадре"""

import contextlib
from types import SimpleNamespace

from src.app import hat_class


def _host(**edits):
    p = SimpleNamespace(weapon_key='scout.mdl', custom_smd_path=None, part_colors={},
                        part_textures={}, part_materials={}, forget_parts_layout=lambda: None)
    for name, value in edits.items():
        setattr(p, name, value)
    return SimpleNamespace(
        preview=p, _hat_models={'scout': 'scout.mdl', 'heavy': 'heavy.mdl'},
        _lock=contextlib.nullcontext(), _obj_path='x', _bodygroups={'a': 1},
        view_state=lambda: {'shown': p.weapon_key},
        _reload_item=lambda lang: {'reloaded': p.weapon_key})


def test_other_class_reloads_its_model():
    host = _host()
    assert hat_class.show(host, 'Heavy') == {'reloaded': 'heavy.mdl'}
    assert (host._obj_path, host._bodygroups) == ('', {})
    assert hat_class.show(host, 'heavy') == {'shown': 'heavy.mdl'}


def test_what_cannot_be_shown_stays():
    for host, cls in ((_host(), 'spy'), (_host(custom_smd_path='my.smd'), 'heavy'),
                      (_host(part_colors={'m': {}}), 'heavy')):
        assert 'error' in hat_class.show(host, cls)
        assert host.preview.weapon_key == 'scout.mdl'
