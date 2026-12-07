"""Build index.html: inline every image from src/assets as an optimized WebP data URI.

    python src/build.py

Run from the project root. Edit src/template.html, never index.html.
"""
import base64
import io
import math
import os
import re
import shutil
import sys

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
ASSETS = os.path.join(SRC, "assets")

# token -> (source file, max width, webp quality)
SPEC = {
    "hero":     ("inv_img1.jpg",            1800, 76),
    "heroM":    ("inv_img1m.jpg",            900, 74),
    "care1":    ("inv_img2.jpg",             640, 80),
    "care2":    ("inv_img3.jpg",             640, 80),
    "care3":    ("inv_img4.jpg",             640, 80),
    "hands":    ("inv_img8.jpg",             900, 76),
    "g1":       ("img6_gallery1_pmax2.jpg",  780, 78),
    "g2":       ("img7_gallery2_pmax2.jpg",  780, 78),
    "g3":       ("img8_gallery32_pmax2.jpg", 780, 78),
    "g4":       ("img9_gallery4_pmax2.jpg",  780, 78),
    "g5":       ("img10_gallery5_pmax2.jpg", 780, 78),
    "logo":     ("logo.jpg",                 440, 90),
    "logoW":    ("inv_img10.png",            300, 92),
    "jcaho":    ("jcaho.webp",               180, 92),
    "legitscript": ("legitscript.png",       220, 92),
}

# Insurance carriers named in the page copy, in display order.
# Drop a logo into src/assets/carriers/<file>; a missing file falls back to a
# text chip so the row never renders a gap.
CARRIERS = [
    ("Anthem",   "Anthem.png"),
    ("Aetna",    "Aetna.png"),
    ("BCBS",     "BCBS.png"),
    ("Carelon",  "carelon behavioral health logo.png"),
    ("Cigna",    "cigna.png"),
    ("Magellan", "magellan health.png"),
    ("Surest",   "surest.png"),
    ("UHC",      "uhc.png"),
    ("UMR",      "umr-insurance-logo.png"),
]
CARRIER_DIR = os.path.join(ASSETS, "carriers")

# These lockups range from ~1.7:1 (Cigna, stacked) to ~5.2:1 (Aetna, wordmark).
# Sizing them all to one height makes the square marks look tiny next to the
# wide ones, so height is set to hold roughly constant optical AREA instead:
# area = aspect x height^2, so height = K / sqrt(aspect). K is tuned so a
# typical 4:1 wordmark lands at 30px.
LOGO_K = 60.0
LOGO_MIN, LOGO_MAX = 24, 42


def logo_height(width, height):
    aspect = width / float(height)
    return int(max(LOGO_MIN, min(LOGO_MAX, round(LOGO_K / math.sqrt(aspect)))))


def encode_logo(filename, display_height, quality=88):
    """Encode at ~2.6x the display height so it stays crisp on retina."""
    im = Image.open(os.path.join(CARRIER_DIR, filename))
    if im.mode != "RGBA":
        im = im.convert("RGBA")          # keeps transparency; these sit on white
    target_h = min(im.height, int(display_height * 2.6))
    if target_h < im.height:
        im = im.resize((max(1, round(im.width * target_h / im.height)), target_h),
                       Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=quality, method=6)
    raw = buf.getvalue()
    return "data:image/webp;base64," + base64.b64encode(raw).decode(), len(raw), im.size


_ins_logos = {}


def ins_logo(filename):
    """The insurance page's plan logo for the hero card plate: trimmed to its
    ink, sized for roughly constant optical area like the carrier row, but
    larger. Returns (data URI, display height)."""
    if filename not in _ins_logos:
        im = Image.open(os.path.join(CARRIER_DIR, filename)).convert("RGBA")
        im = im.crop(im.getbbox())
        h = int(max(34, min(64, round(95 / math.sqrt(im.width / float(im.height))))))
        target_h = min(im.height, int(h * 2.6))
        if target_h < im.height:
            im = im.resize((max(1, round(im.width * target_h / im.height)), target_h),
                           Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "WEBP", quality=88, method=6)
        _ins_logos[filename] = ("data:image/webp;base64," +
                                base64.b64encode(buf.getvalue()).decode(), h)
    return _ins_logos[filename]


def carrier_strip():
    """Render the carrier row: logos where we have them, text chips where we don't."""
    cells, found, total = [], 0, 0
    for name, filename in CARRIERS:
        path = os.path.join(CARRIER_DIR, filename)
        if not os.path.exists(path):
            cells.append('<span class="carrier carrier--text">%s</span>' % name)
            continue
        with Image.open(path) as probe:
            h = logo_height(probe.width, probe.height)
        uri, size, dims = encode_logo(filename, h)
        total += size
        found += 1
        print("  %-9s %-34s %dpx tall  %5.1f KB" % (name, filename, h, size / 1024))
        cells.append(
            '<span class="carrier"><img src="%s" alt="%s" style="--h:%dpx" loading="lazy"></span>'
            % (uri, name, h)
        )
    cells.append(
        '<button type="button" class="carrier carrier--more" id="morePlans" '
        'aria-haspopup="dialog">+ More</button>')
    print("carriers %d of %d logos, %.1f KB raw" % (found, len(CARRIERS), total / 1024))
    missing = [f for _, f in CARRIERS if not os.path.exists(os.path.join(CARRIER_DIR, f))]
    if missing:
        print("         missing: %s" % ", ".join(missing))
    return "\n      ".join(cells)


def encode(filename, width, quality):
    im = Image.open(os.path.join(ASSETS, filename))
    if im.mode == "P":
        im = im.convert("RGBA")
    if im.mode not in ("RGB", "RGBA"):
        im = im.convert("RGBA")
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=quality, method=6)
    raw = buf.getvalue()
    return "data:image/webp;base64," + base64.b64encode(raw).decode(), len(raw)


# --------------------------------------------------------------------------
# Landing page variants. One template, four pages.
# --------------------------------------------------------------------------
CTM_FRT = "FRT472ABB2C5B9B141AA1D47C9406B9291393156F273CE48E0DCD60EFC245C42561"
CTM_KEY = "ZGqlN1PcmOHHscx_x5U8kGU8ZJmZfN5str-gtzy1VcqnE0O6"
GTM_ID = "GTM-PHZHNGJ6"
# CallTrackingMetrics tracking script (account 374183). Production only —
# preview builds must not swap numbers or open CTM sessions.
CTM_TAG = ('<script async src="//374183.tctm.co/t.js" '
           'referrerpolicy="no-referrer-when-downgrade"></script>')
LEGITSCRIPT_URL = "https://static.legitscript.com/seals/25550278.png"
SITE_HOST = "help.invigoratebh.com"

VARIANTS = [
    {
        # Homepage: same page as /lpc/, but indexable and canonical to the root.
        "id": "home", "slug": "home", "label": "home", "path": "",
        "phone": "8888912240", "dyn": "none", "noindex": False, "design": "c",
        "canonical": "https://%s/" % SITE_HOST,
        "title": "Invigorate Behavioral Health",
        "desc": "Dual-diagnosis addiction treatment with same-day admissions. "
                "Detox, residential and outpatient care. Call (888) 891-2240.",
    },
    {
        "id": "lpc", "slug": "lpc", "label": "lpc",
        "phone": "8888912240", "dyn": "none", "design": "c",
        "title": "Invigorate Behavioral Health",
        "desc": "Dual-diagnosis addiction treatment with same-day admissions. "
                "Detox, residential and outpatient care. Call (888) 891-2240.",
    },
    {
        "id": "lpc-dli", "slug": "lpc-dli", "label": "lpc-dli",
        "phone": "8888912240", "dyn": "dli", "design": "c",
        "title": "Invigorate Behavioral Health",
        "desc": "Dual-diagnosis addiction treatment with same-day admissions, "
                "wherever you are. Call (888) 891-2240.",
    },
    {
        "id": "lpc-dki", "slug": "lpc-dki", "label": "lpc-dki",
        "phone": "8888912240", "dyn": "dki", "design": "c",
        "title": "Invigorate Behavioral Health",
        "desc": "Dual-diagnosis addiction treatment with same-day admissions. "
                "Detox, residential and outpatient care. Call (888) 891-2240.",
    },
    {
        "id": "bing-lpc", "slug": "bing-lpc", "label": "bing-lpc",
        "phone": "8882776026", "dyn": "none", "design": "c",
        "title": "Invigorate Behavioral Health",
        "desc": "Dual-diagnosis addiction treatment with same-day admissions. "
                "Detox, residential and outpatient care. Call (888) 277-6026.",
    },
    # --- design D: same content, reworked hero, why, reviews, care and FAQ ---
    {
        "id": "lpd", "slug": "lpd", "label": "lpd",
        "phone": "8888912240", "dyn": "none", "design": "d",
        "title": "Invigorate Behavioral Health",
        "desc": "Dual-diagnosis addiction treatment with same-day admissions. "
                "Detox, residential and outpatient care. Call (888) 891-2240.",
    },
    # lpd clones: same page, each posting to its own FormReactor (same fields).
    {
        "id": "lpd-green-2", "slug": "lpd-green-2", "label": "lpd-green-2",
        "phone": "8888912240", "dyn": "none", "design": "d",
        "frt": "FRT472ABB2C5B9B141AA1D47C9406B929132BEA31859D39CAB7912075044C9ADFCB",
        "key": "CwMy2TQhlCK-oM25artH63bEmQbbFpwS19VnbgiABtOPycG1",
        "title": "Invigorate Behavioral Health",
        "desc": "Dual-diagnosis addiction treatment with same-day admissions. "
                "Detox, residential and outpatient care. Call (888) 891-2240.",
    },
    {
        "id": "lpd-navy", "slug": "lpd-navy", "label": "lpd-navy",
        "phone": "8888912240", "dyn": "none", "design": "d",
        "frt": "FRT472ABB2C5B9B141AA1D47C9406B929132BEA31859D39CAB74523B64111D26354",
        "key": "OzryPW2DolnRSJosnTR3Iwac_V6Hb2HFgEr8B1QFpWCq6Ew2",
        "title": "Invigorate Behavioral Health",
        "desc": "Dual-diagnosis addiction treatment with same-day admissions. "
                "Detox, residential and outpatient care. Call (888) 891-2240.",
    },
    {
        "id": "lpd-dli", "slug": "lpd-dli", "label": "lpd-dli",
        "phone": "8888912240", "dyn": "dli", "design": "d",
        "title": "Invigorate Behavioral Health",
        "desc": "Dual-diagnosis addiction treatment with same-day admissions, "
                "wherever you are. Call (888) 891-2240.",
    },
    {
        "id": "lpd-dki", "slug": "lpd-dki", "label": "lpd-dki",
        "phone": "8888912240", "dyn": "dki", "design": "d",
        "title": "Invigorate Behavioral Health",
        "desc": "Dual-diagnosis addiction treatment with same-day admissions. "
                "Detox, residential and outpatient care. Call (888) 891-2240.",
    },
    {
        "id": "bing-lpd", "slug": "bing-lpd", "label": "bing-lpd",
        "phone": "8882776026", "dyn": "none", "design": "d",
        "title": "Invigorate Behavioral Health",
        "desc": "Dual-diagnosis addiction treatment with same-day admissions. "
                "Detox, residential and outpatient care. Call (888) 277-6026.",
    },
]

# --- insurance pages: design D with one plan named throughout --------------
# Slugs match the old WordPress pages so the running ads keep their URLs
# (Aetna had none; it follows the same -landing-page pattern).
# "We accept" only: the facility is out of network, never say in-network.
INSURANCE_PAGES = [
    ("anthem-landing-page", "Anthem",   "Anthem.png"),
    ("cigna-landing-page",  "Cigna",    "cigna.png"),
    ("geha",                "GEHA",     "geha.png"),
    ("nyship",              "NYSHIP",   "nyship.png"),
    ("highmark",            "Highmark", "highmark.png"),
    ("kaiser-landing-page", "Kaiser",   "kaiser.png"),
    ("aetna-landing-page",  "Aetna",    "Aetna.png"),   # new, no old page
]
for _slug, _name, _logo in INSURANCE_PAGES:
    VARIANTS.append({
        "id": _slug, "slug": _slug, "label": _name.lower(),
        "phone": "8888912240", "dyn": "none", "design": "d",
        "ins": {"name": _name, "logo": _logo},
        "title": "Rehab That Accepts %s | Invigorate Behavioral Health" % _name,
        "desc": "Invigorate Behavioral Health accepts %s insurance for detox, "
                "residential and outpatient addiction treatment. Free, confidential "
                "benefits check. Call (888) 891-2240." % _name,
    })


def pretty_phone(raw):
    return "(%s) %s-%s" % (raw[0:3], raw[3:6], raw[6:10])


# --------------------------------------------------------------------------
# Google review rail
# --------------------------------------------------------------------------
STAR_D = ("M10 1.7l2.47 5.01 5.53.8-4 3.9.94 5.51L10 14.33 5.06 16.92"
          "l.94-5.51-4-3.9 5.53-.8z")
GOLD = "#FBBC04"

# Verbatim from the client's Google Business Profile. `stars` is per-review so
# an individual rating can be corrected without touching anything else.
# Ordered to alternate long and short so the rail never shows a run of one.
REVIEWS = [
    ("Kailey", 5, "My experience at Invigorate was filled with understanding, love and "
     "compassion. The techs felt like family. Always there to help me navigate any and "
     "all issues. Shane was also a huge advocate for me. He made sure I felt heard and "
     "knew he would make sure it was handled. I’m so grateful to Invigorate for "
     "saving my life."),
    ("Carl", 5, "Invigorate changed my life — without Invigorate I would have lost "
     "my child and work. Truly blessed — 5-star treatment for sure! The staff are a "
     "true testament to this place. Without their support and help, my recovery would "
     "have been so much harder. The family you create while in treatment is truly a "
     "blessing!"),
    ("Jeff", 5, "I had a wonderful experience at Invigorate! Checked in for 30 days of "
     "treatment — I ended up staying for 35. I really didn’t want to leave. The "
     "staff is amazing. I felt safe and learned a lot about myself. The food was great. "
     "I’m excited for my new journey in life."),
    ("Jacob", 5, "It has helped me greatly — this facility has made it easier to "
     "focus on my recovery. The staff here have genuine love and support towards the "
     "clients. If you are feeling afraid to make that decision to come to treatment, "
     "don’t be — they accommodate you. Reassure you that the way you are feeling "
     "are indeed valid. That everything will be alright. It’s a great place to be "
     "— it has helped me start my life all over again."),
    ("Dylon", 5, "Invigorate definitely saved me from a difficult situation. I was down "
     "to literally nothing and finally decided to seek help. Staff immediately took me "
     "in very kindly, also helped me medically as I needed to see a doctor right away. "
     "My time spent there was great — the fellow clients, the staff, food, the "
     "resources. Everything was set up perfectly. Highly recommend this program to "
     "anyone in need."),
    ("Rich", 5, "The program and the staff were outstanding. I was well treated, and my "
     "mental health has improved tremendously. Will certainly recommend to a friend or "
     "family member."),
    ("Taylor", 5, "Stayed for a month in a clean, modern complex in a single with its "
     "own shower and bathroom. Met a welcoming community and became friends with many. "
     "They provide meals and as much groceries as you’ll ever need."),
    ("Joey", 5, "This place changed my life! Don’t know where I would be without it. "
     "The staff are fantastic. Everyone there was very helpful. Highly recommended."),
    ("Antonio", 5, "Great place to reset and start your journey to recovery — as long "
     "as you’re willing to put in the work for yourself. You have to want to change. "
     "And most times in life you have to separate from your comfort zone in order to "
     "elevate."),
    ("Bryan", 5, "Spending two months at Invigorate genuinely changed my life. When I "
     "first arrived, I was overwhelmed, scared, and honestly unsure what my future was "
     "going to look like. Over time, this place became so much more than just a rehab "
     "facility to me. The staff truly cared about me as a person, not just another "
     "client walking through the door. The support, structure, conversations, and "
     "friendships I built there gave me the foundation I needed to finally start over. "
     "I’m still sober today, and I constantly think about how different my life could "
     "look if I hadn’t made the decision to go to treatment. I speak highly of "
     "Invigorate all the time and have specifically referred people there because I "
     "genuinely believe in what they do. I’ll always be grateful for the role they "
     "played in helping me get my life back."),
    ("Chris", 5, "Literally a life saving experience. Great staff, therapists, and "
     "facility. If you are ready and truly want to find peace, reach out to IBH and "
     "begin your recovery journey."),
    ("Lisa", 5, "I can honestly say it was an amazing experience. The care every single "
     "person showed me from the time I got there to the time I left was exceptional. "
     "There wasn’t one moment that I felt like I didn’t matter. I would highly "
     "recommend Invigorate to anyone needing addiction help. If I ever needed a place "
     "to go again, which we never plan on coming back, it would be there. I can’t "
     "thank everyone enough for the life changing help I received."),
    ("Jimmy Mack", 5, "Being at Invigorate was a wonderful experience. The therapists "
     "were very knowledgeable and extremely helpful in my coping with my deep seeded "
     "grief. The techs were very friendly and really supportive in my journey to "
     "sobriety. In every class I gained valuable knowledge and the necessary tools to "
     "maintain my sobriety after leaving. The other clients that were there became good "
     "friends and have been wonderful support after my departure. If you are looking "
     "for, or know someone that needs to recover from any addiction or mental health "
     "issue, I strongly recommend them contacting Invigorate Behavioral Health. It "
     "truly was a great experience in a beautiful facility in an awesome location."),
    ("amirreza", 5, "I only stayed here for one week, just to make sure my body was "
     "completely clean from the medication my doctor had prescribed. I truly want to "
     "thank the whole team for helping me during that week. Now, after one year, I feel "
     "so much better without any medication and my life is in a much better place. I "
     "honestly wish I had come here sooner instead of going to the wrong doctor. Thank "
     "you again for all your help, care, and support."),
    ("Anthony Ball", 5, "Invigorate Behavioral Health truly stands out for the level of "
     "care and compassion they provide. The team is incredibly professional, "
     "knowledgeable, and genuinely committed to helping people improve their mental "
     "health and overall well-being. From the moment you walk in, you feel welcomed, "
     "supported, and respected. Their personalized approach to treatment makes a real "
     "difference, and it’s clear they care deeply about the success and recovery of "
     "every individual they work with. I highly recommend Invigorate Behavioral Health "
     "to anyone looking for a supportive and effective behavioral health program. Also, "
     "huge shout out to Gabe and Teresa! They are amazing workers that made my "
     "experience that much better."),
    ("Dan", 5, "An incredible program with knowledgeable staff and supportive "
     "environment. The team is highly experienced and truly invested in long-term "
     "recovery, not just short-term fixes. The therapy sessions, groups work, and "
     "structure helped me develop discipline, self-awareness, and coping skills that i "
     "use everyday. I walked in feeling lost and left with clarity and confidence. "
     "Highly recommend."),
    ("Marilyn", 5, "Invigorate Behavioral Health truly saved my life. The community and "
     "relationships you build there are something special—connections you’ll carry "
     "with you for the rest of your life. From the moment I arrived, I felt surrounded "
     "by people who genuinely cared and wanted to see me succeed. The staff, especially "
     "the technicians who came to your aid and helped resolve immediate issues, were "
     "fantastic (most of them anyway). What meant the most to me was that many of the "
     "techs had been in recovery themselves. They truly understood where we were coming "
     "from and the struggles that come with it, which made their advice feel authentic, "
     "comforting, and easier to trust. My case manager, in particular, never left me in "
     "the dark and was always there when things became hard. Having someone "
     "consistently present, supportive, and willing to help made a huge difference "
     "during my recovery. The first few days were rough—as I imagine they are at any "
     "facility when you’re trying to fix yourself for the first time—but the staff and "
     "case managers did what they could to support me through intake and detox. They "
     "understood that cleansing your body is already difficult and did not deprive "
     "smokers of nicotine products, something I truly appreciated, especially knowing "
     "some facilities do. That consideration alone made coping easier. Invigorate also "
     "goes out of its way to make sure residents don’t feel like they’re in a prison. "
     "They offer two weekly outings and even cosmetic and salon trips when needed, "
     "helping restore a sense of normalcy, dignity, and hope. If you are ever in need "
     "of help for drug or alcohol dependency, Invigorate Behavioral Health is "
     "absolutely one to strongly consider. Even if it’s far from home, the sun, the "
     "staff, the community, and the facility make it completely worth it."),
    ("Donna", 5, "I don’t know how to describe my experience at Invigorate, nor how to "
     "put into words how much gratitude I feel, without it sounding like a dang paid "
     "advertisement! But I’ll try. These guys are the BEST! I was here a total of 5 "
     "months and it was WONDERFUL. The staff and the therapists and the programming … "
     "didn’t just SAVE my life, they helped me to build a life worth living! I feel so "
     "incredibly blessed that I ended up at Invigorate. I can whole heartedly recommend "
     "this place to anyone who needs help with substance use and/ or mental health. I "
     "am FOREVER grateful!"),
    ("Erika", 5, "Being in this Recovery Center is like winning the lottery. Rosie the "
     "housekeeper is amazing, Geronimo the chef makes delicious, nutritious meals, the "
     "staff is loving, kind and helpful, and the owners are very involved and truly "
     "care about your recovery."),
    ("Koltun", 5, "Invigorate changed my life in 30 days. I loved everything about it. "
     "The groups, the staff, the outings, and all the meetings we went to. 100% "
     "recommend."),
    ("Katie", 5, "This place truly saved my life. I am so thankful for all of the staff "
     "and mentors I’ve met in treatment and I could not ask for more! 10/10 would "
     "recommend."),
    ("Dan", 5, "Greatest place on Earth!!!! Absolutely changed my life, I’m so glad I "
     "picked up the phone and called. All the staff at the facility care about you, "
     "make you feel welcomed, cared for and go out of their way to help you transition "
     "into your next chapter of life. CLEAN. 5 stars isn’t enough, the daily agenda is "
     "there to push you, build you back up from rock bottom and give you the tools you "
     "need to achieve your best life. I love you all, thank you."),
    ("Patrick", 5, "My time at Invigorate Behavioral Health was most definitely a "
     "five-star experience. It was, in fact, life-changing. When I made the initial "
     "call and flew to Invigorate two hours later, I felt cared for. The center staff "
     "and management handled all the details I usually plan for. The only thing I "
     "needed to focus on was my recovery. The recovery doctors, therapists, "
     "psychiatrists, group leaders, and technicians are soulfully skilled. "
     "Participating in their groups and one-on-one sessions always proved helpful and "
     "inward-seeking. The living accommodations were lovely and comfortable, and the "
     "meals were catered. In addition, I made lifelong friendships that I’ll cherish "
     "forever. We took “field trips” to see some of the area’s monuments on several "
     "occasions, which were very enjoyable. What was clear from the moment I made my "
     "first call to the end of my 30 days of treatment was that Invigorate puts YOU "
     "first and tailors your journey to your needs. Make that call to Invigorate "
     "Behavioral Health. It may just save your life, too!"),
    ("Danielle", 5, "I was in the worst part of my addiction when I found this place. "
     "They were so kind and so helpful and very accommodating to any needs I had. I "
     "loved being there and would recommend anyone needing help to go. I would go back "
     "in a heart beat if I needed to."),
    ("robin", 5, "Invigorate is a wonderful place! The best part about this treatment is "
     "not only do you get clean and sober but you also learn the behavior patterns "
     "surrounding the disease! What keeps YOU stuck, what makes YOU crave and especially "
     "YOUR personal signs and triggers that lead you to relapse! I HIGHLY recommend this "
     "excellent recovery and behavioral program! A lot of people don’t understand WHY "
     "they get drunk or high but if you dig deep, listen to the instructors and learn "
     "the behavior behind YOUR personal destructive actions you WILL begin to understand "
     "YOURSELF and get on the road to recovery! The BONUS of all this hard work is that "
     "you get to be YOUR REAL SELF, you’ll begin to understand YOUR good and bad "
     "behaviors which lead YOU to get drunk and/or high and also understand the places "
     "in YOUR life that you stumbled! Best of all, is that this program helps you by "
     "giving you LOTS of understanding, concern, laughter and plenty of LOVE! ❤️"),
    ("Chuck", 5, "Invigorate Behavioral Health literally saved my life. From the moment "
     "I arrived, I felt supported, listened to, and, most importantly, safe. The "
     "facilities are absolutely gorgeous and top-notch—truly a space where healing "
     "feels possible. The staff at Invigorate are incredible beyond words. Each person "
     "I encountered showed such compassion and expertise, and they genuinely cared "
     "about my journey to recovery. I want to give a heartfelt thank-you to Garret, "
     "Marcus, Melissa Darrin, Jim, Jen, Savannah, Risley, Sarah, Shanika, Kassai, "
     "Sydney, and especially Jennifer. These counselors went above and beyond to guide "
     "me through the hardest moments with understanding and encouragement. The food was "
     "excellent, and the sense of community I found there is something I’ll carry with "
     "me forever. I met people who I know will be my friends for life. I cannot "
     "recommend Invigorate enough—it’s truly a place of transformation and hope. Thank "
     "you to everyone at Invigorate for giving me a second chance at life. You’ve made "
     "an impact I’ll never forget!"),
    ("Brianna", 5, "Best place I’ve been to! The staff is super nice and super on it a "
     "really are here for us. shout out to Isaiah, Shawn, &amp; Sara !! You guys are "
     "amazing and have made my experience here super comfortable!"),
    ("Gregory", 5, "IBH is truly a wonderful place with a welcoming environment and a "
     "staff that genuinely cares about the people they serve. From the moment you walk "
     "through the doors, you feel comfortable, supported, and treated with kindness and "
     "respect. They are passionate about mental health and making a positive difference "
     "in people’s lives."),
    ("Mitchell", 5, "Invigorate Behavioral Health truly helped save my life. The staff "
     "and people there treated me with compassion, respect, and genuine care. I’m "
     "incredibly grateful for everything they did for me and for helping me find my way "
     "back to myself. If you’re looking for treatment, look no further. Do it. Change "
     "your life. You won’t regret it."),
    ("Izaiah", 5, "I can’t express enough, how deeply grateful I am to the staff and "
     "the entire team at Invigorate. This place truly saved my life when I walked "
     "through their doors. I was struggling not only with alcohol but also my mental "
     "health… I was lost, overwhelmed and unsure if there was any hope left for me, "
     "but from the very first day, I felt a sense of care and support that had never "
     "experienced before. The staff here are not just professionals; they are genuinely "
     "compassionate people who take the time to understand and listen to you. The "
     "therapy programs, the group sessions, and the personalized treatment plan gave me "
     "the tools I needed to take back my life. The facility is beautiful and provided a "
     "safe nurturing environment where I could face my past and learn how to cope with "
     "future challenges. Today I am at a place of strength and clarity that I did not "
     "know was possible. If you’re struggling and looking for real, lasting change, I "
     "highly recommend Invigorate. They not only helped me get clean, they helped me "
     "heal in every way that matters. Thank you Invigorate for giving me my life back."),
]


# Running order, strongest first. Ranked on the things that make a review read
# as real rather than solicited: concrete specifics (names, durations, what
# actually happened), a clear before/after, an unusual detail no template would
# produce, and -- in Marilyn's case -- a mild criticism, which reads as more
# credible than unbroken praise. Generic superlatives sort to the back.
REVIEW_ORDER = [
    "Marilyn",      # staff in recovery, nicotine policy, outings; "most of them anyway"
    "Bryan",        # two months, still sober today, refers people
    "Patrick",      # flew in two hours after calling; field trips; 30 days
    "Izaiah",       # alcohol and mental health; lost, then "strength and clarity"
    "Donna",        # five months; "sounding like a dang paid advertisement"
    "Erika",        # "like winning the lottery"; Rosie the housekeeper, Geronimo the chef
    "amirreza",     # one week, medication taper, reporting back a year later
    "Chuck",        # names twelve staff; specific and emotional
    "Jimmy Mack",   # grief work, classes, friendships that outlasted treatment
    "Carl",         # concrete stakes: child and work
    "Mitchell",     # speaks straight to the reader: "Do it. Change your life."
    "Jeff",         # booked 30 days, stayed 35
    "Jacob",        # speaks directly to the reader's fear of going
    "Kailey",       # names Shane; "saving my life"
    "Dylon",        # "down to literally nothing"; seen by a doctor immediately
    "robin",        # explains the behavioural work in her own voice
    "Lisa",         # "not one moment that I felt like I didn't matter"
    "Brianna",      # written mid-stay; names Isaiah, Shawn and Sara
    "Anthony Ball", # names Gabe and Teresa
    "Dan",          # first Dan entry
    "Taylor",       # concrete amenities
    "Dan",          # second Dan entry
    "Danielle",
    "Koltun",
    "Katie",
    "Chris",
    "Gregory",      # warm but general
    "Rich",
    "Joey",
    "Antonio",
]


def _rank(reviews):
    pool = list(reviews)
    out = []
    for name in REVIEW_ORDER:
        for i, r in enumerate(pool):
            if r[0] == name:
                out.append(pool.pop(i))
                break
    if pool:   # anything new that is not in REVIEW_ORDER keeps its place at the end
        print("  note: %d review(s) not in REVIEW_ORDER, appended: %s"
              % (len(pool), ", ".join(r[0] for r in pool)))
        out.extend(pool)
    return out


REVIEWS = _rank(REVIEWS)

# Google rating shown in the hero card, trust bar, trust strip and badges.
RATING = 4.9

AVATARS = ["#1a73e8", "#188038", "#c5221f", "#e37400", "#7b1fa2",
           "#00796b", "#ad1457", "#0b8043", "#4285f4"]

# Reviewers' Google profile photos, saved from their public reviews into
# src/assets/avatars/. Anyone not listed gets the coloured initial.
AVATAR_PHOTOS = {
    "Marilyn": "marilyn.jpg", "Patrick": "patrick.jpg", "Donna": "donna.jpg",
    "Jimmy Mack": "jimmy-mack.jpg", "Anthony Ball": "anthony-ball.jpg",
    "Danielle": "danielle.jpg", "Katie": "katie.jpg", "Chris": "chris.jpg",
    "Mitchell": "mitchell.jpg", "Izaiah": "izaiah.jpg",
}
_avatar_uris = {}


def avatar_photo(name):
    """Data URI for a reviewer's photo at 2x the 38px circle, or None."""
    filename = AVATAR_PHOTOS.get(name)
    if not filename:
        return None
    if name not in _avatar_uris:
        _avatar_uris[name] = encode(os.path.join("avatars", filename), 76, 80)[0]
    return _avatar_uris[name]


def stars_svg(rating, empty, uid=None, height=16):
    """Five stars with the last one partially filled for fractional ratings."""
    if rating == 5:
        w = int(height * 116 / 20.0)
        return ('<svg class="stars" viewBox="0 0 116 20" width="%d" height="%d" role="img" '
                'aria-label="5 out of 5 stars"><use href="#stars5"/></svg>' % (w, height))
    full = int(rating)
    frac = round(rating - full, 2)
    width = int(height * 116 / 20.0)
    out = ['<svg class="stars" viewBox="0 0 116 20" width="%d" height="%d" '
           'role="img" aria-label="%s out of 5 stars">' % (width, height, rating)]
    if frac and uid:
        pct = "%.4g%%" % (frac * 100)
        out.append('<defs><linearGradient id="%s" x1="0" x2="1" y1="0" y2="0">'
                   '<stop offset="%s" stop-color="%s"/>'
                   '<stop offset="%s" stop-color="%s"/></linearGradient></defs>'
                   % (uid, pct, GOLD, pct, empty))
    for i in range(5):
        if i < full:
            fill = GOLD
        elif i == full and frac and uid:
            fill = "url(#%s)" % uid
        else:
            fill = empty
        out.append('<path transform="translate(%d,0)" d="%s" fill="%s"/>'
                   % (i * 24, STAR_D, fill))
    out.append("</svg>")
    return "".join(out)


# --------------------------------------------------------------------------
# "What to expect" dialogs on the levels-of-care cards (design D)
# --------------------------------------------------------------------------
CARE_MODALS = [
    ("detox", "Detox", "7–10 days", [
        "A medical assessment on arrival, and a withdrawal plan built around your "
        "history rather than a template.",
        "Round-the-clock nursing supervision, with comfort medication as needed.",
        "A private room to rest in. No group obligations until you are stable.",
        "A direct step into residential care when detox is done — not a second "
        "admission somewhere else.",
    ]),
    ("residential", "Residential Treatment", "28+ days", [
        "Individual therapy, group work and dual-diagnosis care on a daily schedule.",
        "A private room with a private bathroom, chef-prepared meals and grocery "
        "essentials.",
        "Family therapy sessions, with your team walking your family through "
        "visitation.",
        "Weekly outings, adventure and holistic programming alongside the clinical "
        "work.",
    ]),
    ("outpatient", "Outpatient — PHP, IOP &amp; OP", "30–90 days", [
        "PHP runs 20+ hours a week, IOP 9–12, stepping down as you stabilise.",
        "Scheduling is built around work, family and school rather than against them.",
        "Continued psychiatry and medication management throughout.",
        "Relapse-prevention planning and alumni support once you finish.",
    ]),
]


def care_modals():
    out = []
    for key, title, dur, bullets in CARE_MODALS:
        out.append(
            '<dialog class="pmodal" id="care-%s" aria-labelledby="care-%s-t">'
            '<button type="button" class="pmodal__x" data-close aria-label="Close">'
            '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="2.2" stroke-linecap="round" aria-hidden="true">'
            '<path d="M5 5l14 14M19 5L5 19"/></svg></button>'
            '<div class="pmodal__hd"><div class="stack g8">'
            '<span class="pmodal__kicker">What to expect</span>'
            '<h3 id="care-%s-t">%s</h3>'
            '<span class="stage__dur">%s</span></div></div>'
            '<ul class="pmodal__list">%s</ul>'
            '<button type="button" class="btn btn--primary btn--block" data-goform>'
            'Check my benefits &rarr;</button>'
            '<p class="fine" style="text-align:center">Questions this does not answer? '
            '<a href="tel:+1__PHONE_RAW__">Call __PHONE_DISPLAY__</a> &mdash; 24/7.</p>'
            "</dialog>"
            % (key, key, key, title, dur, "".join("<li>%s</li>" % b for b in bullets))
        )
    return "\n".join(out)


def ai_summary_card():
    """The AI summary, sized and shaped like a review card so it sits in the
    rail, but on brand colour so it never reads as somebody's testimonial."""
    body = (
        "Reviewers describe arriving at their lowest point: overwhelmed, scared, some "
        "down to nothing. What they remember is the people. Staff come up by name again "
        "and again (Shane, Gabe, Teresa, Isaiah, Sara, Jennifer), and one notes that many "
        "of the techs have been in recovery themselves. The therapy reached past the "
        "drinking or using to the grief, the mental health and the patterns underneath. "
        "People mention the food, the outings and friendships that outlasted treatment. "
        "Writing back months or a year later, some are still sober or off medication, "
        "and the line that repeats most is a simple one: this place saved my life."
    )
    return (
        '<article class="rev rev--ai">'
        '<header class="rev__hd">'
        '<span class="rev__av rev--ai__av" aria-hidden="true">'
        '<svg viewBox="0 0 24 24" width="19" height="19" fill="currentColor">'
        '<path d="M12 2l1.6 4.8L18.4 8.4l-4.8 1.6L12 14.8l-1.6-4.8L5.6 8.4l4.8-1.6z"/>'
        '<path d="M18.5 14l.85 2.55L21.9 17.4l-2.55.85L18.5 20.8l-.85-2.55L15.1 17.4l2.55-.85z"/>'
        "</svg></span>"
        '<span class="rev__who"><b>AI summary</b>'
        '<span class="rev__meta">From our Google reviews</span></span>'
        "</header>"
        '<p class="rev__body">%s</p></article>' % body
    )


def rating_badge(uid, rating=RATING):
    return (
        '<div class="grate">'
        '<svg viewBox="0 0 48 48" width="31" height="31" aria-hidden="true"><use href="#g-logo"/></svg>'
        '<div class="grate__body">'
        '<div class="grate__row"><span class="grate__n">%s</span>%s</div>'
        '<div class="grate__sub"><b>Google Reviews</b>'
        '<span class="vchk" aria-hidden="true"><svg viewBox="0 0 24 24" width="14" height="14">'
        '<use href="#verified"/></svg></span>Verified</div>'
        "</div></div>"
        % (rating, stars_svg(rating, "#bdc1c6", uid, 19))
    )


def review_cards(single=False):
    """Two identical passes so the rail can wrap seamlessly mid-scroll."""
    def card(i, name, rating, text, clone):
        photo = avatar_photo(name)
        face = ('<img src="%s" alt="" width="38" height="38" loading="lazy" decoding="async">'
                % photo) if photo else name[0].upper()
        return (
            '<article class="rev"%s>'
            '<header class="rev__hd">'
            '<span class="rev__av" style="background:%s" aria-hidden="true">%s</span>'
            '<span class="rev__who"><b>%s</b><span class="rev__meta">Google review</span></span>'
            '<svg class="rev__g" viewBox="0 0 48 48" width="18" height="18" aria-hidden="true">'
            '<use href="#g-logo"/></svg>'
            '</header>%s<p class="rev__body">%s</p></article>'
            % (' aria-hidden="true"' if clone else "",
               AVATARS[i % len(AVATARS)], face, name,
               stars_svg(rating, "#dadce0"), text)
        )

    if single:
        return "".join(card(i, n, r, t, False) for i, (n, r, t) in enumerate(REVIEWS))

    passes = []
    for clone in (False, True):
        passes.append('<div class="revs__pass">%s</div>' % "".join(
            card(i, n, r, t, clone) for i, (n, r, t) in enumerate(REVIEWS)))
    return "\n      ".join(passes)


def variant_links(current):
    """Preview-only switcher. The main artifact page is served at ./ so it
    links differently from the standalone sibling files."""
    out = []
    for v in VARIANTS:
        href = "./" if v["id"] == VARIANTS[0]["id"] else "%s.html" % v["slug"]
        cur = ' aria-current="page"' if v["id"] == current else ""
        out.append('<a href="%s"%s>%s</a>' % (href, cur, v["label"]))
    return "\n  ".join(out)


def standalone(fragment, v):
    """Wrap the fragment in a real document, GTM script inside <head>."""
    head, _, body = fragment.partition("<!--/HEAD-->")
    if not body:
        sys.exit("head divider <!--/HEAD--> missing from template")
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n'
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
        '<meta name="description" content="%s">\n'
        "%s"
        '<link rel="canonical" href="%s">\n'
        "%s\n</head>\n"
        '<body style="margin:0;background:#fbfcfb;color:#0f2429;font:400 14px/1.65 system-ui,sans-serif">\n'
        "%s\n</body>\n</html>\n"
        % (v["desc"],
           # Paid landing pages stay out of the index so they do not compete
           # with the homepage on near-identical copy. "follow" so link equity
           # still flows. The homepage sets noindex False.
           '<meta name="robots" content="noindex, follow">\n' if v.get("noindex", True) else "",
           v.get("canonical", "https://%s/%s/" % (SITE_HOST, v["slug"])),
           head.strip(), body.strip())
    )


def strip_designs(html, design):
    """One template serves both designs. Blocks are fenced with
    <!--C:start--> / <!--C:end--> and <!--D:start--> / <!--D:end-->;
    the matching fences are unwrapped and the others deleted outright."""
    for tag in ("C", "D"):
        html = fence(html, tag, tag == design.upper())
    return html


def fence(html, tag, keep):
    """Unwrap <!--TAG:start-->...<!--TAG:end--> when keep, else delete it."""
    if keep:
        return html.replace("<!--%s:start-->" % tag, "").replace("<!--%s:end-->" % tag, "")
    return re.sub(r"<!--%s:start-->.*?<!--%s:end-->" % (tag, tag), "", html, flags=re.S)


def render(base, v, preview):
    html = strip_designs(base, v.get("design", "c"))
    # HOME: homepage-only blocks (hero video, full footer). LP: landing pages only.
    html = fence(html, "HOME", v["id"] == "home")
    html = fence(html, "LP", v["id"] != "home")
    # INS: insurance pages only, in place of the GEN copy everyone else gets.
    ins = v.get("ins")
    html = fence(html, "INS", bool(ins))
    html = fence(html, "GEN", not ins)
    if ins:
        uri, h = ins_logo(ins["logo"])
        html = html.replace("__INS_LOGO__", uri).replace("__INS_LOGO_H__", str(h))
        html = html.replace("__INS_NAME__", ins["name"])
    html = html.replace("__CARE_MODALS__", care_modals())
    html = html.replace("__VARIANT_ID__", v["id"])
    html = html.replace("__DYN_MODE__", v["dyn"])
    html = html.replace("__PHONE_RAW__", v["phone"])
    html = html.replace("__PHONE_DISPLAY__", pretty_phone(v["phone"]))
    # a variant may post to its own FormReactor; same field names either way
    html = html.replace("__CTM_FRT__", v.get("frt", CTM_FRT))
    html = html.replace("__CTM_KEY__", v.get("key", CTM_KEY))
    html = html.replace("__CTM_TAG__", "" if preview else CTM_TAG)
    if preview:
        html = html.replace("__VARIANT_LINKS__", variant_links(v["id"]))
    else:
        # strip the switcher entirely from production rather than ship dead markup
        html = re.sub(r"<!-- =+ VARIANT SWITCHER.*?</nav>\s*", "", html, flags=re.S)
        html = re.sub(r"/\* =+ Variant switcher.*?\{\.vswitch[^\n]*\n", "", html, flags=re.S)
        html = html.replace(
            "    document.getElementById('vswitch').hidden = false;\n", "")
    html = html.replace("<title>Invigorate Behavioral Health</title>",
                        "<title>%s</title>" % v["title"])
    if not preview:
        # Production serves the seal from LegitScript's own domain so it verifies.
        html = re.sub(r'src="data:image/webp;base64,[^"]+"(\s+alt="Verify Approval)',
                      'src="%s"\\1' % LEGITSCRIPT_URL, html)
    return html


# Legal pages, copied from invigoratebh.com into src/legal/<slug>.html (article
# body only). Built into the homepage's chrome: header, full footer, no
# landing-page scripts. Canonical points at the invigoratebh.com original.
LEGAL = [
    ("privacy-policy", "Privacy Policy",
     "How Invigorate Behavioral Health collects, uses and protects information on this website."),
    ("terms-of-use", "Terms of Use",
     "The terms that govern use of the Invigorate Behavioral Health website."),
    ("notice-of-privacy-practices", "Notice of Privacy Practices",
     "How medical information about you may be used and disclosed, and how you can get access to it."),
    ("consumer-health-data-privacy-policy", "Consumer Health Data Privacy Policy",
     "Consumer health data privacy policy for Washington and Nevada residents."),
]


def legal_page(home_fragment, slug, title, desc):
    article = open(os.path.join(SRC, "legal", slug + ".html"), encoding="utf-8").read()
    article = re.sub(r"^<!--.*?-->\s*", "", article, flags=re.S)
    head, _, body = home_fragment.partition("<!--/HEAD-->")
    head = head.replace("<title>Invigorate Behavioral Health</title>",
                        "<title>%s | Invigorate Behavioral Health</title>" % title)
    body = re.sub(r"<main>.*?</main>",
                  '<main class="legal"><div class="wrap legal__in">'
                  '<a class="legal__back" href="/">&larr; Back to home</a>\n'
                  "<article>\n%s</article></div></main>" % article.replace("\\", "\\\\"),
                  body, count=1, flags=re.S)
    # landing-page furniture that means nothing here
    body = re.sub(r'<nav class="spine".*?</nav>\s*', "", body, flags=re.S)
    body = re.sub(r'<div class="callbar".*?</div>\s*', "", body, flags=re.S)
    body = re.sub(r"<dialog.*?</dialog>\s*", "", body, flags=re.S)
    body = re.sub(r"<script>.*?</script>\s*", "", body, flags=re.S)
    body = body.replace('class="hdr__logo" href="#top"', 'class="hdr__logo" href="/"')
    return standalone(head + "<!--/HEAD-->" + body, {
        "slug": slug, "desc": desc, "noindex": False,
        "canonical": "https://invigoratebh.com/%s/" % slug})


def main():
    base = open(os.path.join(SRC, "template.html"), encoding="utf-8").read()
    base = base.replace("__CARRIER_STRIP__", carrier_strip())
    base = base.replace("__RATING_BADGE_DARK__", rating_badge("st-hero"))
    base = base.replace("__STARS_LIGHT__", stars_svg(RATING, "#bdc1c6", "st-trust", 20))
    base = base.replace("__STARS_HERO__", stars_svg(RATING, "rgba(255,255,255,.28)", "st-hcard", 18))
    base = base.replace("__STARS_TBAR__", stars_svg(RATING, "#c9d3d1", "st-tbar", 15))
    base = base.replace("__REVIEW_CARDS__", review_cards())
    base = base.replace("__REVIEW_CARDS_ONE__", ai_summary_card() + review_cards(single=True))
    print("reviews  %d cards x2 passes" % len(REVIEWS))

    total = 0
    for token, (filename, width, quality) in SPEC.items():
        uri, size = encode(filename, width, quality)
        total += size
        needle = "__IMG_%s__" % token
        if needle not in base:
            print("  ! unused token %s" % needle)
        base = base.replace(needle, uri)

    leftover = re.findall(r"__IMG_\w+__", base)
    if leftover:
        sys.exit("Unresolved image tokens: %s" % ", ".join(sorted(set(leftover))))
    print("images   %6.1f KB raw -> %6.1f KB base64" % (total / 1024, total * 1.34 / 1024))

    # site/ is what gets deployed: site/<path>/index.html serves /<path>/.
    # path defaults to the slug; the homepage sets it to "" to serve at /.
    site = os.path.join(ROOT, "site")
    prev = os.path.join(ROOT, "preview")
    for d in [prev] + [os.path.join(site, v.get("path", v["slug"])) for v in VARIANTS]:
        if not os.path.isdir(d):
            os.makedirs(d)

    for v in VARIANTS:
        # production: standalone document, GTM in <head>, remote LegitScript seal
        prod = standalone(render(base, v, preview=False), v)
        pp = os.path.join(site, v.get("path", v["slug"]), "index.html")
        open(pp, "w", encoding="utf-8").write(prod)

        # preview: inlined seal, variant switcher on
        pre = render(base, v, preview=True)
        if v["id"] == VARIANTS[0]["id"]:
            # the artifact's main page is a fragment; the wrapper owns <head>
            open(os.path.join(ROOT, "index.html"), "w", encoding="utf-8").write(
                pre.replace("<!--/HEAD-->", ""))
            target = os.path.join(ROOT, "index.html")
        else:
            target = os.path.join(prev, "%s.html" % v["slug"])
            open(target, "w", encoding="utf-8").write(standalone(pre, v))

        left = re.findall(r"__[A-Z_]+__", prod)
        if left:
            sys.exit("Unresolved token in %s: %s" % (v["slug"], sorted(set(left))))
        print("  %-9s %s  site/%-19s %6.1f KB" % (
            v["id"], pretty_phone(v["phone"]),
            os.path.relpath(pp, site).replace(os.sep, "/"),
            os.path.getsize(pp) / 1024))

    home = next(v for v in VARIANTS if v["id"] == "home")
    home_fragment = render(base, home, preview=False)
    for slug, title, desc in LEGAL:
        d = os.path.join(site, slug)
        if not os.path.isdir(d):
            os.makedirs(d)
        open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(
            legal_page(home_fragment, slug, title, desc))
        print("  legal     %s" % slug)

    # favicons and the hero video, served from the site root as-is
    shutil.copytree(os.path.join(SRC, "static"), site, dirs_exist_ok=True)


if __name__ == "__main__":
    main()
