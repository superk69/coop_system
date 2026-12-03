THAI_MONTHS = ["มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน",
               "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"]
THAI_WEEKDAYS = ["จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์", "อาทิตย์"]


def thai_date(d, weekday=True):
    """e.g. 'วันพุธที่ 14 มกราคม 2570'"""
    text = f"{d.day} {THAI_MONTHS[d.month - 1]} {d.year + 543}"
    return f"วัน{THAI_WEEKDAYS[d.weekday()]}ที่ {text}" if weekday else text
