#!/usr/bin/env python3
"""Смотритель канала 2 на ПК Саши: выполняет поручения из очереди pk/ochered.json.

Зачем: облачная сессия Claude не видит диск D: и видеокарту. Она кладёт поручение в очередь и пушит
в GitHub. Смотритель на ПК раз в 2 минуты делает git pull, видит поручение со статусом «ждёт»,
запускает на ПК Claude Code (claude -p) со скиллом kanal2, записывает итог в очередь и пушит обратно.
Устроено по образцу смотрителя YouTube-завода, но без общих файлов с ним.

Команды очереди (белый список):
  proverka  проверить ПК: видеокарта, ffmpeg, библиотеки, Claude Code, папка исходников -> pk/proverka.md
  rolik     конвейер ролика: монтажёр, редактор, упаковщик, запись статуса (скилл kanal2)
  kadr      достать чистые (без надписей) кадры для обложек: args вида 9@40.23, через Claude Code
  oblozhka  подобрать новые обложки с нейтральным лицом для роликов из args (номера), через Claude Code
  oblozhki  скопировать готовые обложки из gotovo в kanal-2-test/oblozhki (без Claude, без расчётов)

Запуск: smotritel.cmd (окно) или avtozapusk.cmd (сам при входе в Windows).
  python smotritel.py --raz        один проход и выход
  python smotritel.py --suho       показать, что было бы сделано, ничего не запуская
  python smotritel.py --proverka   только проверка ПК

Нужен обычный Python 3, сторонних библиотек у самого смотрителя нет.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

PK = Path(__file__).resolve().parent            # instagram-proekt/kanal-2-test/pk
BASE = PK.parent                                # instagram-proekt/kanal-2-test
REPO = BASE.parent.parent                       # корень репозитория insta
OCHERED = PK / "ochered.json"
PROVERKA = PK / "proverka.md"
LOCK = PK / ".smotritel.lock"                   # локально, не в git
LOGFILE = PK / ".smotritel.log"                 # локально, не в git
AGENTS_FILE = PK / ".smotritel-agenty.json"     # счётчик вызовов Claude за день, локально

PAUSE = 120                                     # секунд между проходами
AGENT_LIMIT = 6                                 # вызовов Claude Code в сутки
AGENT_TIMEOUT = 3600                            # секунд на один ролик
VIDEO_EXT = {".mov", ".mp4", ".m4v", ".mkv"}
CPU_REZHIMY = ("sprosit", "razresheno", "capcut")
# Что коммитит смотритель. Только тексты канала 2; видео сюда не попадает (см. .gitignore рядом).
GIT_PATHS = ["instagram-proekt/kanal-2-test", "instagram-proekt/KONTEKST-PROEKTA.md"]
ALLOWED_TOOLS = ("Read,Edit,Write,Glob,Grep,Skill,"
                 "Bash(ffmpeg:*),Bash(ffprobe:*),Bash(nvidia-smi:*),Bash(python:*),Bash(py:*),"
                 "Bash(ls:*),Bash(mkdir:*)")

ENV = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", "GIT_TERMINAL_PROMPT": "0"}
SUHO = {"on": False}


def now():
    return datetime.datetime.now()


def stamp():
    return f"{now():%d.%m %H:%M}"


def log(msg):
    line = f"[{now():%d.%m %H:%M:%S}] {msg}"
    print(line, flush=True)
    try:
        with LOGFILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def media_root():
    return Path(os.environ.get("KANAL2_MEDIA", r"D:\СА\Контент-завод\Insta"))


def run(cmd, timeout=None, cwd=REPO):
    """(успех, вывод). Ошибку запуска возвращает текстом, не бросает."""
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, env=ENV, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return False, f"не уложился в {timeout} с"
    except (FileNotFoundError, OSError) as e:
        return False, f"не запустилось: {e}"
    return r.returncode == 0, ((r.stdout or "") + (r.stderr or "")).strip()


# ---------- git ----------
def git(*a):
    return run(["git", "-C", str(REPO), *a], timeout=180)


def pull():
    ok, out = git("pull", "--rebase", "--autostash", "-q")
    if not ok:
        log("git pull не прошёл: " + out[-300:])
    return ok


def push(msg):
    """Коммит только текстов канала 2 и отправка в ту ветку, на которой стоит клон на ПК."""
    if SUHO["on"]:
        return True
    git("add", "--", *GIT_PATHS)
    if git("diff", "--cached", "--quiet")[0]:
        return True                              # отправлять нечего
    ok, out = git("commit", "-q", "-m", msg)
    if not ok and ("identity" in out.lower() or "user.email" in out):
        git("config", "user.name", "Смотритель канала 2 (ПК)")
        git("config", "user.email", "smotritel@kanal2.local")
        ok, out = git("commit", "-q", "-m", msg)
    if not ok:
        log("git commit не прошёл: " + out[-300:])
        return False
    for attempt in range(4):
        git("pull", "--rebase", "--autostash", "-q")
        ok, out = git("push", "-q", "origin", "HEAD")
        if ok:
            return True
        time.sleep(2 ** (attempt + 1))
    log("git push не прошёл: " + out[-300:])
    return False


# ---------- очередь ----------
def svezhie_video(n=5):
    root = media_root()
    if not root.is_dir():
        return []
    fs = [p for p in root.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXT]
    return sorted(fs, key=lambda p: p.stat().st_mtime, reverse=True)[:n]


def razobrat(z):
    """Проверка поручения по белому списку. Возвращает (цель, режим_cpu) или текст отказа."""
    rolik = str(z.get("rolik", "")).strip()
    args = [str(a) for a in z.get("args", [])]
    cpu = "sprosit"
    if len(args) == 2 and args[0] == "--cpu" and args[1] in CPU_REZHIMY:
        cpu = args[1]
    elif args:
        return "аргументы вне белого списка: допустимо только --cpu sprosit|razresheno|capcut"
    if rolik == "":
        fs = svezhie_video(1)
        if not fs:
            return f"в {media_root()} нет видеофайлов"
        return (f"самый свежий файл «{fs[0].name}»", cpu)
    if re.fullmatch(r"\d{1,2}", rolik):
        return (f"ролик №{int(rolik)} (файл найди сам: самый свежий, номер сверь по расшифровке)", cpu)
    # имя файла: без путей и спецсимволов, только из папки исходников
    if re.fullmatch(r"[\w\- .()]{1,120}", rolik) and Path(rolik).suffix.lower() in VIDEO_EXT:
        if (media_root() / rolik).is_file():
            return (f"файл «{rolik}»", cpu)
        return f"файла «{rolik}» нет в {media_root()}"
    return "поле rolik: пусто (самый свежий файл), номер ролика или имя файла из папки исходников"


CPU_TEXT = {
    "sprosit": ("Саша ещё НЕ решил про два этапа, которые не идут на GPU (вшивание субтитров и плашки; усиление "
                "звука и лимитер). Их НЕ запускай. Сделай всё остальное на видеокарте: обрезанный файл без "
                "субтитров, файлы .ass и .srt, число «на сколько дБ поднять», кадр обложки без текста. В "
                "status.md запиши стадию «ждёт решения Саши: субтитры и звук на процессоре или в CapCut»."),
    "razresheno": ("Саша РАЗРЕШИЛ для этого ролика два этапа на процессоре: вшивание субтитров и плашки, "
                   "усиление звука и лимитер. Всё остальное только на видеокарте. В отчёте укажи это прямо."),
    "capcut": ("Саша решил: субтитры и громкость ставит сам в CapCut. Не вшивай и звук не усиливай: отдай "
               "обрезанный файл, .ass и .srt и число «на сколько дБ поднять»."),
}


def prompt_rolik(cel, cpu):
    return (
        "Ты запущен смотрителем канала 2 на ПК Саши с GeForce RTX 5070 Ti, без человека рядом: вопрос в чате "
        "никто не увидит. Прочитай CLAUDE.md (раздел «Анализ видео — только на GeForce») и выполни скилл kanal2 "
        f"(.claude/skills/kanal2/SKILL.md), режим «ролик»: {cel}. Папка исходников: {media_root()}. "
        "Роли по очереди: монтажёр, редактор, упаковщик, запись статуса. "
        "Правило GeForce выполняй буквально: до запуска проверь каждый этап реальным вычислением на карте и "
        "nvidia-smi. " + CPU_TEXT[cpu] + " "
        "Любой ДРУГОЙ этап не идёт на GPU (нет библиотеки, нет поддержки) — не запускай его, не считай на "
        "процессоре, остановись и запиши в status.md и в отчёт, какой этап и почему. Вместо вопроса Саше в чате "
        "пиши вопрос в status.md. "
        "Исходник не трогай и не удаляй. Ролик не публикуй. Видео в репозиторий не клади. "
        "git commit и git push не делай: тексты отправит смотритель. "
        "Обнови instagram-proekt/kanal-2-test/status.md и напиши отчёт в instagram-proekt/kanal-2-test/log/ "
        "с честным списком: что считалось на GPU, что на процессоре, что не сделано. "
        "Последней строкой ответа напиши «ИТОГ:» и в 2–4 предложениях: номер ролика, стадия, вердикт редактора, "
        "что ждёт Сашу."
    )


def prompt_oblozhka(nomera):
    spisok = ", ".join("№" + n for n in nomera)
    gotovo = media_root() / "gotovo"
    return (
        "Ты запущен смотрителем канала 2 на ПК Саши с GeForce RTX 5070 Ti, без человека рядом: вопрос в чате "
        "никто не увидит. Прочитай CLAUDE.md (раздел «Анализ видео — только на GeForce»), "
        "instagram-proekt/kanal-2-test/stil-kadra.md и прошлые отчёты в instagram-proekt/kanal-2-test/log/ "
        "(как делались обложки). "
        f"Задача: подобрать новые обложки для готовых роликов {spisok}. Саше не нравятся нынешние: на них у него "
        "открыт рот или гримаса. Нужен кадр с НЕЙТРАЛЬНЫМ лицом: рот закрыт, глаза открыты, взгляд в камеру, "
        "без прищура, без моргания, без смазанного движения. "
        f"Ориентир — файл {gotovo / '05-oblozhka.png'}: открой его и смотри на выражение лица. "
        f"Готовые ролики лежат в {gotovo} (NN-название.mp4; для ролика 3 бери последнюю версию v4). "
        "Для каждого ролика: достань кадры из готового файла с шагом 0,1–0,2 с, просмотри их сам как картинки и "
        "выбери 2–3 лучших. Сначала ищи там, где на экране стоит заголовок. Если среди кадров с заголовком "
        "нейтрального лица нет — возьми кадр с нейтральным лицом из другого места ролика и наложи заголовок "
        "тем же стилем и тем же способом, каким делались прежние обложки. "
        "Правило GeForce выполняй буквально. Используй только те способы и те разрешения на процессор, которыми "
        "уже делались обложки этих роликов (см. отчёты). Нового этапа на процессоре не добавляй: если без него "
        "никак — не делай и напиши об этом в ИТОГ. "
        f"Результат: полноразмерные PNG в {gotovo} с именами NN-oblozhka-n1.png, NN-oblozhka-n2.png, "
        "NN-oblozhka-n3.png (прежние обложки не трогай) и уменьшенные копии JPEG до 600 КБ каждая в "
        "instagram-proekt/kanal-2-test/oblozhki/ с теми же именами и расширением .jpg (тем же способом, каким "
        "сделан 03-oblozhka.jpg). "
        "В instagram-proekt/kanal-2-test/podpisi.md допиши раздел «Новые обложки (нейтральное лицо)»: для "
        "каждого файла — время кадра и одна строка, что с лицом. Исходники и готовые ролики не трогай и не "
        "пересобирай. Ничего не публикуй. Видео в репозиторий не клади. git commit и git push не делай. "
        "Последней строкой ответа напиши «ИТОГ:» и в 2–4 предложениях: сколько обложек сделано по каждому "
        "ролику, какая лучшая, что не получилось."
    )


def prompt_kadr(pary):
    gotovo = media_root() / "gotovo"
    spisok = "; ".join(f"ролик №{n} — около {t} с от начала готового файла" for n, t in pary)
    return (
        "Ты запущен смотрителем канала 2 на ПК Саши с GeForce RTX 5070 Ti, без человека рядом: вопрос в чате "
        "никто не увидит. Прочитай CLAUDE.md (раздел «Анализ видео — только на GeForce»), "
        "instagram-proekt/kanal-2-test/stil-kadra.md и отчёты о монтаже этих роликов в "
        "instagram-proekt/kanal-2-test/log/. "
        f"Саша сам выбрал кадры для обложек и прислал скриншоты из телефона: {spisok}. "
        "Скриншоты лежат в instagram-proekt/kanal-2-test/oblozhki/orientiry/NN.jpg (NN — номер ролика): "
        "открой каждый и смотри на позу, поворот головы и выражение лица. Время на скриншоте записано как "
        "СС,ЦЦ, и вторая часть может быть сотыми секунды или номером кадра, поэтому точный кадр ищи по "
        "сходству со скриншотом в пределах секунды от указанного времени. "
        f"Готовые ролики лежат в {gotovo} (для ролика 3 последняя версия v4). Если в ролике с этим номером "
        "около указанного времени похожего кадра нет — проверь другие готовые ролики с той же одеждой и местом "
        "и возьми кадр оттуда, а в ИТОГ напиши, из какого он ролика. "
        "Задача: получить этот же кадр ЧИСТЫМ — без заголовка, без субтитров и без плашек, но с тем же "
        "кадрированием 1080x1920 и тем же цветом (kino.cube), что в готовом ролике. Для этого возьми исходник "
        "и параметры монтажа из рабочей папки ролика (они названы в отчёте), пересчитай время готового файла "
        "во время исходника и сделай один кадр той же цепочкой, что при монтаже, только без шага с надписями. "
        "Сверь результат с тем же кадром готового ролика: поза и цвет должны совпасть. Надписи на кадр НЕ "
        "накладывай: их сделает облачный чат. "
        "Правило GeForce выполняй буквально: декодирование, цвет и сохранение — теми же способами на "
        "видеокарте, какими делались ролики и обложки (см. отчёты, включая log/2026-12-26-oblozhki-neitralnye.md). "
        "Нового этапа на процессоре не добавляй: если без него никак — не делай и напиши об этом в ИТОГ. "
        f"Результат: PNG в {gotovo} с именами NN-kadr-chistyi.png и копии JPEG высокого качества (до 1,5 МБ "
        "каждая, 1080x1920) в instagram-proekt/kanal-2-test/oblozhki/ с именами NN-kadr-chistyi.jpg. "
        "Исходники, готовые ролики и прежние обложки не трогай и не пересобирай. Ничего не публикуй. Видео в "
        "репозиторий не клади. git commit и git push не делай. "
        "Последней строкой ответа напиши «ИТОГ:» и в 2–4 предложениях: какие кадры сделаны, точное время "
        "каждого в готовом файле и в исходнике, что не получилось."
    )


def agent_limit_ok():
    try:
        cnt = json.loads(AGENTS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cnt = {}
    return cnt.get(f"{now():%Y-%m-%d}", 0) < AGENT_LIMIT, cnt


def zapustit_rolik(cel, cpu, prompt=None):
    cmd0 = os.environ.get("KANAL2_CLAUDE", "claude")
    if not shutil.which(cmd0):
        return False, "Claude Code (claude) на ПК не найден: установить и войти (claude, затем /login)"
    ok_lim, cnt = agent_limit_ok()
    if not ok_lim:
        return None, f"лимит вызовов Claude на сегодня ({AGENT_LIMIT}) исчерпан, поручение остаётся в очереди"
    if SUHO["on"]:
        return True, f"(сухой прогон) запустил бы Claude: {cel}, режим процессора {cpu}"
    ok, out = run([cmd0, "-p", prompt or prompt_rolik(cel, cpu), "--allowedTools", ALLOWED_TOOLS,
                   "--permission-mode", "acceptEdits"], timeout=AGENT_TIMEOUT)
    today = f"{now():%Y-%m-%d}"
    AGENTS_FILE.write_text(json.dumps({today: cnt.get(today, 0) + 1}), encoding="utf-8")
    if not ok and re.search(r"(?i)authenticat|oauth|log ?in|api key", out):
        out += "\nПохоже, Claude Code на ПК не залогинен: в командной строке — claude, затем /login."
    m = re.search(r"ИТОГ:.*", out, flags=re.S)
    return ok, (m.group(0) if m else out)[-900:]


def ochered():
    """Одно поручение за проход. Возвращает True, если что-то выполнено."""
    try:
        q = json.loads(OCHERED.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        log(f"очередь не читается: {e}")
        return False
    for z in q:
        if z.get("status") != "ждёт":
            continue
        kom = z.get("komanda")
        if kom == "proverka":
            log(f"поручение {z.get('id')}: проверка ПК")
            proverka()
            z.update(status="готово", itog="отчёт: instagram-proekt/kanal-2-test/pk/proverka.md", vremya=stamp())
        elif kom == "oblozhki":
            log(f"поручение {z.get('id')}: обложки в репозиторий")
            z.update(status="готово", itog=oblozhki(z.get("args") or []), vremya=stamp())
        elif kom == "kadr":
            pary = [re.fullmatch(r"(\d{1,2})@(\d{1,3}\.\d{1,2})", str(x)) for x in (z.get("args") or [])]
            if not (1 <= len(pary) <= 6 and all(pary)):
                z.update(status="отклонено", itog="args: от 1 до 6 строк вида 9@40.23 (ролик@секунды)", vremya=stamp())
            else:
                pary = [m.groups() for m in pary]
                log(f"поручение {z.get('id')}: чистые кадры для обложек, {pary}")
                ok, out = zapustit_rolik("чистые кадры " + ", ".join(n for n, _ in pary), "-", prompt_kadr(pary))
                if ok is None:
                    log(out)
                    return False
                z.update(status="готово" if ok else "ошибка", itog=out, vremya=stamp())
        elif kom == "oblozhka":
            nomera = [str(x) for x in (z.get("args") or [])]
            if not (1 <= len(nomera) <= 6 and all(re.fullmatch(r"\d{1,2}", n) for n in nomera)):
                z.update(status="отклонено", itog="args: от 1 до 6 номеров роликов, только цифры", vremya=stamp())
            else:
                log(f"поручение {z.get('id')}: подбор обложек, ролики {', '.join(nomera)}")
                ok, out = zapustit_rolik("подбор обложек " + ", ".join(nomera), "-", prompt_oblozhka(nomera))
                if ok is None:
                    log(out)
                    return False
                z.update(status="готово" if ok else "ошибка", itog=out, vremya=stamp())
        elif kom == "rolik":
            r = razobrat(z)
            if isinstance(r, str):
                z.update(status="отклонено", itog=r, vremya=stamp())
            else:
                log(f"поручение {z.get('id')}: ролик, {r[0]}, процессор: {r[1]}")
                ok, out = zapustit_rolik(*r)
                if ok is None:                   # лимит: оставить «ждёт»
                    log(out)
                    return False
                z.update(status="готово" if ok else "ошибка", itog=out, vremya=stamp())
        else:
            z.update(status="отклонено", itog="команда вне белого списка (есть: proverka, rolik, oblozhki, oblozhka, kadr)", vremya=stamp())
        log(f"поручение {z.get('id')}: {z['status']}")
        if not SUHO["on"]:
            OCHERED.write_text(json.dumps(q, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        push(f"Смотритель канала 2: поручение {z.get('id')} — {z['status']}")
        return True
    return False


# ---------- обложки: маленькие картинки из gotovo в репозиторий ----------
def oblozhki(imena=()):
    """Копирует готовые обложки (gotovo\\*oblozhka*.png/.jpg) в kanal-2-test/oblozhki, чтобы облако
    могло прислать их Саше. Только копирование файлов: видео не трогает, ничего не считает."""
    src, dst = media_root() / "gotovo", BASE / "oblozhki"
    if not src.is_dir():
        return f"нет папки {src}"
    vzyato, propusk = [], []
    for p in sorted(src.iterdir()):
        if not (p.is_file() and "oblozhka" in p.name.lower() and p.suffix.lower() in (".png", ".jpg", ".jpeg")):
            continue
        if imena and p.name not in imena:
            continue
        if p.stat().st_size > (12 if imena else 5) * 1024 * 1024:
            propusk.append(p.name)
            continue
        if not SUHO["on"]:
            dst.mkdir(exist_ok=True)
            shutil.copy2(p, dst / p.name)
        vzyato.append(p.name)
    return ("обложки в instagram-proekt/kanal-2-test/oblozhki: " + (", ".join(vzyato) or "ни одной")
            + (("; пропущены (слишком большие): " + ", ".join(propusk)) if propusk else ""))


# ---------- проверка ПК ----------
def proverka():
    """Что есть на ПК для монтажа. Ничего тяжёлого не считает; каждый этап перед роликом проверяет скилл."""
    L = [f"# Проверка ПК, канал 2 ({stamp()})", ""]

    def row(ok, text):
        L.append(f"- **{'OK' if ok else 'НЕТ'}** {text}")

    ok, out = run(["nvidia-smi", "--query-gpu=name,driver_version,utilization.gpu,memory.used,memory.total",
                   "--format=csv,noheader"], timeout=30)
    row(ok, "nvidia-smi: " + (out.splitlines()[0] if ok and out else out[-200:]))

    ff = shutil.which("ffmpeg")
    row(bool(ff), f"ffmpeg: `{ff}`" if ff else "ffmpeg не найден в PATH")
    if ff:
        _, enc = run([ff, "-hide_banner", "-encoders"], timeout=30)
        _, flt = run([ff, "-hide_banner", "-filters"], timeout=30)
        _, hw = run([ff, "-hide_banner", "-hwaccels"], timeout=30)
        row("h264_nvenc" in enc, "кодировщик h264_nvenc")
        row("scale_cuda" in flt, "фильтр scale_cuda")
        row("cuda" in hw, "декодирование -hwaccel cuda")
        ok, out = run([ff, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                       "testsrc=duration=1:size=1080x1920:rate=30", "-c:v", "h264_nvenc", "-f", "null", "-"],
                      timeout=60)
        row(ok, "пробное кодирование h264_nvenc" + ("" if ok else ": " + out[-200:]))

    for mod, what in (("faster_whisper", "расшифровка речи"), ("numba", "математика по звуку (numba CUDA)")):
        ok, out = run([sys.executable, "-c", f"import {mod}; print({mod}.__version__)"], timeout=60)
        row(ok, f"{mod} ({what}) в {sys.executable}: " + (out if ok else "не установлен в этом Python"))

    cl = shutil.which(os.environ.get("KANAL2_CLAUDE", "claude"))
    row(bool(cl), f"Claude Code на ПК: `{cl}`" if cl else "Claude Code (claude) не найден")

    root = media_root()
    row(root.is_dir(), f"папка исходников `{root}`")
    for p in svezhie_video():
        t = datetime.datetime.fromtimestamp(p.stat().st_mtime)
        L.append(f"  - {p.name}, {p.stat().st_size / 1e6:.0f} МБ, {t:%d.%m %H:%M}")
    _, br = git("rev-parse", "--abbrev-ref", "HEAD")
    L += ["", f"Ветка клона на ПК: `{br}`. Смотритель подтягивает и отправляет именно её.", "",
          "Вшивание субтитров и усиление звука на GPU не идут в принципе (libass, звуковые фильтры ffmpeg): "
          "это не проверяется, решение по ним принимает Саша."]
    text = "\n".join(L) + "\n"
    if SUHO["on"]:
        print(text)
    else:
        PROVERKA.write_text(text, encoding="utf-8")
    return text


# ---------- замок: один смотритель на ПК ----------
def lock_busy():
    try:
        pid = int(LOCK.read_text(encoding="utf-8").split()[0])
        return pid != os.getpid() and time.time() - LOCK.stat().st_mtime < 90, pid
    except (OSError, ValueError, IndexError):
        return False, None


def lock_keeper():
    while True:
        try:
            LOCK.write_text(f"{os.getpid()} {now():%Y-%m-%d %H:%M:%S}", encoding="utf-8")
        except OSError:
            pass
        time.sleep(30)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--raz", action="store_true", help="один проход")
    ap.add_argument("--suho", action="store_true", help="только показать действия")
    ap.add_argument("--proverka", action="store_true", help="проверить ПК и отправить pk/proverka.md")
    a = ap.parse_args()
    SUHO["on"] = a.suho
    if a.proverka:
        pull()
        proverka()
        push("Смотритель канала 2: проверка ПК")
        return
    if not SUHO["on"]:
        busy, pid = lock_busy()
        if busy:
            log(f"уже работает другой смотритель канала 2 (PID {pid}), этот выходит")
            sys.exit(3)
        threading.Thread(target=lock_keeper, daemon=True).start()
    _, br = git("rev-parse", "--abbrev-ref", "HEAD")
    log(f"смотритель канала 2 запущен: репозиторий {REPO}, ветка {br}, исходники {media_root()}, "
        f"проход раз в {PAUSE} с")
    kod = Path(__file__).read_bytes()
    while True:
        if not SUHO["on"]:
            pull()
            if Path(__file__).read_bytes() != kod:
                log("смотритель обновился из GitHub, перезапускаюсь")
                sys.exit(4)                      # smotritel.cmd запустит заново
        ochered()
        if a.raz or a.suho:
            break
        time.sleep(PAUSE)


if __name__ == "__main__":
    main()
