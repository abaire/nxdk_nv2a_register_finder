from __future__ import annotations

import os

from nv2a_remote import registers


def _write_headers(tmp_path, monkeypatch):
    nv_regs = tmp_path / "nv_regs.h"
    nv_regs.write_text(
        "#   define NV097_SET_COLOR_MATERIAL                           0x00000298\n"
        "#       define NV097_SET_COLOR_MATERIAL_BACK_EMISSIVE_FROM_VERTEX_DIFFUSE  (1 << 8)\n"
        "#       define NV097_SET_COLOR_MATERIAL_ALL_FROM_MATERIAL                  0\n"
        "#   define NV097_SET_LIGHT_TWO_SIDE_ENABLE                    0x000017C4\n"
    )
    ext = tmp_path / "nxdk_ext.h"
    ext.write_text(
        "#define NV097_SET_MATERIAL_ALPHA_BACK 0x17AC\n"
        "#define NV097_SET_SMOOTHING_CONTROL 0x00001D7C\n"
        "#define NV097_SET_SMOOTHING_CONTROL_ALPHA_OPAQUE_ENABLE 0x00000F00\n"
        "#define NV097_SET_ZMIN_MAX_CONTROL_CULL_NEAR_FAR_EN_FALSE 0\n"
    )
    monkeypatch.setenv("NV2A_METHOD_HEADERS", os.pathsep.join((str(nv_regs), str(ext))))
    registers._load_methods.cache_clear()


def test_method_lookup_uses_headers(tmp_path, monkeypatch):
    _write_headers(tmp_path, monkeypatch)
    try:
        assert registers.resolve_method("NV097_SET_LIGHT_TWO_SIDE_ENABLE") == 0x17C4
        assert registers.resolve_method("NV097_SET_MATERIAL_ALPHA_BACK") == 0x17AC
        assert registers.resolve_method("NV097_SET_SMOOTHING_CONTROL") == 0x1D7C
        assert registers.resolve_method("0x298") == 0x298
        assert registers.method_name(0x298) == "NV097_SET_COLOR_MATERIAL"
        # Field values must not shadow method names in reverse lookups or appear in find_methods.
        assert registers.method_name(0) is None
        assert registers.method_name(0x0F00) is None
        assert registers.find_methods("color_material") == {"NV097_SET_COLOR_MATERIAL": 0x298}
    finally:
        registers._load_methods.cache_clear()


def test_default_headers_do_not_expose_field_constants():
    registers._load_methods.cache_clear()
    assert registers.method_name(0x0000) is None
    assert registers.method_name(0x0004) is None
    assert registers.method_name(0x00F0) is None
    assert registers.method_name(0x0F00) is None
    assert registers.method_name(0x1D7C) == "NV097_SET_SMOOTHING_CONTROL"
    assert registers.method_name(0x17AC) in {"NV097_SET_BACK_MATERIAL_ALPHA", "NV097_SET_MATERIAL_ALPHA_BACK"}
