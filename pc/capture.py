"""Capture backend selection for the Win2Phone virtual display.

Two backends, chosen automatically per session:

``ddagrab`` (preferred on NVIDIA)
    DXGI Desktop Duplication -> D3D11 texture -> NVENC. The frame never leaves
    GPU memory, so there is no 4.6 MB BGRA copy through a Python pipe. FFmpeg
    also draws the mouse cursor into the duplicated frame, so cursor.py is not
    needed on this path.

``gdi`` (fallback, the old implementation)
    mss BitBlt -> BGRA bytearray -> cursor.py -> FFmpeg stdin. Works everywhere,
    but measured ~16.5 ms just for the grab at 720x1600.

Why probing is necessary
    ddagrab identifies outputs by DXGI index, not by device name, and the index
    is not stable across driver restarts. We probe each index for its native
    size and match it against the virtual display's geometry. If two outputs
    report the same size we refuse to guess and fall back to ``gdi`` — grabbing
    the laptop panel and streaming it to the phone is far worse than being slow.

Note: ddagrab's first frame is always black. We drop one frame on startup.
"""
from __future__ import annotations

import re
import subprocess
import sys
import time

# Keep this in sync with host.py's CREATE_NO_WINDOW.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_SIZE_RE = re.compile(r"Video: [^,]+, [^,]+, (\d+)x(\d+)")


def probe_outputs(ffmpeg: str, max_idx: int = 8, timeout: float = 6.0
                  ) -> list[tuple[int, int, int]]:
    """Return [(dxgi_index, width, height), ...] for all active outputs.

    Indices are contiguous from 0, so the first failure ends the scan.
    """
    found: list[tuple[int, int, int]] = []
    for idx in range(max_idx):
        cmd = [
            ffmpeg, "-hide_banner", "-loglevel", "info",
            "-f", "lavfi", "-i",
            f"ddagrab=output_idx={idx}:framerate=30:draw_mouse=0",
            "-frames:v", "1", "-f", "null", "-",
        ]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True,
                               timeout=timeout, creationflags=_NO_WINDOW)
        except (subprocess.TimeoutExpired, OSError):
            break
        if r.returncode != 0:
            break
        m = _SIZE_RE.search(r.stderr or "")
        if not m:
            continue
        found.append((idx, int(m.group(1)), int(m.group(2))))
    return found


def select_output(ffmpeg: str, width: int, height: int
                  ) -> tuple[int | None, str]:
    """Pick the DXGI output that is the virtual display.

    Returns (output_idx, reason). ``None`` means "use the gdi fallback"; the
    reason goes into the log so the decision is auditable.
    """
    try:
        outputs = probe_outputs(ffmpeg)
    except Exception as exc:                      # pragma: no cover - defensive
        return None, f"ddagrab 探测失败：{exc}"
    if not outputs:
        return None, "ddagrab 没有枚举到 DXGI 输出"

    matches = [idx for idx, w, h in outputs if (w, h) == (width, height)]
    if len(matches) == 1:
        return matches[0], f"output={matches[0]} {width}x{height}"

    if not matches:
        sizes = ", ".join(f"#{i}={w}x{h}" for i, w, h in outputs)
        return None, f"没有 {width}x{height} 的输出（{sizes}）"

    # Same-size outputs (e.g. two 1920x1080 monitors): resolution is not an
    # identity. Guessing 0 would stream the laptop panel, so don't guess.
    ids = ", ".join(f"#{i}" for i in matches)
    return None, f"多个输出同为 {width}x{height}（{ids}），无法可靠区分"


def build_ffmpeg_cmd(cfg, w: int, h: int, codec: str,
                     backend: str, output_idx: int | None) -> list[str]:
    """Build the FFmpeg command for either capture backend.

    Critical: do NOT pass ``-pix_fmt yuv420p`` on the ddagrab path. ddagrab
    produces a d3d11 hardware frame and the auto scaler cannot convert it to a
    CPU pixel format; NVENC already emits yuv420p by default, which MediaCodec
    decodes natively. Forcing the option made the whole pipeline fail.
    """
    if codec == "nvenc":
        venc = ["-c:v", "h264_nvenc", "-preset", "p1", "-tune", "ull"]
    else:
        venc = ["-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency"]

    if backend == "ddagrab" and output_idx is not None:
        pre = ["-hwaccel", "d3d11va", "-hwaccel_output_format", "d3d11"]
        src = [
            "-f", "lavfi", "-i",
            f"ddagrab=output_idx={output_idx}:framerate={cfg.fps}:draw_mouse=1",
        ]
    else:
        pre = []
        src = ["-f", "rawvideo", "-pix_fmt", "bgra",
               "-s", f"{w}x{h}", "-r", str(cfg.fps), "-i", "pipe:0"]

    return [
        cfg.ffmpeg, "-hide_banner", "-loglevel", "error",
        *pre, *src, "-an", *venc,
        "-b:v", cfg.bitrate, "-g", str(cfg.fps), "-bf", "0",
        "-f", "h264", "pipe:1",
    ]


if __name__ == "__main__":
    ffmpeg = sys.argv[1] if len(sys.argv) > 1 else "ffmpeg"
    size = sys.argv[2] if len(sys.argv) > 2 else None
    t0 = time.perf_counter()
    for idx, w, h in probe_outputs(ffmpeg):
        print(f"output #{idx}: {w}x{h}")
    print(f"probe took {(time.perf_counter() - t0) * 1000:.0f} ms")
    if size:
        sw, sh = (int(x) for x in size.lower().split("x"))
        idx, why = select_output(ffmpeg, sw, sh)
        print(f"select {sw}x{sh} -> {idx} ({why})")
