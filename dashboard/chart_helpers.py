"""
دوال مساعدة مستقلة عن قاعدة البيانات تحوّل أعداداً حقيقية قادمة من الاستعلامات
إلى نسب وهندسة رسوم SVG. لا تقرأ قاعدة بيانات ولا تُنشئ أرقاماً: إن كانت الأعداد صفراً
تعيد "لا بيانات" (None أو قائمة فارغة أو has_data=False) ليعرض القالب حالة فارغة.
"""

from django.utils.translation import gettext_lazy as _

# ألوان العرض فقط (لا علاقة لها بالبيانات)
PALETTE = ["var(--seg-1)", "var(--seg-2)", "var(--seg-3)", "var(--seg-4)", "var(--seg-5)", "var(--seg-6)"]


def pct_change(current, previous):
    """نسبة التغير بين فترتين. بلا فترة سابقة (صفر) لا توجد نسبة مشروعة فتعاد None."""
    if not previous:
        return None
    rounded = round((current - previous) * 100 / previous)
    direction = "up" if rounded > 0 else "down" if rounded < 0 else "flat"
    return {"value": abs(rounded), "direction": direction}


def completion_rate(completed, total):
    """نسبة مئوية صحيحة؛ 0 إن كان الإجمالي صفراً."""
    return round(completed * 100 / total) if total else 0


def gender_split(male, female):
    """توزيع الجنس؛ None إن لم يوجد أي مريض."""
    total = male + female
    if total <= 0:
        return None
    male_pct = round(male * 100 / total)
    return {"male": male, "female": female, "total": total, "male_pct": male_pct, "female_pct": 100 - male_pct}


def build_donut_segments(labelled_counts, max_segments=5, other_label=_("أخرى")):
    """
    labelled_counts: قائمة (تسمية، عدد) مرتبة تنازلياً. تعيد مقاطع لحلقة SVG بطول مسار 100
    (stroke-dasharray = pct 100، stroke-dashoffset = -offset). قائمة فارغة إن كان المجموع صفراً.
    """
    items = [(label, count) for label, count in labelled_counts if count > 0]
    total = sum(count for _, count in items)
    if total == 0:
        return []
    head, tail = items[:max_segments], items[max_segments:]
    if tail:
        head.append((other_label, sum(count for _, count in tail)))
    segments, cumulative = [], 0.0
    for index, (label, count) in enumerate(head):
        pct = count * 100 / total
        segments.append(
            {
                "label": label,
                "count": count,
                "pct": round(pct, 2),
                "pct_label": round(pct),
                "offset": round(cumulative, 2),
                "color": PALETTE[index % len(PALETTE)],
            }
        )
        cumulative += pct
    return segments


def _catmull_rom_path(points):
    """Convert ordered chart points to a smooth cubic Bezier SVG path."""
    if not points:
        return ""
    if len(points) == 1:
        point = points[0]
        return f"M {point['x']},{point['y']}"

    def fmt(value):
        return str(round(value, 2))

    commands = [f"M {fmt(points[0]['x'])},{fmt(points[0]['y'])}"]
    for index in range(len(points) - 1):
        previous = points[index - 1] if index > 0 else points[index]
        current = points[index]
        following = points[index + 1]
        after = points[index + 2] if index + 2 < len(points) else following
        control_one_x = current["x"] + (following["x"] - previous["x"]) / 6
        control_one_y = current["y"] + (following["y"] - previous["y"]) / 6
        control_two_x = following["x"] - (after["x"] - current["x"]) / 6
        control_two_y = following["y"] - (after["y"] - current["y"]) / 6
        commands.append(
            "C "
            + f"{fmt(control_one_x)},{fmt(control_one_y)} "
            + f"{fmt(control_two_x)},{fmt(control_two_y)} "
            + f"{fmt(following['x'])},{fmt(following['y'])}"
        )
    return " ".join(commands)


def build_line_series(points, width=300, height=110, pad=14):
    """
    points: قائمة (تسمية، عدد) بترتيب زمني. تعيد إحداثيات الخط والمساحة القديمة
    بالإضافة إلى مساري SVG منحنيين Catmull-Rom → Bezier. المفاتيح القديمة ثابتة.
    has_data=False إن كانت كل الأعداد صفراً.
    """
    counts = [count for _, count in points]
    total = sum(counts)
    max_n = max(counts) if counts else 0
    n = len(points)
    out = []
    for index, (label, count) in enumerate(points):
        x = pad + (index * (width - 2 * pad) / (n - 1) if n > 1 else (width - 2 * pad) / 2)
        y = height - pad - (count / max_n * (height - 2 * pad) if max_n else 0)
        out.append({
            "label": label, "count": count, "x": round(x, 1), "y": round(y, 1),
            "x_pct": round(x * 100 / width, 2), "y_pct": round(y * 100 / height, 2),
        })
    line = " ".join(str(p["x"]) + "," + str(p["y"]) for p in out)
    area = (line + " " + str(out[-1]["x"]) + "," + str(height - pad) + " " + str(out[0]["x"]) + "," + str(height - pad)) if out else ""
    path = _catmull_rom_path(out)
    if out:
        area_path = (
            f"M {out[0]['x']},{height - pad} L {out[0]['x']},{out[0]['y']} "
            + path[ len(f"M {out[0]['x']},{out[0]['y']}"): ]
            + f" L {out[-1]['x']},{height - pad} Z"
        )
    else:
        area_path = ""
    return {
        "points": out, "line": line, "area": area, "path": path,
        "area_path": area_path, "max": max_n, "total": total,
        "has_data": total > 0, "width": width, "height": height,
        "baseline": height - pad,
        "mid": round((pad + height - pad) / 2, 1),
    }
