#!/usr/bin/env python3
"""💊 내 약·영양제 병용금기 체크기 — og-image.png (1200×630) 생성."""
from __future__ import annotations

import pathlib
from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "public" / "og-image.png"
FONT = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf"


def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT, size)


def main() -> None:
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), "#0f766e")
    d = ImageDraw.Draw(img)
    # 대각선 그라데이션 (딥 틸 → 틸 → 민트)
    c0, c1, c2 = (0x0F, 0x76, 0x6E), (0x0D, 0x94, 0x88), (0x2D, 0xD4, 0xBF)
    for y in range(H):
        ty = y / H
        for x in range(0, W, 8):
            tx = (x / W) * 0.55 + ty * 0.45
            if tx < 0.5:
                k = tx / 0.5
                r = int(c0[0] + (c1[0] - c0[0]) * k)
                g = int(c0[1] + (c1[1] - c0[1]) * k)
                b = int(c0[2] + (c1[2] - c0[2]) * k)
            else:
                k = (tx - 0.5) / 0.5
                r = int(c1[0] + (c2[0] - c1[0]) * k)
                g = int(c1[1] + (c2[1] - c1[1]) * k)
                b = int(c1[2] + (c2[2] - c1[2]) * k)
            d.rectangle([x, y, x + 8, y], fill=(r, g, b))

    # 반투명 카드
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    do = ImageDraw.Draw(ov)
    do.rounded_rectangle([70, 64, 1130, 566], radius=36, fill=(255, 255, 255, 235))
    # 신호등
    do.rounded_rectangle([120, 130, 320, 470], radius=44, fill=(31, 41, 55, 255))
    do.ellipse([170, 158, 270, 258], fill=(239, 68, 68, 255))
    do.ellipse([170, 275, 270, 375], fill=(245, 158, 11, 255))
    do.ellipse([170, 392, 270, 492], fill=(34, 197, 94, 255))
    img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
    d = ImageDraw.Draw(img)

    d.text((370, 110), "💊 내 약·영양제 병용금기 체크기", font=font(38), fill=(15, 118, 110))
    d.text((370, 172), "같이 먹어도 될까?", font=font(74), fill=(16, 42, 42))
    d.text((370, 268), "병용금기 · 중복 성분 · 복용 간격을", font=font(34), fill=(82, 105, 106))
    d.text((370, 314), "3초 만에 신호등으로 판정", font=font(34), fill=(82, 105, 106))

    chips = [("금기", (220, 38, 38)), ("주의", (217, 119, 6)), ("안전", (5, 150, 105))]
    cx = 370
    for label, color in chips:
        d.rounded_rectangle([cx, 386, cx + 150, 446], radius=30, fill=color)
        f = font(30)
        tw = d.textlength(label, font=f)
        d.text((cx + 75 - tw / 2, 396), label, font=f, fill=(255, 255, 255))
        cx += 168

    d.text((370, 482), "식약처 DUR·e약은요 기준 · 무료", font=font(26), fill=(82, 105, 106))
    d.rounded_rectangle([860, 470, 1090, 526], radius=28, fill=(13, 148, 136))
    f = font(28)
    tw = d.textlength("pill.1yeol.com", font=f)
    d.text((860 + 115 - tw / 2, 482), "pill.1yeol.com", font=f, fill=(255, 255, 255))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT, "PNG")
    print("wrote", OUT, img.size)


if __name__ == "__main__":
    main()
