#!/usr/bin/env python3
"""Redact the D1 screenshots (rule 6: no real addresses): originals in ~/College/cc/fpss stay as
they are; the copies in team/screens/ get the campus address replaced by a <hub> label, the
console URL hidden, and long terminal shots cropped to the part that matters.

    python3 evidence/role2/redact.py
Coordinates are pixels of the original images (measured on gridded crops, 19/12).
"""
import os
from PIL import Image, ImageDraw, ImageFont

SRC = os.path.expanduser("~/College/cc/fpss")
DST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "team", "screens")
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANSB = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"

BAR = (85, 132)            # y range of the phone browser's address text
def bar(x0, text):         # replace the address bar text from x0 up to the share icon
    return ("label", x0, BAR[0], 622, BAR[1], text, SANS, 27, "center")

def rows(x0, x1, ys, h, text, font, size, align="left"):
    return [("label", x0, y - h, x1, y + h, text, font, size, align) for y in ys]

JOBS = {
    "04-phone-portal-login.jpeg": ("WhatsApp Image 2026-12-19 at 3.39.16 PM.jpeg", [bar(280, "<hub>:8080")], None),
    "05-phone-api-docs.jpeg": ("WhatsApp Image 2026-12-19 at 3.39.16 PM (1).jpeg", [bar(240, "<hub>:36100/docs")], None),
    "06-phone-ssh-keys.jpeg": ("WhatsApp Image 2026-12-19 at 3.39.17 PM.jpeg", [bar(235, "<hub>:8080/#/keys")], None),
    "07-phone-vm-list.jpeg": ("WhatsApp Image 2026-12-19 at 3.39.17 PM (1).jpeg", [bar(238, "<hub>:8080/#/vms")], None),
    "08-phone-connect-campus-ports.jpeg": ("WhatsApp Image 2026-12-19 at 3.39.17 PM (2).jpeg",
        [bar(220, "<hub>:8080/#/access")]
        + rows(176, 296, [555, 653, 750], 13, "<hub>", MONO, 20)
        + rows(592, 712, [1121, 1191, 1262], 14, "<hub>", MONO, 20), None),
    "08b-phone-connect-jump-commands.jpeg": ("WhatsApp Image 2026-12-19 at 3.39.18 PM.jpeg",
        [bar(220, "<hub>:8080/#/access")]
        + rows(176, 296, [555, 653, 750], 13, "<hub>", MONO, 20)
        + rows(277, 389, [1122, 1192, 1263], 14, "<hub>", MONO, 20), None),
    "10-phone-web-console.jpeg": ("WhatsApp Image 2026-12-19 at 3.39.19 PM.jpeg",
        [bar(180, "<hub>:36100/console/<secret>")], None),
    "11-phone-paas-containers.jpeg": ("WhatsApp Image 2026-12-19 at 3.39.19 PM (1).jpeg",
        [bar(198, "<hub>:8080/#/containers")]
        + rows(551, 643, [493, 626, 760], 14, "<hub>", SANSB, 19, "left"), None),
    "12-phone-paas-app-from-outside.jpeg": ("WhatsApp Image 2026-12-19 at 3.39.19 PM (2).jpeg",
        [bar(275, "<hub>:47002")], None),
    "09-phone-ssh-campus-port-no-password.jpeg": ("WhatsApp Image 2026-12-19 at 3.39.18 PM (1).jpeg",
        [("label", 330, 440, 490, 467, "<hub>", MONO, 23, "left"),
         ("label", 377, 469, 533, 496, "<hub>", MONO, 23, "left"),
         ("label", 663, 469, 738, 496, "<hub", MONO, 23, "left"),
         ("label", 0, 497, 92, 523, ">", MONO, 23, "left"),
         ("label", 398, 659, 556, 686, "<hub>", MONO, 23, "left")],
        (0, 438, 738, 1380)),
    "13-phone-jump-host.jpeg": ("WhatsApp Image 2026-12-19 at 3.45.37 PM.jpeg",
        [("label", 274, 1099, 433, 1126, "<hub>", MONO, 23, "left")],
        (0, 1096, 738, 1400)),
    "14-phone-direct-jump-login-refused.jpeg": ("WhatsApp Image 2026-12-19 at 3.45.38 PM.jpeg",
        [("label", 358, 1288, 520, 1315, "<hub>", MONO, 23, "left")],
        (0, 1232, 738, 1400)),
    "../../practice/screens/16-tenant-isolation-b1-cannot-reach-d1vm.png": ("Screenshot From 2026-12-19 10-10-58.png",
        [("label", 770, 104, 1830, 148, "<laptop>:36100/console/<secret>", SANS, 30, "left")], None),
    "07b-provider-vms-by-node.png": ("Screenshot From 2026-12-19 15-37-47.png",
        rows(2066, 2236, [802, 917, 1030, 1146], 22, "<hub>", MONO, 30), None),
}


def label(im, x0, y0, x1, y1, text, font, size, align):
    d = ImageDraw.Draw(im)
    bg = im.getpixel(((x0 + x1) // 2, max(y0 - 3, 0)))            # background just above the box
    d.rectangle([x0, y0, x1, y1], fill=bg)
    lum = 0.3 * bg[0] + 0.59 * bg[1] + 0.11 * bg[2]
    fg = (30, 30, 30) if lum > 140 else (235, 235, 235)
    f = ImageFont.truetype(font, size)
    w = d.textlength(text, font=f)
    x = {"left": x0 + 2, "right": x1 - w - 2, "center": x0 + 4}[align]
    a, b = f.getbbox(text)[1], f.getbbox(text)[3]
    d.text((x, (y0 + y1) / 2 - (a + b) / 2), text, font=f, fill=fg)


def main():
    for out, (src, ops, crop) in JOBS.items():
        im = Image.open(os.path.join(SRC, src)).convert("RGB")
        for op in ops:
            label(im, *op[1:])
        if crop:
            im = im.crop(crop)
        p = os.path.join(DST, out)
        im.save(p, quality=92) if p.endswith(".jpeg") else im.save(p)
        print("redacted", out)
    for stale in ("14-RETAKE-run-inside-vm.jpeg",):
        p = os.path.join(DST, stale)
        if os.path.exists(p):
            os.remove(p)
            print("removed", stale)


if __name__ == "__main__":
    main()
