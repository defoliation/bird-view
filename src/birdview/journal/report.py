"""Local, offline HTML and CSV views. Source footage never leaves the machine."""

import csv
import io
import json
import re
from datetime import datetime
from html import escape
from pathlib import Path

import av

from birdview.core.storage import atomic
from birdview.recognition.tracking import daily
from birdview.web.template import render_template


def as_csv(path, rows):
    f = io.StringIO(newline="")

    def cell(v):
        if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + v
        return v

    csv.writer(f).writerows([cell(v) for v in row] for row in rows)
    atomic(path, f.getvalue().encode("utf-8-sig"))


def stamp(t):
    return datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S")


def duration(seconds):
    if not seconds:
        return "仅一帧"
    tenths = round(seconds * 10)
    mins, rest = divmod(tenths, 600)
    return (str(mins) + " 分 " if mins else "") + f"{rest / 10:g} 秒"


def still(folder, sources, name, t):
    dest = folder / "画面" / f"{Path(name).stem}_{t:.2f}.jpg"
    if not dest.exists() and name in sources:
        with av.open(str(sources[name])) as src:
            src.seek(int(t * 1e6))
            for frame in src.decode(video=0):
                if frame.time is not None and frame.time >= t - 0.035:
                    buf = io.BytesIO()
                    frame.to_image().save(buf, "JPEG", quality=94)
                    atomic(dest, buf.getvalue())
                    break
    return "画面/" + dest.name if dest.exists() else ""


def focus_style(portrait):
    _t, x, y, width = portrait
    width = min(width, 648)
    # The frame is 800 x 450 in reference coordinates, the card is 3:2.
    left = max(0, min(800 - width, x - width / 2))
    top = max(0, min(450 - width / 1.5, y - width / 3))
    return (
        f"width:{80000 / width:.3f}%;left:{-left * 100 / width:.3f}%;top:{-top * 150 / width:.3f}%"
    )


def pictures(folder, profiles, sources, visits):
    from birdview.journal.illustrations import emblem

    for sub in ("画面", "插画"):
        (folder / sub).mkdir(exist_ok=True)
    for who, p in profiles.items():
        name = p["source"]
        t = p["portrait"][0]
        shot = still(folder, sources, name, t)
        if not shot:
            # A retained MP4 can still provide a reference if an original moved.
            preview = folder / "视频" / (Path(name).stem + ".mp4")
            if preview.exists():
                shot = still(folder, {name: preview}, name, t)
        if not shot:
            v = next(v for v in visits if v["id"] == who)
            shot = still(folder, sources, *v["photo"])
            _, _, (x, y, w, h), _ = max(v["views"], key=lambda frame: frame[3])
            p["portrait"] = [
                v["photo"][1],
                (x + w / 2) / 0.96,
                (y + h / 2) / 0.96,
                max(w * 1.35, h * 1.85),
            ]
            p["source"] = v["photo"][0]
        p["shot"] = shot
        p["focus"] = focus_style(p["portrait"])
        painted = f"插画/{who}.png"
        if (folder / painted).is_file():
            p["art"] = painted
            p["method"] = "水彩插画"
        else:
            p["art"] = f"插画/{who}.svg"
            p["method"] = "本机特征图"
            atomic(folder / p["art"], emblem(p))


def section_table(days, dates, profiles):
    table = '<div class="scroll"><table><thead><tr><th>日期</th><th>个体档案数</th>'
    rows = [["日期", "个体档案数"]]
    for who, p in profiles.items():
        label = escape(p["name"])
        table += f'<th><a href="#{who}">{label}</a></th>'
        rows[0].extend([p["name"] + " 次数", p["name"] + " 秒数"])
    table += "</tr></thead><tbody>"
    for date in sorted(set(days) | dates, reverse=True):
        unique = sum(bool(n or seconds) for n, seconds in days[date].values())
        row = [date, unique]
        table += f"<tr><td>{date}</td><td><strong>{unique}</strong></td>"
        for who in profiles:
            count, seconds = days[date][who]
            row.extend([count, round(seconds, 1)])
            cell = f"{count} 次 · {duration(seconds)}" if count or seconds else "—"
            table += f"<td>{cell}</td>"
        rows.append(row)
        table += "</tr>"
    return table + "</tbody></table></div>", rows


def report(profiles, visits, sources, dates, videos, folder, trash=None):
    folder.mkdir(exist_ok=True, parents=True)
    pictures(folder, profiles, sources, visits)
    today = datetime.now().date().isoformat()
    dates = dates | {today}
    now = stamp(datetime.now().timestamp())
    long = [v for v in visits if v["long"]]
    full, all_rows = section_table(daily(visits), dates, profiles)
    stay_profiles = {k: p for k, p in profiles.items() if p["summary"]["long"] > 0}
    stays, stay_rows = section_table(daily(long), dates, stay_profiles)
    details = [
        [
            "记录编号",
            "个体编号",
            "昵称",
            "首次可见",
            "最后可见",
            "累计秒数",
            "超过5秒",
            "说明",
            "代表帧录像",
            "片内秒数",
            "源文件",
            "计时区间",
        ]
    ]
    detail_html = ""
    for v in reversed(visits):
        who = v["id"]
        nickname = profiles[who]["name"]
        sec = sum(b - a for a, b in v["spans"])
        name, t = v["photo"]
        photo = still(folder, sources, name, t)
        if photo:
            for entry in videos:
                if entry["name"] == name:
                    for mark in entry["birds"]:
                        if mark["key"] == v["key"] and not mark["long"]:
                            mark["shot"] = photo
        link = f'<a href="{photo}">查看实拍</a>' if photo else "无代表帧"
        intervals = " / ".join(stamp(a) + " — " + stamp(b) for a, b in v["spans"])
        names = " / ".join(v["sources"])
        a, b = stamp(v["start"]), stamp(v["end"])
        details.append(
            [
                v["key"],
                who,
                nickname,
                a,
                b,
                round(sec, 1),
                "是" if v["long"] else "否",
                v["reason"],
                name,
                t,
                names,
                intervals,
            ]
        )
        group = "stay" if v["long"] else "brief"
        detail_html += f'''<details class="{group}"><summary>{a}　<strong>{escape(nickname)}</strong>　{duration(sec)}　{escape(v["reason"])}</summary>
<p><a href="#{who}">个体档案</a> · {link}　{escape(name)} · {t:g} 秒</p><small>计时区间　{intervals}</small>
<small>源文件　{escape(names)}</small><small>记录编号　{v["key"]}</small></details>'''
    public = {}
    overview = [
        [
            "个体编号",
            "昵称",
            "外观或鸟种",
            "身份",
            "首次出现",
            "末次出现",
            "出现天数",
            "出现次数",
            "超过5秒次数",
            "可见秒数",
            "时长中位数(秒)",
            "出现规律",
            "关联视频",
            "GPT候选",
            "学名",
            "鸟种置信度",
            "可见依据",
            "易混淆种",
            "模型",
            "识别时间",
            "参考帧数",
        ]
    ]
    for who, p in profiles.items():
        summary = p["summary"]
        species = p.get("species", {})
        a, b = stamp(summary["first"]), stamp(summary["last"])
        overview.append(
            [
                who,
                p["name"],
                p["kind"],
                "暂定" if p["tentative"] else "参考",
                a,
                b,
                summary["days"],
                summary["total"],
                summary["long"],
                summary["seconds"],
                summary["median"],
                summary["pattern"],
                " / ".join(summary["sources"]),
                *(
                    species.get(k, "")
                    for k in (
                        "chinese",
                        "scientific",
                        "confidence",
                        "evidence",
                        "alternative",
                        "model",
                        "at",
                    )
                ),
                len(species.get("samples", [])),
            ]
        )
        public[who] = {
            k: p[k] for k in ("name", "kind", "tentative", "note", "art", "shot", "focus", "method")
        }
        if species:
            public[who]["species"] = {
                k: species[k]
                for k in (
                    "chinese",
                    "scientific",
                    "confidence",
                    "evidence",
                    "alternative",
                    "model",
                    "at",
                )
            }
            public[who]["species"]["frames"] = len(species["samples"])
        else:
            public[who]["species_status"] = p.get("species_status", "待识别")
        public[who].update(
            first=a,
            last=b,
            **{
                k: summary[k]
                for k in ("total", "long", "days", "hours", "pattern", "seconds", "byDay", "median")
            },
        )

    def data(value):
        return json.dumps(value, ensure_ascii=False).replace("<", r"\u003c")

    page = render_template()
    slots = {
        "<!--UPDATED-->": now,
        "<!--DAYS-->": full,
        "<!--STAYS-->": stays,
        "<!--DETAILS-->": detail_html,
        "/*DATA*/": data(videos),
        "/*PROFILES*/": data(public),
        "/*TRASH*/": data(trash or {"revision": 0, "items": {}}),
    }
    page = re.sub("|".join(map(re.escape, slots)), lambda m: slots[m.group()], page)
    atomic(folder / "个体档案.json", json.dumps(profiles, ensure_ascii=False, indent=2))
    for name, rows in [
        ("每日统计.csv", stay_rows),
        ("全部出现.csv", all_rows),
        ("来访明细.csv", details),
        ("档案总览.csv", overview),
    ]:
        as_csv(folder / name, rows)
    atomic(folder / "来访记录.html", page)
