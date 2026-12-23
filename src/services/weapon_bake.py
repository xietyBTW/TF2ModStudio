"""Что вшивается в меш до компиляции: гирлянда, брелки, косметика на руках"""

from __future__ import annotations

from typing import Callable, Mapping, Optional

from src.shared.logging_config import get_logger

logger = get_logger(__name__)


def bake_into_weapon(ctx, r, qc_path: str, weapon_key: str, tools, textures_vpk: str,
                     bypass_prefix: str, part_variants: Optional[Mapping[str, str]] = None) -> Optional[Callable[[], None]]:
    """Вернёт работу, которой нужны уже готовые текстуры мода. `part_variants` -
    {материал части: исходный}"""
    from src.services import decor_bake
    from src.services.charms import build as charms_build

    garland = decor_bake.bake_entry(r.decor_builds)
    if not (garland or r.charms or r.arm_wear):
        return None
    if r.model_ready_path:
        # Готовую модель не перекомпилировать - вшить некуда
        if hasattr(ctx, 'warn'):
            ctx.warn('Гирлянда не вшита: модель оружия готовая (MDL)' if garland
                     else 'Брелки не вшиты: модель оружия готовая (MDL)' if r.charms
                     else 'Косметика не вшита: модель рук готовая (MDL)')
        return None
    if garland:
        decor_bake.bake(
            ctx, garland, qc_path, weapon_key, misc_vpk=tools.tf2_misc_vpk,
            textures_vpk=textures_vpk, studiomdl_exe=tools.studiomdl_exe,
            tf_dir=tools.tf_dir, size=r.size, format_type=r.format_type,
            flags=r.flags or [], vtf_options=r.vtf_options or {},
            bypass_prefix=bypass_prefix)
    if r.charms:
        charms_build.bake(ctx, r.charms, qc_path, weapon_key, tf2_root=r.tf2_root_dir,
                          misc_vpk=tools.tf2_misc_vpk, textures_vpk=textures_vpk,
                          bypass_prefix=bypass_prefix)
    if r.arm_wear:
        from src.data.viewmodel_anims import class_from_mode
        from src.services.arm_wear import build as arm_build

        return arm_build.bake(ctx, r, qc_path, weapon_key, class_from_mode(r.mode),
                              misc_vpk=tools.tf2_misc_vpk, textures_vpk=textures_vpk,
                              bypass_prefix=bypass_prefix, part_bases=part_variants or {})
    return None
