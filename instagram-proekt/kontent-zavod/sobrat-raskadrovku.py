# Собирает raskadrovka-pervye-10.md из partiya-05-shirokii-vkhod.md.
# Запуск: python sobrat-raskadrovku.py
import re, sys
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
HERE = Path(__file__).resolve().parent
SRC = HERE / "partiya-05-shirokii-vkhod.md"
OUT = HERE / "raskadrovka-pervye-10.md"
WPS, PAUSE = 2.3, 0.2
PLANS = {"КП", "ОКП", "СП", "ОП", "ДЕТ", "ЭКР", "ГРАФ"}

def words(t): return len(re.findall(r"[А-Яа-яЁёA-Za-z0-9]+(?:-[А-Яа-яЁёA-Za-z0-9]+)*", t))
def ts(x): x = round(x); return f"{x//60}:{x%60:02d}"

text = SRC.read_text(encoding="utf-8")
summary, body, problems = [], [], []
places = {}
for sec in re.split(r"\n(?=## \d+\. )", text)[1:]:
    sec = re.split(r"\n---\n|\n## (?!\d+\. )", sec)[0]
    m = re.match(r"## (\d+)\. (.+)", sec); n, title = int(m.group(1)), m.group(2).strip()
    field = lambda name: (re.search(rf"^\*\*{re.escape(name)}:\*\* (.+)$", sec, re.M) or [None, ""])[1]
    lines = []
    for row in sec.splitlines():
        a = re.match(r"^(\d+)\. (.+)$", row); b = re.match(r"^\s+- (.+)$", row)
        if a: lines.append((int(a.group(1)), a.group(2).strip(), []))
        elif b and lines:
            p = [x.strip() for x in b.group(1).split(" · ")] if False else [x.strip() for x in re.split(r" ·(?: |$)", b.group(1))]
            lines[-1][2].append(p)
    cta = re.search(r"«(.+?)»\.?$", field("Призыв")) if field("Призыв") else None
    t, k, rows = 0.0, 0, []
    for num, txt, shots in lines:
        if not shots: problems.append(f"ролик {n}, строка {num}: нет кадра")
        dur = words(txt) / WPS + PAUSE
        part = dur / max(1, len(shots))
        for i, p in enumerate(shots):
            p = p + [""] * (5 - len(p))
            plan, loc, frame = p[0], p[1], p[2]
            scr, note = " · ".join(p[3:-1]) if len(p) > 5 else p[3], p[-1] if len(p) > 5 else p[4]
            if plan not in PLANS: problems.append(f"ролик {n}, строка {num}: план «{plan}»")
            if part > 5.0: problems.append(f"ролик {n}, строка {num}: кадр {part:.1f} с")
            if loc not in ("—", ""): places.setdefault(loc, set()).add(n)
            k += 1; a, b = t + i * part, t + (i + 1) * part
            rows.append(f"| {k} | {ts(a)}–{ts(b)} | **{plan}** | {loc} | {frame or 'говоришь в объектив'} | {f'{num}. {txt}' if i == 0 else '↳'} | {scr or ''} | {note} |")
        t += dur
    if cta:
        dur = words(cta.group(1)) / WPS + PAUSE; k += 1
        rows.append(f"| {k} | {ts(t)}–{ts(t+dur)} | **КП** | как в последнем кадре | говоришь в объектив | П. {cta.group(1)} |  | призыв; не влезает в минуту — дать текстом |")
        t += dur
    summary.append(f"| {n} | {title} | {words(lines[0][1])} | {k} | {ts(t)} |")
    body += [f"## {n}. {title}", "", f"**Зачем смотреть:** {field('Зачем смотреть')}  ",
             f"**Широко → узко:** {field('Широко → узко')}  ", f"**Длина:** ~{ts(t)} · **кадров:** {k}  ",
             f"**Главный текст на экране:** {field('Текст на экране')}  ", f"**Источник:** {field('Источник')}  ",
             f"**Нужно от тебя:** {field('Нужно от тебя')}", "",
             "| № | Время | План | Где | Кадр | Речь | На экране | Примечание |", "|---|---|---|---|---|---|---|---|", *rows, ""]
head = OUT.read_text(encoding="utf-8").split("<!-- GENERATED -->")[0]
pl = "\n".join(f"| {p} | {', '.join(str(x) for x in sorted(v))} |" for p, v in sorted(places.items()))
OUT.write_text(head + "<!-- GENERATED -->\n\n## Сводка\n\n| № | Ролик | Слов в хуке | Кадров | Длина с призывом |\n|---|---|---|---|---|\n"
    + "\n".join(summary) + "\n\n## Где снимать\n\n| Локация | Ролики |\n|---|---|\n" + pl + "\n\n" + "\n".join(body), encoding="utf-8")
print("\n".join(summary)); print("Проблемы:", problems or "нет")
