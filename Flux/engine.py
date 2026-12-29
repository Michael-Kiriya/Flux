"""Local media conversion. No GUI dependencies."""

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

import imageio_ffmpeg
from PIL import Image, ImageOps

FF = imageio_ffmpeg.get_ffmpeg_exe()
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FORMATS = (
    ("mp4", "mkv", "mov", "webm"),
    ("mp3", "wav", "flac", "m4a", "ogg"),
    ("webp", "jpg", "png", "bmp", "avif"),
)
VIDEO = ["mp4", "mov", "mkv", "avi", "webm", "m4v"]
INPUTS = (
    VIDEO,
    VIDEO + ["mp3", "wav", "flac", "aac", "ogg", "opus", "m4a"],
    ["png", "jpeg", "jpg", "webp", "avif", "bmp", "tif", "tiff"],
)


@dataclass(frozen=True)
class Settings:
    mode: int
    ext: str
    quality: int = 1
    edge: int = 0
    limit: float = 0
    fps: int = 0


class Cancelled(Exception):
    pass


def check(stop):
    if stop.is_set():
        raise Cancelled()


def probe(src):
    info = subprocess.run(
        [FF, "-nostdin", "-hide_banner", "-protocol_whitelist", "file", "-i", str(src)],
        check=False,
        capture_output=True,
        timeout=30,
        creationflags=FLAGS,
    ).stderr.decode(errors="replace")
    match = re.search(r"Duration: (\d+):(\d+):([\d.]+)", info)
    duration = (
        sum(float(n) * unit for n, unit in zip(match.groups(), (3600, 60, 1)))
        if match
        else 0
    )
    return duration, "Audio:" in info


def encode(src, dest, args, stop, update, duration, attempt):
    cmd = [
        FF,
        "-nostdin",
        "-v",
        "error",
        "-progress",
        "pipe:1",
        "-protocol_whitelist",
        "file",
        "-i",
        str(src),
        "-map_metadata",
        "-1",
        "-map_chapters",
        "-1",
        *args,
        "-y",
        str(dest),
    ]
    log = dest.parent / "error.log"
    with (
        log.open("wb") as err,
        subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=err, creationflags=FLAGS
        ) as proc,
    ):
        try:
            for line in proc.stdout:
                check(stop)
                if line.startswith(b"out_time_us=") and duration:
                    value = line.strip().split(b"=")[1]
                    if value.isdigit():
                        update(
                            f"{attempt}{min(99, int(int(value) / 10000 / duration))}%"
                        )
            if proc.wait():
                err.flush()
                detail = log.read_text(errors="replace").strip()
                raise ValueError(detail[:400] or "Ошибка FFmpeg")
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.stdout.close()


def picture(src, dest, s):
    with Image.open(src) as original:
        if getattr(original, "is_animated", False):
            raise ValueError("Анимированные изображения не поддерживаются")
        img = ImageOps.exif_transpose(original).convert("RGBA")
        if s.edge:
            img.thumbnail((s.edge, s.edge), Image.Resampling.LANCZOS)
        if s.ext in ("jpg", "bmp"):
            bg = Image.new("RGB", img.size, "white")
            bg.paste(img, mask=img.getchannel("A"))
            img = bg
        img.info.clear()
        img.save(dest, quality=(60, 82, 95)[s.quality], optimize=True)


def media(src, dest, s, stop, update):
    duration, audio = probe(src)
    q = s.quality
    if s.mode == 1:
        if not audio:
            raise ValueError("Не найдена аудиодорожка")
        codec = {
            "mp3": "libmp3lame",
            "wav": "pcm_s16le",
            "flac": "flac",
            "m4a": "aac",
            "ogg": "libvorbis",
        }[s.ext]
        args = ["-map", "0:a:0", "-vn", "-c:a", codec]
        if s.ext not in ("wav", "flac"):
            args += ["-ac", "2", "-ar", "44100", "-b:a", ("128k", "192k", "256k")[q]]
        encode(src, dest, args, stop, update, duration, "")
        return
    web = s.ext == "webm"
    filters = []
    if s.edge:
        filters.append(
            f"scale=w='min(iw,{s.edge})':h='min(ih,{s.edge})':force_original_aspect_ratio=decrease:force_divisible_by=2"
        )
    filters.append("pad=ceil(iw/2)*2:ceil(ih/2)*2")
    if s.fps:
        filters.append(f"fps={s.fps}")
    base = [
        "-map",
        "0:V:0",
        "-map",
        "0:a:0?",
        "-vf",
        ",".join(filters),
        "-pix_fmt",
        "yuv420p",
        "-c:v",
        "libvpx-vp9" if web else "libx264",
    ]
    base += ["-cpu-used", "4", "-row-mt", "1"] if web else ["-preset", "veryfast"]
    if s.ext in ("mp4", "mov"):
        base += ["-movflags", "+faststart"]
    ab = (96, 128, 192)[q] if audio else 0
    if audio:
        base += ["-c:a", "libopus" if web else "aac", "-ac", "2", "-b:a", f"{ab}k"]
    limit = int(s.limit * 1_000_000)
    if not limit:
        args = ["-crf", str(((40, 32, 24) if web else (29, 23, 18))[q])]
        if web:
            args += ["-b:v", "0"]
        encode(src, dest, base + args, stop, update, duration, "")
        return
    if not duration:
        raise ValueError("Не удалось определить длительность")
    rate = int(limit * 0.95 * 8 / duration / 1000 - ab)
    for i in range(3):
        check(stop)
        if rate < 64:
            break
        encode(
            src,
            dest,
            base + ["-b:v", f"{rate}k"],
            stop,
            update,
            duration,
            f"{i + 1}/3 · ",
        )
        size = dest.stat().st_size
        if size <= limit:
            return
        rate = int(rate * limit / size * 0.88)
    raise ValueError("Лимит слишком мал. Увеличьте размер или снизьте качество звука.")


def convert(src, folder, s, stop=None, update=lambda message: None):
    stop = stop or Event()
    check(stop)
    src = Path(src).resolve()
    folder = Path(folder).resolve()
    if s.ext not in FORMATS[s.mode] or src.suffix.lower()[1:] not in INPUTS[s.mode]:
        raise ValueError("Формат не подходит для выбранного режима")
    folder.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=folder) as temp:
        dest = Path(temp) / ("output." + s.ext)
        if s.mode == 2:
            picture(src, dest, s)
        else:
            media(src, dest, s, stop, update)
        check(stop)
        if not dest.stat().st_size:
            raise ValueError("Получен пустой файл")
        # Exclusive creation also protects files from concurrent Flux instances.
        for n in range(1, 10001):
            suffix = "" if n == 1 else f" ({n})"
            result = folder / f"{src.stem}_flux{suffix}.{s.ext}"
            try:
                output = result.open("xb")
            except FileExistsError:
                continue
            try:
                with output, dest.open("rb") as data:
                    shutil.copyfileobj(data, output, 1024 * 1024)
                check(stop)
            except BaseException:
                result.unlink(missing_ok=True)
                raise
            return result
        raise ValueError("Слишком много одноимённых файлов")
