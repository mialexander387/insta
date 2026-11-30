#!/usr/bin/env python3
"""
reels_rec.py — запись экрана для разбора референсных Reels.

Никакого доступа к API Instagram и никакого скрейпинга: скрипт просто
записывает экран (или его часть), пока вы сами листаете ленту, а потом
режет запись на отдельные ролики и (по желанию) делает расшифровку речи.

Команды:
  devices     показать доступные экраны и аудиоустройства
  record      записать экран; F8 (или Enter) — «следующий ролик», F9 (или q+Enter) — стоп
  split       нарезать запись на ролики по меткам (или по свайпам), убрать рекламу
  transcribe  расшифровать ролики через Whisper и собрать notes.md
  all         record → split → transcribe одной командой

Нужен ffmpeg в PATH. Необязательно: pynput (горячие клавиши), faster-whisper,
tesseract (фильтр рекламы).
"""
import argparse
import json
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

OS = platform.system()  # "Windows" | "Darwin" | "Linux"


def need_ffmpeg():
    if not shutil.which("ffmpeg"):
        sys.exit("Не найден ffmpeg. Установите его и добавьте в PATH (см. README).")


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace", **kw)


# ---------------------------------------------------------------- devices

def cmd_devices(_args):
    need_ffmpeg()
    if OS == "Windows":
        out = run(["ffmpeg", "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"]).stderr
        print("Аудиоустройства DirectShow (имя передавайте в --audio):")
        for name in re.findall(r'"([^"]+)"\s*\(audio\)', out):
            print("  ", name)
        print("\nЗвук системы обычно называется «Стерео микшер» / «Stereo Mix»"
              " (включите его в настройках звука) или ставится virtual-audio-capturer.")
    elif OS == "Darwin":
        out = run(["ffmpeg", "-hide_banner", "-f", "avfoundation", "-list_devices", "true", "-i", ""]).stderr
        print(out)
        print("Экран: --screen N (номер «Capture screen N»), звук: --audio N."
              " Для звука системы поставьте BlackHole и выберите его.")
    else:
        print("Экран: X11, по умолчанию $DISPLAY (Wayland не поддерживается x11grab).")
        if shutil.which("pactl"):
            out = run(["pactl", "list", "short", "sources"]).stdout
            print("\nИсточники PulseAudio/PipeWire (звук системы — те, что *.monitor):")
            for line in out.splitlines():
                parts = line.split("\t")
                if len(parts) > 1:
                    print("  ", parts[1])
        else:
            print("pactl не найден; для звука используйте --audio default")


# ---------------------------------------------------------------- record

def parse_region(s):
    """'x,y,w,h' -> tuple"""
    try:
        x, y, w, h = (int(v) for v in s.split(","))
        return x, y, w, h
    except ValueError:
        sys.exit("--region ожидает формат x,y,ширина,высота, например 0,0,540,960")


def build_ffmpeg_cmd(args, out_path):
    fps = str(args.fps)
    region = parse_region(args.region) if args.region else None
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    vf = []

    if OS == "Windows":
        cmd += ["-f", "gdigrab", "-framerate", fps, "-draw_mouse", "1"]
        if region:
            x, y, w, h = region
            cmd += ["-offset_x", str(x), "-offset_y", str(y), "-video_size", f"{w}x{h}"]
        cmd += ["-i", "desktop"]
        if args.audio:
            cmd += ["-f", "dshow", "-i", f"audio={args.audio}"]
    elif OS == "Darwin":
        audio = args.audio if args.audio else "none"
        cmd += ["-f", "avfoundation", "-framerate", fps, "-capture_cursor", "1",
                "-i", f"{args.screen}:{audio}"]
        if region:
            x, y, w, h = region
            vf.append(f"crop={w}:{h}:{x}:{y}")
    else:
        import os
        display = os.environ.get("DISPLAY", ":0")
        if region:
            x, y, w, h = region
            cmd += ["-f", "x11grab", "-framerate", fps, "-video_size", f"{w}x{h}",
                    "-i", f"{display}+{x},{y}"]
        else:
            cmd += ["-f", "x11grab", "-framerate", fps, "-i", display]
        if args.audio:
            cmd += ["-f", "pulse", "-i", args.audio]

    if args.height:
        vf.append(f"scale=-2:{args.height}")
    vf.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")  # libx264 требует чётные размеры
    cmd += ["-vf", ",".join(vf),
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p"]
    if args.audio:
        cmd += ["-c:a", "aac", "-b:a", "128k"]
    cmd.append(str(out_path))
    return cmd


def cmd_record(args):
    need_ffmpeg()
    session = Path(args.out) / datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    session.mkdir(parents=True, exist_ok=True)
    video = session / "recording.mkv"  # mkv не ломается, если запись прервалась
    cmd = build_ffmpeg_cmd(args, video)

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, text=True)
    t0 = time.monotonic()
    markers = [0.0]
    stop = threading.Event()
    lock = threading.Lock()

    def mark():
        with lock:
            t = round(time.monotonic() - t0, 2)
            if t - markers[-1] > 1.0:  # защита от двойного нажатия
                markers.append(t)
                print(f"  ▸ ролик #{len(markers)} с {t:.1f} c", flush=True)

    listener = None
    try:
        from pynput import keyboard

        def on_press(key):
            if key == keyboard.Key.f8:
                mark()
            elif key == keyboard.Key.f9:
                stop.set()
                return False

        listener = keyboard.Listener(on_press=on_press)
        listener.start()
        print("Идёт запись. F8 — следующий ролик, F9 — стоп (работает в любом окне).")
    except Exception:
        print("Идёт запись. Enter в этом окне — следующий ролик, q + Enter — стоп.")
        print("(Поставьте pynput, чтобы размечать горячими клавишами из любого окна.)")

    def read_terminal():
        for line in sys.stdin:
            if line.strip().lower() == "q":
                stop.set()
                return
            mark()

    threading.Thread(target=read_terminal, daemon=True).start()

    try:
        while not stop.is_set() and proc.poll() is None:
            if args.duration and time.monotonic() - t0 >= args.duration:
                break
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    finally:
        duration = round(time.monotonic() - t0, 2)
        if proc.poll() is None:
            try:
                proc.stdin.write("q")
                proc.stdin.flush()
                proc.wait(timeout=15)
            except Exception:
                proc.terminate()
        if listener:
            listener.stop()

    if proc.returncode not in (0, 255, None) or not video.exists():
        sys.exit(f"ffmpeg завершился с ошибкой (код {proc.returncode}). Команда:\n{' '.join(cmd)}")

    (session / "markers.json").write_text(
        json.dumps({"markers": markers, "duration": duration}, indent=2), encoding="utf-8")
    print(f"\nГотово: {video}  ({duration:.0f} c, меток: {len(markers) - 1})")
    return session


# ---------------------------------------------------------------- split

def probe_duration(video):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "default=nw=1:nk=1", str(video)]).stdout.strip()
    return float(out) if out else 0.0


def detect_scenes(video, threshold):
    """Время резких смен кадра — обычно это свайп к следующему Reels."""
    out = run(["ffmpeg", "-hide_banner", "-i", str(video), "-an",
               # 4 кадра/с: анимация свайпа укладывается в 1–2 кадра и даёт заметный скачок
               "-vf", f"fps=4,scale=270:-2,select='gt(scene,{threshold})',showinfo", "-f", "null", "-"]).stderr
    return [float(t) for t in re.findall(r"pts_time:([\d.]+)", out)]


AD_WORDS = ["реклама", "sponsored", "спонсировано", "anzeige", "publicidad"]


def is_ad(clip, words):
    """Ищет надпись «Реклама» / «Sponsored» на нескольких кадрах ролика через tesseract."""
    dur = probe_duration(clip)
    times = sorted({min(t, max(dur - 0.2, 0)) for t in (0.5, 1.5, 3.0, dur / 2)})
    tmp = clip.parent / f".{clip.stem}_frame.png"
    try:
        for t in times:
            run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.2f}",
                 "-i", str(clip), "-frames:v", "1", "-vf", "scale=iw*2:-2,format=gray", str(tmp)])
            if not tmp.exists():
                continue
            text = run(["tesseract", str(tmp), "stdout", "-l", "rus+eng"]).stdout.lower()
            for w in words:
                if re.search(rf"\b{re.escape(w)}\b", text):
                    return w
    finally:
        tmp.unlink(missing_ok=True)
    return None


def find_video(session):
    for name in ("recording.mkv", "recording.mp4"):
        if (session / name).exists():
            return session / name
    sys.exit(f"В {session} нет recording.mkv")


def cmd_split(args):
    need_ffmpeg()
    session = Path(args.session)
    if session.is_file():  # готовое видео, например запись экрана с телефона
        video = session
        session = video.parent / video.stem
        session.mkdir(exist_ok=True)
        print(f"Результат будет в {session}")
    else:
        video = find_video(session)
    duration = probe_duration(video)

    mfile = session / "markers.json"
    starts = json.loads(mfile.read_text(encoding="utf-8"))["markers"] if mfile.exists() else [0.0]
    if len(starts) <= 1 or args.auto:
        print("Меток нет — ищу свайпы по смене сцены (может резать и внутри ролика, "
              "подстройте --threshold и --min-len).")
        starts = [0.0]
        for t in detect_scenes(video, args.threshold):
            if t - starts[-1] >= args.min_len:
                starts.append(t)

    bounds = list(zip(starts, starts[1:] + [duration]))
    clips_dir = session / "clips"
    clips_dir.mkdir(exist_ok=True)
    for old in clips_dir.glob("reel_*.*"):  # убрать результат прошлой нарезки
        old.unlink()
    made = []
    for i, (a, b) in enumerate(bounds, 1):
        if b - a < args.min_len:
            continue
        out = clips_dir / f"reel_{i:03d}.mp4"
        # перекодируем, чтобы резать точно по кадру, а не по ключевым кадрам
        r = run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                 "-ss", f"{a:.2f}", "-to", f"{b:.2f}", "-i", str(video),
                 "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                 "-c:a", "aac", "-movflags", "+faststart", str(out)])
        if r.returncode != 0:
            print(f"  ! не удалось вырезать {out.name}: {r.stderr.strip()[:200]}")
            continue
        made.append({"file": out.name, "start": round(a, 2), "end": round(b, 2)})
        print(f"  {out.name}: {a:.1f}–{b:.1f} c")

    ads_dir = clips_dir / "ads"
    if ads_dir.exists():
        shutil.rmtree(ads_dir)
    if not args.keep_ads:
        if not shutil.which("tesseract"):
            print("tesseract не найден — рекламу не отфильтровал (см. README).")
        else:
            words = [w.strip().lower() for w in args.ad_words.split(",") if w.strip()]
            kept = []
            for c in made:
                hit = is_ad(clips_dir / c["file"], words)
                if hit:
                    ads_dir.mkdir(exist_ok=True)
                    shutil.move(str(clips_dir / c["file"]), str(ads_dir / c["file"]))
                    print(f"  ✕ {c['file']}: реклама («{hit}») → clips/ads/")
                else:
                    kept.append(c)
            made = kept

    (session / "clips.json").write_text(json.dumps(made, indent=2, ensure_ascii=False),
                                        encoding="utf-8")
    print(f"Нарезано роликов: {len(made)} → {clips_dir}")


# ---------------------------------------------------------------- transcribe

def fmt_ts(sec):
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}".replace(".", ",")


def has_audio(path):
    out = run(["ffprobe", "-v", "error", "-select_streams", "a",
               "-show_entries", "stream=index", "-of", "csv=p=0", str(path)]).stdout
    return bool(out.strip())


def cmd_transcribe(args):
    session = Path(args.session)
    clips_file = session / "clips.json"
    if not clips_file.exists():
        sys.exit("Сначала выполните split.")
    clips = json.loads(clips_file.read_text(encoding="utf-8"))

    model = None
    if not args.no_whisper:
        try:
            from faster_whisper import WhisperModel
            print(f"Загружаю Whisper «{args.model}» (первый раз скачается модель)…")
            model = WhisperModel(args.model, device="auto", compute_type="int8")
        except ImportError:
            print("faster-whisper не установлен — соберу только заметки без текста.")
        except Exception as e:
            print(f"Не удалось загрузить модель Whisper ({e}) — соберу заметки без текста.")

    rows = []
    for c in clips:
        path = session / "clips" / c["file"]
        text = ""
        if model and has_audio(path):
            segs, _ = model.transcribe(str(path), language=args.language or None, vad_filter=True)
            segs = list(segs)
            text = " ".join(s.text.strip() for s in segs).strip()
            srt = "\n".join(f"{i}\n{fmt_ts(s.start)} --> {fmt_ts(s.end)}\n{s.text.strip()}\n"
                            for i, s in enumerate(segs, 1))
            path.with_suffix(".srt").write_text(srt, encoding="utf-8")
            path.with_suffix(".txt").write_text(text, encoding="utf-8")
            print(f"  {c['file']}: {len(text)} символов")
        elif model:
            print(f"  {c['file']}: нет звуковой дорожки (запишите с --audio)")
        rows.append((c, text))

    lines = [f"# Референсы Reels — {session.name}", ""]
    for c, text in rows:
        dur = c["end"] - c["start"]
        lines += [
            f"## {c['file']} · {dur:.0f} c",
            "",
            f"[смотреть](clips/{c['file']})",
            "",
            "- **Автор / ссылка:** ",
            "- **Хук (первые 3 секунды):** ",
            "- **Формат:** ",
            "- **Что взять себе:** ",
            "",
        ]
        if text:
            lines += ["**Текст:**", "", f"> {text}", ""]
    (session / "notes.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Заметки: {session / 'notes.md'}")


# ---------------------------------------------------------------- main

def main():
    p = argparse.ArgumentParser(description="Запись экрана для разбора Reels")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("devices", help="список экранов и аудиоустройств")

    def rec_opts(sp):
        sp.add_argument("--out", default="recordings", help="папка для записей")
        sp.add_argument("--fps", type=int, default=30)
        sp.add_argument("--region", help="часть экрана: x,y,ширина,высота")
        sp.add_argument("--height", type=int, help="уменьшить видео до этой высоты, напр. 1280")
        sp.add_argument("--audio", help="аудиоустройство (см. devices)")
        sp.add_argument("--screen", default="1", help="macOS: номер экрана avfoundation")
        sp.add_argument("--duration", type=float, help="остановить через N секунд")

    def split_opts(sp):
        sp.add_argument("--auto", action="store_true", help="игнорировать метки, искать свайпы")
        sp.add_argument("--threshold", type=float, default=0.3, help="чувствительность смены сцены")
        sp.add_argument("--min-len", type=float, default=4.0, help="минимальная длина ролика, c")
        sp.add_argument("--keep-ads", action="store_true", help="не убирать рекламные ролики")
        sp.add_argument("--ad-words", default=",".join(AD_WORDS),
                        help="слова-признаки рекламы через запятую")

    def tr_opts(sp):
        sp.add_argument("--model", default="small", help="tiny/base/small/medium/large-v3")
        sp.add_argument("--language", default="ru", help="язык речи; пусто — автоопределение")
        sp.add_argument("--no-whisper", action="store_true", help="только заметки, без расшифровки")

    rec_opts(sub.add_parser("record", help="записать экран"))
    sp = sub.add_parser("split", help="нарезать запись на ролики")
    sp.add_argument("session", help="папка записи или любой видеофайл")
    split_opts(sp)
    sp = sub.add_parser("transcribe", help="расшифровка + notes.md")
    sp.add_argument("session", help="папка записи")
    tr_opts(sp)
    sp = sub.add_parser("all", help="record → split → transcribe")
    rec_opts(sp)
    split_opts(sp)
    tr_opts(sp)

    args = p.parse_args()
    if args.cmd == "devices":
        cmd_devices(args)
    elif args.cmd == "record":
        cmd_record(args)
    elif args.cmd == "split":
        cmd_split(args)
    elif args.cmd == "transcribe":
        cmd_transcribe(args)
    elif args.cmd == "all":
        args.session = str(cmd_record(args))
        cmd_split(args)
        cmd_transcribe(args)


if __name__ == "__main__":
    main()
