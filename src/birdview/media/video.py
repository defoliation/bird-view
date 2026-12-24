"""Make browser-compatible copies of silent HEVC camera recordings."""

import shutil
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import av
import cv2 as cv

from birdview.core.storage import atomic
from birdview.recognition.tracking import separate


def video_entry(r):
    seen = [(t, b) for t, boxes in r["frames"] for b in separate(boxes)]
    if not seen or max(b[4] for _, b in seen) < 0.20:
        return None
    t, _box = max(seen, key=lambda pair: pair[1][4])
    return {
        "name": r["name"],
        "start": r["start"],
        "duration": r["frames"][-1][0],
        "poster": t,
        "jump": seen[0][0],
        "birds": [],
    }


def _matches(path, size, frames=None):
    if not path.is_file():
        return False
    try:
        with av.open(str(path)) as video:
            stream = video.streams.video[0]
            c = stream.cctx
            if (c.width, c.height) != size or c.name != "h264" or not stream.frames:
                return False
            if frames is None:
                return True
            return stream.frames == frames and next(video.decode(stream), None) is not None
    except (av.error.FFmpegError, OSError, IndexError):
        return False


def preview(source, folder, entry, heartbeat=lambda: None, force=False, encoder="libx264"):
    stem = source.stem
    media = folder / "视频"
    media.mkdir(parents=True, exist_ok=True)
    dest = media / (stem + ".mp4")
    poster = media / (stem + ".jpg")
    with av.open(str(source)) as src:
        video = src.streams.video[0]
        size = video.cctx.width, video.cctx.height
        if not force and poster.exists() and _matches(dest, size):
            return
        if shutil.disk_usage(media).free < 2 * 1024**3 + source.stat().st_size:
            raise OSError("空间不足")
        video.cctx.thread_count = 3
        with TemporaryDirectory(dir=media, prefix=".preview-") as work:
            tmp = Path(work) / dest.name
            count, jpg = _encode(src, tmp, size, entry["poster"], heartbeat, encoder)
            if not _matches(tmp, size, count):
                raise ValueError("预览校验失败")
            atomic(poster, jpg)
            tmp.replace(dest)


def _encode(src, tmp, size, poster_time, heartbeat, encoder):
    with av.open(str(tmp), "w", format="mp4", options={"movflags": "+faststart"}) as out:
        st = out.add_stream(encoder, rate=Fraction(100, 7))
        st.cctx.width, st.cctx.height = size
        st.cctx.thread_count = 4
        st.cctx.pix_fmt = "yuv420p"
        if encoder == "h264_amf":
            st.cctx.options = {
                "quality": "quality",
                "rc": "cqp",
                "qp_i": "17",
                "qp_p": "18",
                "qp_b": "19",
                "g": "28",
            }
        else:
            st.cctx.options = {"preset": "veryfast", "crf": "17", "g": "28"}
        st.time_base = st.cctx.time_base = Fraction(1, 1000)
        last = -1
        poster = None
        count = 0
        for i, frame in enumerate(src.decode(video=0)):
            if frame.time is None:
                continue
            pts = round(frame.time * 1000)
            if pts <= last:
                continue
            if i % 240 == 0:
                heartbeat()
                if shutil.disk_usage(tmp.parent).free < 2 * 1024**3:
                    raise OSError("空间不足")
            if poster is None and frame.time >= poster_time - 0.02:
                pic = frame.reformat(width=640, height=360, format="bgr24").to_ndarray()
                ok, jpg = cv.imencode(".jpg", pic, [cv.IMWRITE_JPEG_QUALITY, 90])
                if ok:
                    poster = jpg.tobytes()
            frame = frame.reformat(format="yuv420p")
            frame.time_base = Fraction(1, 1000)
            frame.pts = last = pts
            frame.pict_type = 0
            out.mux(st.encode(frame))
            count += 1
        out.mux(st.encode())
    if poster is None or last <= 0:
        raise ValueError("预览不完整")
    return count, poster
