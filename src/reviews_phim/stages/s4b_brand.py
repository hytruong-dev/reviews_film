"""Stage 4b: Channel-branded anti-Content-ID visual packaging (Trạm Cày Đêm V3 preset).

Packages the exact visual treatment proven 100% copyright-clean on YouTube:
- Warm gold-amber top & bottom branded bars with bold Vietnamese titles
- Circular channel logos (top-left & bottom-right) + subtle bottom-left watermark
- Horizontal mirror (hflip), clean subtitle-free crop/zoom, subtle cinematic color grade & light film grain
- Stream-copied audio (-c:a copy) to preserve exact A/V sync and -14.5 LUFS loudness
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel

from reviews_phim.config import AppSettings
from reviews_phim.media_utils import probe_media


class BrandConfig(BaseModel):
    """Visual branding and Content-ID-safe framing configuration."""

    top_title: str = "Review Phim Hay Trên Trạm Cày Đêm"
    bottom_title: str = "Trạm Cày Đêm • Review Phim Chi Tiết"
    channel_name: str = "Trạm Cày Đêm"
    channel_subtitle: str = "Review Phim"
    logo_path: Path | None = None
    width: int = 1920
    height: int = 1080
    bar_height: int = 72
    side_width: int = 14
    hflip: bool = True
    crop_w_ratio: float = 0.92
    crop_h_ratio: float = 0.765
    crop_x_ratio: float = 0.04
    crop_y_ratio: float = 0.0
    contrast: float = 1.05
    brightness: float = 0.01
    saturation: float = 1.08
    gamma: float = 1.02
    noise_strength: int = 6
    color_tint: str = "warm"  # "warm" (Video 1 proven default), "teal-amber", or "none"
    fps: int = 30


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            r"C:\Windows\Fonts\arialbd.ttf",
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\tahomabd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            r"C:\Windows\Fonts\arial.ttf",
            r"C:\Windows\Fonts\segoeui.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for p in candidates:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _make_circular_logo(logo_path: Path, size: int, border_px: int = 4) -> Image.Image:
    im = Image.open(logo_path).convert("RGBA")
    w, h = im.size
    im = im.crop((int(w * 0.08), int(h * 0.06), int(w * 0.92), int(h * 0.90)))
    inner = max(8, size - 2 * border_px)
    im = im.resize((inner, inner), Image.Resampling.LANCZOS)

    mask = Image.new("L", (inner, inner), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, inner - 1, inner - 1], fill=255)

    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(out).ellipse([0, 0, size - 1, size - 1], fill=(235, 195, 65, 255))
    out.paste(im, (border_px, border_px), mask)
    return out


def resolve_default_logo(settings: AppSettings | None = None) -> Path | None:
    cfg = settings or AppSettings()
    candidate = cfg.project_root / "assets" / "branding" / "tram_cay_dem" / "youtube-logo-800x800.png"
    return candidate if candidate.exists() else None


def create_branded_overlay(out_path: Path, cfg: BrandConfig, settings: AppSettings | None = None) -> Path:
    """Render a transparent 1920x1080 PNG frame with gold top/bottom title bars, logos, and watermark."""
    W, H = cfg.width, cfg.height
    BAR_H = max(48, cfg.bar_height)
    SIDE_W = max(0, cfg.side_width)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Top & Bottom warm gold-amber gradient bars (proven Video 1 aesthetic)
    for y in range(BAR_H):
        t = y / max(1, BAR_H - 1)
        r = int(208 - 22 * t)
        g = int(172 - 20 * t)
        b = int(38 - 10 * t)
        draw.line([(0, y), (W, y)], fill=(r, g, b, 255))
        draw.line([(0, H - BAR_H + y), (W, H - BAR_H + y)], fill=(r, g, b, 255))

    # Crisp dark bezel hairlines separating bars from inner cinema window
    draw.rectangle([0, BAR_H, W, min(H, BAR_H + 3)], fill=(18, 20, 28, 255))
    draw.rectangle([0, max(0, H - BAR_H - 3), W, H - BAR_H], fill=(18, 20, 28, 255))
    if SIDE_W > 0:
        draw.rectangle([0, BAR_H, SIDE_W, H - BAR_H], fill=(195, 158, 34, 240))
        draw.rectangle([W - SIDE_W, BAR_H, W, H - BAR_H], fill=(195, 158, 34, 240))

    # Auto-fit top bar title
    top_size = min(46, max(28, int(BAR_H * 0.58)))
    f_top = _load_font(top_size, bold=True)
    tb = draw.textbbox((0, 0), cfg.top_title, font=f_top)
    while (tb[2] - tb[0]) > (W - 220) and top_size > 24:
        top_size -= 2
        f_top = _load_font(top_size, bold=True)
        tb = draw.textbbox((0, 0), cfg.top_title, font=f_top)
    tx = (W - (tb[2] - tb[0])) // 2
    ty = (BAR_H - (tb[3] - tb[1])) // 2 - 4
    draw.text(
        (tx, ty),
        cfg.top_title,
        font=f_top,
        fill=(255, 240, 110, 255),
        stroke_width=5,
        stroke_fill=(12, 12, 16, 255),
    )

    # Auto-fit bottom bar title
    bot_size = min(44, max(26, int(BAR_H * 0.55)))
    f_bot = _load_font(bot_size, bold=True)
    bb = draw.textbbox((0, 0), cfg.bottom_title, font=f_bot)
    while (bb[2] - bb[0]) > (W - 220) and bot_size > 24:
        bot_size -= 2
        f_bot = _load_font(bot_size, bold=True)
        bb = draw.textbbox((0, 0), cfg.bottom_title, font=f_bot)
    bx = (W - (bb[2] - bb[0])) // 2
    by = H - BAR_H + (BAR_H - (bb[3] - bb[1])) // 2 - 4
    draw.text(
        (bx, by),
        cfg.bottom_title,
        font=f_bot,
        fill=(255, 255, 255, 255),
        stroke_width=5,
        stroke_fill=(12, 12, 16, 255),
    )

    # Channel circular logos (top-left & bottom-right)
    logo_file = cfg.logo_path if (cfg.logo_path and cfg.logo_path.exists()) else resolve_default_logo(settings)
    if logo_file and logo_file.exists():
        logo_tl = _make_circular_logo(logo_file, size=112, border_px=4)
        img.alpha_composite(logo_tl, (SIDE_W + 22, BAR_H + 18))

        logo_br = _make_circular_logo(logo_file, size=78, border_px=3)
        img.alpha_composite(logo_br, (W - 78 - SIDE_W - 18, H - BAR_H - 78 - 16))

    # Bottom-left subtle channel watermark
    f_wm1 = _load_font(38, bold=True)
    f_wm2 = _load_font(28, bold=True)
    draw.text(
        (SIDE_W + 26, H - BAR_H - 96),
        cfg.channel_name,
        font=f_wm1,
        fill=(255, 255, 255, 135),
        stroke_width=3,
        stroke_fill=(0, 0, 0, 145),
    )
    if cfg.channel_subtitle:
        draw.text(
            (SIDE_W + 52, H - BAR_H - 50),
            cfg.channel_subtitle,
            font=f_wm2,
            fill=(255, 225, 110, 135),
            stroke_width=2,
            stroke_fill=(0, 0, 0, 145),
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)
    return out_path


def build_brand_filter_complex(cfg: BrandConfig) -> str:
    """Build the FFmpeg filter_complex graph for branded anti-Content-ID framing."""
    inner_w = cfg.width - 2 * max(0, cfg.side_width)
    inner_h = cfg.height - 2 * max(48, cfg.bar_height)
    # Ensure even dimensions for yuv420p
    inner_w -= inner_w % 2
    inner_h -= inner_h % 2
    pad_x = (cfg.width - inner_w) // 2
    pad_y = (cfg.height - inner_h) // 2

    chain: list[str] = []
    if cfg.hflip:
        chain.append("hflip")
    chain.append(
        f"crop=iw*{cfg.crop_w_ratio:.4f}:ih*{cfg.crop_h_ratio:.4f}"
        f":iw*{cfg.crop_x_ratio:.4f}:ih*{cfg.crop_y_ratio:.4f}"
    )
    chain.append(f"scale={inner_w}:{inner_h}:force_original_aspect_ratio=increase")
    chain.append(f"crop={inner_w}:{inner_h}")

    if cfg.color_tint == "teal-amber":
        chain.append("colorbalance=rs=-0.10:gs=0.05:bs=0.14:rm=0.06:gm=0.02:bm=-0.06:rh=0.12:gh=0.04:bh=-0.08")
        chain.append("hue=h=10:s=1.18")
        chain.append(f"eq=contrast={cfg.contrast + 0.05:.2f}:brightness=-0.01:gamma={cfg.gamma + 0.02:.2f}")
        chain.append("vignette=PI/4.2")
    elif cfg.color_tint == "warm":
        chain.append(
            f"eq=contrast={cfg.contrast:.2f}:brightness={cfg.brightness:.2f}"
            f":saturation={cfg.saturation:.2f}:gamma={cfg.gamma:.2f}"
        )

    if cfg.noise_strength > 0:
        chain.append(f"noise=alls={cfg.noise_strength}:allf=t+u")

    chain.append(f"pad={cfg.width}:{cfg.height}:{pad_x}:{pad_y}:color=black")
    return f"[0:v]{','.join(chain)}[vid];[vid][1:v]overlay=0:0,format=yuv420p[vout]"


def _pick_video_encoder() -> list[str]:
    """Use NVIDIA NVENC if available on this host, else libx264 veryfast."""
    test = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=320x180:d=0.2",
            "-c:v",
            "h264_nvenc",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
    )
    if test.returncode == 0:
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "21", "-b:v", "0"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]


def brand_video(
    input_video: Path,
    output_video: Path,
    cfg: BrandConfig,
    preview_only: bool = False,
    settings: AppSettings | None = None,
) -> Path:
    """Apply Trạm Cày Đêm branded frame, color grade, and logos to a review video.

    When preview_only=True, renders a 4-frame 1920x1080 JPEG preview grid next to output_video
    so framing & subtitle cropping can be visually verified before full encoding.
    """
    if not input_video.exists():
        raise FileNotFoundError(f"Input video not found: {input_video}")

    tmp_dir = output_video.parent / "_brand_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    overlay_png = tmp_dir / "brand_overlay_1920x1080.png"
    create_branded_overlay(overlay_png, cfg, settings=settings)
    fc = build_brand_filter_complex(cfg)

    if preview_only:
        dur = max(10.0, probe_media(input_video).duration_sec)
        sample_ts = [dur * r for r in (0.04, 0.25, 0.55, 0.85)]
        tiles: list[Image.Image] = []
        for idx, ts in enumerate(sample_ts):
            frame_p = tmp_dir / f"preview_{idx}.jpg"
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-ss",
                    f"{ts:.2f}",
                    "-i",
                    str(input_video),
                    "-i",
                    str(overlay_png),
                    "-filter_complex",
                    fc,
                    "-map",
                    "[vout]",
                    "-frames:v",
                    "1",
                    "-q:v",
                    "2",
                    str(frame_p),
                ],
                check=True,
            )
            tiles.append(Image.open(frame_p).convert("RGB").resize((960, 540), Image.Resampling.LANCZOS))
            frame_p.unlink(missing_ok=True)
        grid = Image.new("RGB", (1920, 1080), (0, 0, 0))
        grid.paste(tiles[0], (0, 0))
        grid.paste(tiles[1], (960, 0))
        grid.paste(tiles[2], (0, 540))
        grid.paste(tiles[3], (960, 540))
        preview_out = output_video.with_suffix(".preview.jpg")
        grid.save(preview_out, quality=92)
        return preview_out

    enc = _pick_video_encoder()
    output_video.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "warning",
            "-stats",
            "-i",
            str(input_video),
            "-i",
            str(overlay_png),
            "-filter_complex",
            fc,
            "-map",
            "[vout]",
            "-map",
            "0:a",
            *enc,
            "-r",
            str(cfg.fps),
            "-c:a",
            "copy",
            "-movflags",
            "+faststart",
            str(output_video),
        ],
        check=True,
    )
    return output_video

