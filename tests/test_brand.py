from pathlib import Path

from PIL import Image

from reviews_phim.stages.s4b_brand import (
    BrandConfig,
    build_brand_filter_complex,
    create_branded_overlay,
)


def test_create_branded_overlay_dimensions_and_transparency(tmp_path: Path) -> None:
    out = tmp_path / "overlay.png"
    cfg = BrandConfig(
        top_title="Cô Gái Mất 3 Ngón Tay Khuấy Đảo Ngành Giải Trí Seoul",
        bottom_title="Review Phim: Chậm Mà Mãnh Liệt - Tantara (Tập 1 - 8)",
        bar_height=72,
        side_width=14,
    )
    created = create_branded_overlay(out, cfg)
    assert created.exists()
    img = Image.open(created)
    assert img.size == (1920, 1080)
    assert img.mode == "RGBA"
    # Top bar pixel must be opaque gold; center video window pixel must be transparent
    assert img.getpixel((960, 10))[3] == 255
    assert img.getpixel((960, 1070))[3] == 255
    assert img.getpixel((960, 540))[3] == 0


def test_build_brand_filter_complex_presets() -> None:
    fc_warm = build_brand_filter_complex(BrandConfig(color_tint="warm", hflip=True, noise_strength=6))
    assert "hflip" in fc_warm
    assert "eq=contrast=" in fc_warm
    assert "noise=alls=6:allf=t+u" in fc_warm
    assert "pad=1920:1080:14:72:color=black" in fc_warm
    assert "[vid][1:v]overlay=0:0,format=yuv420p[vout]" in fc_warm

    fc_teal = build_brand_filter_complex(
        BrandConfig(color_tint="teal-amber", bar_height=150, side_width=24, hflip=False)
    )
    assert "hflip" not in fc_teal
    assert "colorbalance=" in fc_teal
    assert "vignette=" in fc_teal
    assert "pad=1920:1080:24:150:color=black" in fc_teal

