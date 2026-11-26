#!/usr/bin/env python3
"""src/template.html -> two pages in dist/:

urtv.html           stand-alone: fonts and the bundled photos inlined, works offline from a double-click.
tv.html             for the Android app: same page, but fonts and bundled photos are URLs the app serves from
                    its own assets (PhotoCache.java). 2.2 MB less to parse, so the screensaver starts faster.
"""
import base64
import json
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FONTS = {
    "__F_LIGHT__": "Thmanyah-Light.woff2",
    "__F_REGULAR__": "Thmanyah-Regular.woff2",
    "__F_MEDIUM__": "Thmanyah-Medium.woff2",
    "__F_DISPLAY__": "ThmanyahDisplay-Bold.woff2",
}
# tv.html points here for fonts and bundled photos; the app answers from its assets, a browser from GitHub.
REPO = "https://raw.githubusercontent.com/abuaamna/sDTV/sudan/"


BASMALA = "بسم الله الرحمن الرحيم"   # compared without harakat: the API orders them its own way


def plain(s):
    return re.sub("[\u064B-\u065F\u0670]", "", s)


def verses_for_screen():
    """assets/shared/verses.json as fetched from the Quran API (.github/tools/fetch_verses.py), made fit for the font:
    the pause marks and ۞ are left out (Thmanyah has no glyph for them); letters and harakat stay as fetched.
    The API puts the basmala in front of the first verse of a surah; it is not part of that verse, so it goes
    (Al-Fatiha's first verse is the basmala itself). Surah names are shown plain, without harakat."""
    path = ROOT / "assets/shared/verses.json"
    if not path.is_file():
        return []
    out = []
    for v in json.loads(path.read_text(encoding="utf-8")):
        text = " ".join(re.sub("[\u06D6-\u06DE\u06E9]", "", v["text"]).split())   # pause marks, ۞ and ۩
        words = text.split()
        if v["ayah"] == 1 and not v["ref"].startswith("1:") and plain(" ".join(words[:4])) == BASMALA:
            text = " ".join(words[4:])
        # NFC first: the API writes آ as ا + madda, which stripping the harakat would turn into ا (ال عمران)
        name = re.sub("[\u064B-\u065F\u0670\u06D6-\u06ED]", "", unicodedata.normalize("NFC", v["surah"]))
        name = name.replace("\u0671", "ا")   # ٱ: no glyph in Thmanyah
        out.append({"text": text, "surah": name, "ayah": v["ayah"]})
    return out


HADITH_MAX_WORDS = 70   # a longer hadith does not fit the card beside the clock; it stays in the data
ISNAD_MAX_WORDS = 35    # nor is one shown whose chain of narrators runs longer (.github/tools/verify_hadith.py)
HARAKAT = "[\u064B-\u0652\u0670]*"
SAW = re.compile(r"\s+".join(HARAKAT.join(w) + HARAKAT for w in "صلى الله عليه وسلم".split()))


def narration_parts(text):
    """A full narration as the book has it -> [["n", narration], ["q", the Prophet's words], ...].

    The books put his words between straight quotes; everything else (the isnad, who asked what, the compiler's
    note) is narration. Only typography changes: direction marks and the tatweel used as a dash go, «صلى الله
    عليه وسلم» becomes ﷺ, {verse} becomes ﴿verse﴾, and no space before a comma or full stop."""
    t = re.sub("[\u200e\u200f]", "", text)
    t = re.sub(r"\s+ـ\s+", " ", t)
    t = SAW.sub("ﷺ", t).replace("{", "﴿").replace("}", "﴾")
    t = re.sub(r"\s+([،,.:؛])", r"\1", t)
    parts = []
    for i, piece in enumerate(t.split('"')):
        piece = " ".join(piece.split()).strip(" .")
        if piece and piece not in ".،:":
            parts.append(["q" if i % 2 else "n", piece])
    return parts


LINK = re.compile(r"(?:^|(?<=[\s،,:]))(?:عن|سمعت|سمع|سمعا|حدثني|حدثنا|أخبرني|أخبرنا|أن|أنه|إن|يحدث|(?<=قال )قال)(?=[\s،,:])")
TRAIL = re.compile(r"(?:[\s،,:.]|\b(?:قال|قالت|يقول|سمعت|سمع|عن|أن|أنه|إن|أخبره|حدثه|لي|لنا)\b)+$")
SECOND_CHAIN = re.compile(r"ﷺ\s*\.\s*و?(?:عن|حدثنا|حدثني)\s")
NOT_A_NAME = {"أبيه", "أبيها", "جده", "أذناى", "أذناي", "أذني", "رجل", "رجلا"}
NOTE = re.compile(r"قال أبو عيسى|وفي الباب|حدثنا|حدثني|أخبرنا|وفي رواية|وفي حديث|وبهذا الإسناد|وزاد|نحوه|قال أبو داود|قال أبو معاوية")
PROPHET = re.compile(r"رسول الله|النبي")


def bare_map(text):
    """text without harakat, and for each of its characters the index in text (to cut the original there)."""
    keep = [(c, i) for i, c in enumerate(text) if not re.match(HARAKAT[:-1], c)]
    return "".join(c for c, _ in keep), [i for _, i in keep] + [len(text)]


def simple_parts(parts):
    """The «Riyad as-Salihin» form: from the companion who narrated it, «عن أبي هريرة …», then the hadith as the book
    has it. The narrators before the companion, and the compiler's notes after the Prophet's last words, go."""
    if not parts or parts[0][0] != "n":
        return parts
    head = parts[0][1]
    bare, at = bare_map(head)
    second = list(SECOND_CHAIN.finditer(bare))   # «… عن النبي ﷺ. وحدثنا …»: the book gives a second chain, use it
    if second:
        head = head[at[second[-1].end()]:]
        bare, at = bare_map(head)
    m = PROPHET.search(bare)
    if not m:
        return None
    pre = TRAIL.sub("", bare[:m.start()].rstrip())
    links = list(LINK.finditer(pre))
    if not links:
        return None
    pick = -1   # «عن أبيه», «عن جده», «سمعت أذناي», «قال رجل»: start a narrator earlier until it says who
    while pre[links[pick].end():].strip(" ،,:").split(" ")[0].strip("،,") in NOT_A_NAME and len(links) > -pick:
        pick -= 1
    start = links[pick].end()
    while start < len(bare) and bare[start] in " ،,:":
        start += 1
    rest = head[at[start]:].strip()
    rest = re.sub("^" + HARAKAT.join("أبا") + "|^" + HARAKAT.join("أبو"), "أبي", rest)   # after «عن»: أبي هريرة
    rest = re.sub(r"\s" + HARAKAT.join("أخبره") + HARAKAT + "(?:" + HARAKAT.join("ما") + "|م)?" + HARAKAT + r"(?=\s)", "", rest)   # «… أخبره أن …»
    rest = re.sub("^([^\\s،,]{3,}?)" + "ا" + "[\u064B\u064E]*" + r"(?=[\s،,])", r"\1", rest)   # «سمعت أنسا» -> «عن أنس»
    out = [["n", "عن " + rest]]
    for k, t in parts[1:]:   # stop at the compiler's notes or a further chain between his words
        if k == "n" and NOTE.search(re.sub(HARAKAT, "", t)):
            break
        out.append([k, t])
    while out and out[-1][0] == "n":
        out.pop()
    return out


WEAK = re.compile(r"da.?if|weak|munkar|mawdu|fabricat|shadh|mudtarib", re.I)   # as .github/tools/verify_hadith.py
GRADE_AR = {"sahih": "صحيح", "hasan": "حسن", "hasan sahih": "حسن صحيح", "sahih lighairihi": "صحيح لغيره",
            "hasan lighairihi": "حسن لغيره"}


def scholars(grades):
    """The four Sunan: Al-Albani's grade decides when the scholars differ; with no Al-Albani, all of them."""
    albani = [g for g in grades or [] if "albani" in g.get("name", "").lower()]
    return albani or grades or []


def weak_by_scholars(grades):
    return any(WEAK.search(g.get("grade", "")) for g in scholars(grades))


def albani_grade(grades):
    for g in grades or []:
        if "albani" in g.get("name", "").lower():
            ar = GRADE_AR.get(re.sub(r"[^a-z ]", "", g.get("grade", "").lower()).strip())
            return f"{ar} عند الألباني" if ar else ""
    return ""


def tirmidhi_grade(text):
    bare = re.sub(HARAKAT, "", text)
    if "قال أبو عيسى" not in bare:
        return ""
    g = re.search("حسن صحيح|صحيح حسن|حسن غريب|صحيح غريب|حسن|صحيح", bare[bare.index("قال أبو عيسى"):])
    return g.group(0) if g else ""


def weak_in_tirmidhi(text):
    """al-Tirmidhi grades each hadith after it («قال أبو عيسى …»). Not shown: one he grades only غريب or ضعيف,
    or says is more correctly a companion's own words (موقوف, «ولم يرفعه»)."""
    bare = re.sub(HARAKAT, "", text)
    if "قال أبو عيسى" not in bare:
        return False
    note = bare[bare.index("قال أبو عيسى"):]
    return not re.search("حديث حسن|حديث صحيح|حسن صحيح", note) or "ولم يرفعه" in bare or "موقوفا" in bare


def hadith_for_screen():
    """assets/shared/hadith.json -> each hadith from its companion on (simple_parts) if it fits the card, with the
    book, its number and a grade: al-Tirmidhi's own, or for the other Sunan Al-Albani's. One a scholar grades weak
    (or al-Tirmidhi does not grade حسن or صحيح) is not shown."""
    digits = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
    out = []
    for h in json.loads((ROOT / "assets/shared/hadith.json").read_text(encoding="utf-8")):
        full = h.get("full")
        if not (h.get("found") and full):
            continue
        whole = narration_parts(full["text"])
        if whole and whole[0][0] == "n" and len(whole[0][1].split()) > ISNAD_MAX_WORDS:
            continue
        parts = simple_parts(whole)
        if not parts:
            continue
        words = sum(len(p[1].split()) for p in parts)
        if weak_in_tirmidhi(full["text"]) or weak_by_scholars(full.get("grades")):
            continue
        if any(k == "q" for k, _ in parts) and words <= HADITH_MAX_WORDS:
            grade = tirmidhi_grade(full["text"]) or albani_grade(full.get("grades"))
            source = f"{full['book']} · {str(full['number']).translate(digits)}" + (f" · {grade}" if grade else "")
            out.append({"parts": parts, "source": source})
    return out


def data_uri(path, mime):
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


# tv.html must also run in old TV WebViews that cannot be updated (seen: WebView 66 on an Android 9 set, locked
# to the maker's key). Chrome 66 lacks ?. ?? and class fields (JS), and clamp() min() max(), inset and flex gap
# (CSS). template.html is written without that syntax (checked below); the CSS gets fallbacks the old engine
# reads and a new one overrides; Array flat/flatMap are polyfilled.
LEGACY_SYNTAX = re.compile(r"\?\.(?!\d)|\?\?|^\s*(static\s+)?#[A-Za-z_]\w*\s*[=;(]", re.M)
POLYFILLS = """if(!Array.prototype.flat){Object.defineProperty(Array.prototype,'flat',{configurable:true,writable:true,value:function(d){d=d===undefined?1:Math.floor(d);return d<1?Array.prototype.slice.call(this):Array.prototype.reduce.call(this,function(a,v){return a.concat(Array.isArray(v)?v.flat(d-1):v)},[])}})}
if(!Array.prototype.flatMap){Object.defineProperty(Array.prototype,'flatMap',{configurable:true,writable:true,value:function(f,t){return Array.prototype.map.call(this,f,t).flat()}})}
(function(){var d=document.createElement('div');d.style.cssText='display:flex;flex-direction:column;row-gap:1px;position:absolute';d.appendChild(document.createElement('div'));d.appendChild(document.createElement('div'));document.documentElement.appendChild(d);if(d.scrollHeight!==1)document.documentElement.classList.add('nogap');d.remove()})();
"""


def _split_args(s):
    """'12px,min(17vw,31vh),345px' -> top-level comma parts"""
    out, depth, cur = [], 0, ""
    for ch in s:
        if ch == "," and depth == 0:
            out.append(cur.strip()); cur = ""
            continue
        depth += ch == "("
        depth -= ch == ")"
        cur += ch
    return out + [cur.strip()]


def _plain_value(v):
    """clamp(a,b,c) -> b; min()/max() -> the viewport-relative argument, else the first. Nested ones too."""
    m = re.search(r"\b(clamp|min|max)\(", v)
    if not m:
        return v
    start, depth, i = m.end(), 1, m.end()
    while depth:
        depth += {"(": 1, ")": -1}.get(v[i], 0)
        i += 1
    args = _split_args(v[start:i - 1])
    pick = args[1] if m.group(1) == "clamp" else next((a for a in args if re.search(r"v[wh]\b", a)), args[0])
    return _plain_value(v[:m.start()] + _plain_value(pick) + v[i:])


def legacy_css(css):
    def decl(m):
        prop, val = m.group(1), m.group(2)
        if prop == "inset":
            return "".join(f"{side}:{val};" for side in ("top", "right", "bottom", "left")) + m.group(0)
        if re.search(r"\b(clamp|min|max)\(", val):
            return f"{prop}:{_plain_value(val)};" + m.group(0)
        return m.group(0)
    css = re.sub(r"(?<![\w-])([a-z-]+):([^;{}]+?)(?:;|(?=\}))", decl, css)
    # flex gap: margins on .nogap pages (the script above tells), on the side that faces the previous item in RTL
    extra = []
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if not re.search(r"display:\s*(inline-)?flex", body):
            continue
        gap = re.search(r"(?<![\w-])gap:\s*([^;]+)", body)
        if not gap or gap.group(1).strip() == "0":
            continue
        side = "margin-top" if re.search(r"flex-direction:\s*column\b", body) else "margin-right"
        for s in sel.split(","):
            s = s.strip()
            if s and not s.startswith("@"):
                extra.append(f".nogap {s}>*+*{{{side}:{gap.group(1).strip()}}}")
    # an old engine spreads letter-spaced Arabic apart and breaks the joins; a new one ignores it for Arabic
    extra.append(".nogap *{letter-spacing:normal!important}")
    return css + "\n  " + "\n  ".join(extra) + "\n"


def legacy_page(page):
    style = re.search(r"<style>(.*?)</style>", page, re.S)
    page = page[:style.start(1)] + legacy_css(style.group(1)) + page[style.end(1):]
    script = re.search(r"<script>(.*?)</script>", page, re.S)
    js = script.group(1)
    for m in LEGACY_SYNTAX.finditer(js):
        line = js.count("\n", 0, m.start()) + 1
        if not js.splitlines()[line - 1].lstrip().startswith("//"):
            raise SystemExit(f"src/template.html script line {line}: {m.group(0)!r} breaks old TV WebViews (Chrome 66)")
    return page[:script.start(1)] + "\n" + POLYFILLS + js + page[script.end(1):]


def main():
    html = (ROOT / "src/template.html").read_text(encoding="utf-8")
    # 2 KB, so inlined in both pages
    html = html.replace("__F_MARKS__", data_uri(ROOT / "assets/fonts/NotoNaskhArabic-Marks.woff2", "font/woff2"))
    teams = json.loads((ROOT / "assets/shared/teams-ar.json").read_text(encoding="utf-8"))
    html = html.replace("__TEAMS_AR__", json.dumps(teams, ensure_ascii=False))
    html = html.replace("__VERSES__", json.dumps(verses_for_screen(), ensure_ascii=False))
    html = html.replace("__HADITH__", json.dumps(hadith_for_screen(), ensure_ascii=False))   # checked by CI

    bg_dir = ROOT / "assets/backgrounds"
    bgs = json.loads((bg_dir / "backgrounds.json").read_text(encoding="utf-8"))
    for name, inline in (("urtv.html", True), ("tv.html", False)):
        page = html
        for token, font in FONTS.items():
            page = page.replace(token, data_uri(ROOT / "assets/fonts" / font, "font/woff2") if inline
                                else REPO + "assets/fonts/" + font)
        entries = []
        for bg in bgs:
            u = data_uri(bg_dir / bg["file"], "image/jpeg") if inline else REPO + "assets/backgrounds/" + bg["file"]
            entries.append(f'  {{u:"{u}", c:{json.dumps(bg["credit"], ensure_ascii=False)}, d:{bg["brightness"]}}}')
        page = page.replace("__BG_SET__", ",\n".join(entries))
        if not inline:
            page = legacy_page(page)
        out = ROOT / "dist" / name
        out.parent.mkdir(exist_ok=True)
        out.write_text(page, encoding="utf-8")
        print(f"wrote {out.relative_to(ROOT)} ({out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
