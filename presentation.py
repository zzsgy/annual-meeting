"""Versioned, validated scene design; coordinates use a 1920×1080 stage."""
from copy import deepcopy
import math
import re

SCENES = ("welcome", "signin", "draw", "honor", "wishes", "standby")
ANIMATIONS = ("rolling", "tunnel", "sphere", "wheel")
NAMES = dict(welcome="开场欢迎", signin="签到墙", draw="抽奖", honor="荣誉颁奖", wishes="祝福墙", standby="候场")


def defaults():
    scenes = {}
    for name in SCENES:
        scenes[name] = dict(background="", background_color="#a60820", background_fit="cover", overlay_opacity=.24,
            title_text="", subtitle_text="", brand_text="昱圭 · 年会盛典", footer_text="已签到 {count} 位伙伴",
            title_color="#ffe7a3", body_color="#fff0d2", title_size=88, body_size=28, name_size=28,
            qr_size=170, qr_mode="double" if name == "welcome" else "single", columns=6, per_page=12 if name == "signin" else 6,
            wall_mode="grid", shape_text="昱圭", shape_image="", motion_speed=1.0, wishes_overlay=True,
            visual_theme="auto", title_style="gilded", kicker_text="", kicker_visible=True,
            music_id="", music_volume=.55,
            elements=dict(brand=dict(x=5,y=4,w=90,h=5,visible=True),
                          title=dict(x=5,y=14,w=90,h=13,visible=True),
                          subtitle=dict(x=5,y=27,w=90,h=7,visible=True),
                          content=dict(x=6,y=36,w=88,h=49,visible=name != "welcome"),
                          qr=dict(x=74,y=38,w=21,h=42,visible=name in ("welcome","signin")),
                          footer=dict(x=5,y=92,w=90,h=4,visible=True)))
    scenes["welcome"]["elements"]["title"].update(x=7,y=26,w=61,h=22)
    scenes["welcome"]["elements"]["subtitle"].update(x=7,y=51,w=58,h=10)
    scenes["welcome"]["title_size"] = 112
    scenes["signin"]["elements"]["content"].update(x=5,y=34,w=66,h=53)
    scenes["signin"]["columns"] = 6
    scenes["honor"]["columns"] = 3
    scenes["standby"]["elements"]["content"]["visible"] = True
    return scenes


def merged(value):
    result = defaults()
    for scene in SCENES:
        incoming = (value or {}).get(scene, {})
        if isinstance(incoming, dict):
            for key in result[scene]:
                if key in incoming and key != "elements":
                    result[scene][key] = incoming[key]
            for key, item in incoming.get("elements", {}).items():
                if key in result[scene]["elements"] and isinstance(item, dict):
                    result[scene]["elements"][key].update(item)
    return result


def validate(scene, incoming, valid_asset, valid_music):
    if scene not in SCENES or not isinstance(incoming, dict):
        raise ValueError("展示页设置无效")
    base = defaults()[scene]
    result = deepcopy(base)
    for key in ("title_text", "subtitle_text", "brand_text", "footer_text", "shape_text", "kicker_text"):
        result[key] = str(incoming.get(key, base[key]))[:120 if key != "shape_text" else 12]
    for key in ("background", "shape_image"):
        value = str(incoming.get(key, ""))
        if value and not valid_asset(value):
            raise ValueError("背景或图案图片不存在，请重新上传")
        result[key] = value
    for key in ("title_color", "body_color", "background_color"):
        color = incoming.get(key, base[key])
        if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError("颜色格式无效")
        result[key] = color
    for key, low, high in (("title_size",20,180),("body_size",12,70),("name_size",14,64),("qr_size",70,400),
                           ("columns",2,10),("per_page",1,24),("overlay_opacity",0,.9),("motion_speed",.3,3),("music_volume",0,1)):
        try:
            number = float(incoming.get(key, base[key]))
            if not math.isfinite(number) or not low <= number <= high:
                raise ValueError()
            result[key] = int(number) if key in ("columns","per_page") else number
        except (ValueError, TypeError):
            raise ValueError("展示数值超出允许范围：" + key)
    for key, choices in (("wall_mode",("grid","text","heart","star","circle","custom","sphere","helix","carousel","cycle")),("qr_mode",("single","double")),("background_fit",("cover","contain")),("visual_theme",("auto","festival","ceremony","aurora","classic")),("title_style",("gilded","plain"))):
        value = incoming.get(key,base[key])
        if value not in choices:
            raise ValueError("展示选项无效："+key)
        result[key] = value
    result["wishes_overlay"] = bool(incoming.get("wishes_overlay",True))
    result["kicker_visible"] = bool(incoming.get("kicker_visible",True))
    music = str(incoming.get("music_id", ""))
    if music and not valid_music(music):
        raise ValueError("所选音乐不存在")
    result["music_id"] = music
    elements = incoming.get("elements", {})
    for key, element in base["elements"].items():
        value = elements.get(key, element)
        try:
            x,y,w,h = (float(value.get(k,element[k])) for k in ("x","y","w","h"))
            if not all(math.isfinite(v) for v in (x,y,w,h)) or not(0 <= x <= 98 and 0 <= y <= 98 and 2 <= w <= 100-x+1e-6 and 2 <= h <= 100-y+1e-6):
                raise ValueError()
        except (ValueError,TypeError,AttributeError):
            raise ValueError("元素需要放在画面内：" + key)
        result["elements"][key] = dict(x=x,y=y,w=w,h=h,visible=bool(value.get("visible",True)))
    return result
