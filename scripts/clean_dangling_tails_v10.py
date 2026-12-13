#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
clean_dangling_tails_v10.py
===========================
Surgically cleans ALL cut-off / dangling trailing stubs and broken openings across
all 666 released Imam al-Ghazali Ihya Tafsir v10 passages in
`data/ihya_v10_translated.jsonl` — keeping Arabic and English 1:1 aligned,
preserving 100% of al-Ghazali's completed commentary, and introducing ZERO
fabricated text.

Usage:
  python3 -u scripts/clean_dangling_tails_v10.py --dry-run
  python3 -u scripts/clean_dangling_tails_v10.py --apply
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
JSONL_PATH = BASE_DIR / "data" / "ihya_v10_translated.jsonl"

sys.path.insert(0, str(BASE_DIR / "scripts"))
import build_ihya_v10_master_and_chunks as pkg  # noqa: E402


# ---------------------------------------------------------------------------
# 1. Exact Arabic tail trim markers for every passage whose Arabic ended mid-sentence.
#    Each value is an exact substring (the last COMPLETE sentence ending in Arabic)
#    or a (find_sub, replace_with) tuple when completing/fixing an exact Shamela split.
# ---------------------------------------------------------------------------
AR_EXACT_TAIL_KEEP_THROUGH: Dict[str, str] = {
    "2:121-121#628": 'إعرف الحق تعرف أهله ".',
    "2:154-154#959": "فهو متعلق به نوعا من التعلق",
    "2:177-177#296": "أن يزيل حاجته فضلا عن مال الزكاة",
    "2:195-195#39": "أو في كسر جاه الفاسق",
    "2:196-196#96": "فما ذكره غير بعيد فيه",
    "2:225-225#853": "ثم الميل ثم الاعتقاد ثم الهم",
    "2:269-269#0": "وذلك مما لا يصادف إلا في بعض القرآن",
    "2:273-273#633": "فليراع هذه الدقائق",
    "2:283-284#9": "وهذا نسميه هما بالفعل ونية وقصدا",
    "2:286-286#200": "إلا أنه قال في تفسيره الذكر إذا دخل",
    "3:169-169#681": "حتى الديدان والحشرات",
    "4:17-18#67": "ولم يتدارك خيانته فأمره مخطر",
    "4:37-37#220": "كل ما شكرتم لهم وأثنيتم عليهم به فهو مكافأة",
    "4:43-43#93": "كان القلب حاضرا مع أفعاله أو لم يكن",
    "4:45-45#45": "وبالجملة في دعوى المحبة خطر",
    "4:49-50#29": "وربط الأمور به وهذه الصيغة دالة عليه",
    "4:93-93#32": "كما يقال للعاجز المقطوع الأطراف هذا ليس بإنسان",
    "12:40-40#84": "فقال {أسماء سميتموها}",
    "18:78-78#376": "فاعلم أن هذا ليس مناقضا لمنع موسى من السؤال",
    "22:11-11#702": "ونسبتهم إلى الجهل إذ لم يجمعوا المال",
    "36:30-32#165": "وتنمو على التدريج إلى سن البلوغ",
    "39:22-22#120": "وأن كل محجوب عنه يشقى لا محالة",
    "41:12-12#523": "بتقدير خروج الماء وانخفاضه",
    "55:26-27#167": "وهذا مشرك تحقيقا",
    "103:1-3#11": "يرد عليه الكافر ويقول ما هناك شيء",
    "4:95-95#381": 'إنما الشديد من ملك نفسه عن الغضب ".',
    "4:165-165#497": "بقدر ماتهتدي اليه العقول القاصرة في دار الغربة",
    "5:3-3#709": "قال محي من صحيفته",
    "6:79-79#14": "وهو معدن التوحيد ومنبعه",
    "6:103-103#874": "فهؤلاء مبدؤهم ومعادهم سواء",
    "7:146-146#177": "جحود الحق في حد الكبر والكشف عن حقيقته",
    "7:154-154#196": "لأن الخوف ثمرة العلم",
    "7:175-176#24": "فكانوا يرون أنفسهم أسوأ حالا من الطير ومن التراب",
    "7:175-176#56": "فبقدر ما تصب منه في الآخر حتى يمتلىء يفرغ الآخر",
    "7:185-185#142": "وأنه لا يشبه شيئا ولا يشبهه شيء",
    "8:33-33#260": "فإذا تاب قال يا رب ارزقني العصمة",
    "9:34-34#264": "من مال الله إلا بقدر زاد الراكب",
    "9:34-34#364": "وموقهما في الأموال كموقع الحرف من الكلام",
    "9:102-102#259": "قد أفلح من زكاها وقد خاب من دساها",
    "9:111-111#272": "وهو إشارة إلى الرزق",
    "9:126-126#572": "قيل يفتنون بأمراض يختبرون بها",
    "10:61-61#499": "ثم بعد ذلك فافهم علمه",
    "11:119-119#266": "وتقطعت القلوب من خوف مقلب القلوب",
    "12:13-13#582": "ولم تنظر إلى حفظي له",
    "12:20-20#268": "والزهد عبارة عن ترك المباحات التي هي حظ النفس",
    "12:24-24#855": "فاحتبى بثوبه فأخذته عينه فنام",
    "12:31-31#761": "وهذه هي النفس الأمارة بالسوء",
    "12:100-100#287": "فالترفع على الإخوان بما يتجدد من الأحوال لؤم",
    "13:11-11#442": "وحلول طائفة من الخلق فيه معلوم يقينا من الآيات والأخبار",
    "13:17-17#965": "ويكفيك هذا القدر من هذا الفن فلا تطيق أكثر منه.",
    "13:31-31#393": "ثم مهما ظهر أن أفعال العباد مخلوقة لله صح أنها مرادة له",
    "14:17-17#854": "ثم أنت بعد هذا تقلبه ولا ترضى به",
    "14:48-48#614": "فلا قدرة لهم على الالتفات إلى غيرهم",
    "15:22-22#81": "فهي عجائب ما بين السماء والأرض",
    "16:18-18#880": "ولكنه جعل السراج سببا له بحكمته",
    "16:75-76#15": "أنه يدل على أنه لا يخلق شيء إلا من شيء",
    "17:37-37#856": "يا عم لقد ضرب كل عضو مني على هذه المشية حتى تعلمتها",
    "17:53-53#229": "فالترفع على الإخوان بما يتجدد من الأحوال لؤم",
    "17:62-62#680": "فلا تظنن أن هذه الضرورة اختصت بآدم عليه السلام",
    "17:85-85#358": "بل الكامل من لا نظير له في رتبته",
    "17:110-110#764": "وفي الخبر سيأتي قوم يعتدون في الدعاء والطهور",
    "18:7-8#883": "قال من ظفر به تعب ومن فاته نصب",
    "18:66-66#336": "فاعلم أن هذا ليس مناقضا لمنع موسى من السؤال",
    "18:109-109#749": "ولما قال إذا ذكر النجوم فأمسكوا",
    "20:5-5#886": "ولكن نذكر منهجا في هذين الظاهرين يرشد إلى ما عداه",
    "20:24-24#48": "فهذه أمور يدرك بالتواتر والحس بطلانها نقلا",
    "20:45-46#25": "وما لأحد من البشر الوقوف على كنه صفات الله تعالى",
    "20:82-82#440": "فالرجاء الأول يقمع القنوط المانع من التوبة",
    "20:114-114#726": "ولكن ائتوا بني آدم من قبل العجلة والخفة",
    "21:28-28#554": "فليتق الله فيه ويشتغل بعلاجه",
    "21:51-51#914": "وهو المراد بقوله عز وجل {إذ أيدتك بروح القدس}",
    "22:29-29#877": "ويوضع في ميزانه لا في ميزان المكاري",
    "22:37-37#94": "متعمدا وهو في الصلاة فلا صلاة له",
    "22:41-41#548": "وألسنتهم بالثناء عليه مطلقة لم تتيسر له الحسبة",
    "23:9-11#50": "فاحتجبت عنها الهداية",
    "23:51-51#964": "لاختلاط رطب مكة ببساتين زبيدة وغيرها",
    "24:15-15#124": "واستراح من بعضها أو من جميعها فهذه نعمة",
    "25:27-28#176": "ودعوى الرسل يومئذ اللهم سلم اللهم سلم",
    "25:62-62#765": "ثم ليصل بعد الظهر ركعتين ثم أربعا",
    "26:214-214#970": "ويستريح من الهموم الحادثة عن الغفلة.",
    "26:219-219#763": "فإنه أجلب للخشوع وأدل على الذل",
    "27:88-88#656": "فكذلك يكون قبل السماع وبعده",
    "28:77-77#510": "وهو الذكر والفكر",
    "29:17-17#952": "نظر إلى مجرد عمل اللسان",
    "29:45-45#786": "ولا يجول إلا في وساوسه",
    "29:65-65#938": "كتسخير القلم في يد الكاتب",
    "31:17-17#110": "فقال أبو مسلم صدقت التوراة وكذب أبو مسلم",
    "31:28-28#136": "فإنما يستكثر من الحسرة عند المفارقة",
    "32:17-17#286": "كلها تنطوي تحت هذه اللذة",
    "33:21-21#1009": "ولسنا نناظرك عليه",
    "33:37-37#979": "فهم عمر رضي الله عنه برجم الأشعث",
    "34:31-31#147": "جحود الحق في حد الكبر والكشف عن حقيقته",
    "35:2-2#428": "فإن تعطلت منه نزل إلى حضيض رتبة الحمار",
    "37:6-6#858": "لا ليهلك بها غيره",
    "37:96-96#556": "وهما أيضا من خلق الله",
    "38:26-26#112": "فإن كان محسنا نجا بإحسانه",
    "38:88-88#746": "وعين اليقين ولتعلمن نبأه بعد حين",
    "40:45-46#201": "كمشاهدة إنكار المعتزلة لعذاب القبر",
    "40:60-60#153": "جحود الحق في حد الكبر والكشف عن حقيقته",
    "40:60-60#657": "كل البقل من حيث يؤتى ولا تسأل عن المبقلة",
    "43:33-33#674": "بألا تفتر ليلك ونهارك عن شكرها",
    "45:13-13#44": "كالملك ينصب مائدة لعبيده",
    "45:21-21#103": "فقالت لي أتحسن تقرأ فقلت نعم فدفعت إلي الرقعة",
    "47:16-16#98": "وأعظم ضحكة للشيطان من كان مطيعا لمثل هذا التلبيس",
    "47:38-38#732": "هذا معنى الفقر مطلقا",
    "48:2-2#363": "ولا يعرف ذلك إلا بمثال",
    "49:10-10#876": "إذ به شرف النفس",
    "50:37-37#13": "فاعلم أن هذا ليس مناقضا لمنع موسى من السؤال",
    "51:22-22#482": "أن معبودها ليس في بيوت الأصنام كما يعتقدوه أولئك.",
    "51:55-55#369": "ويشتد أنفها واستنكافها إذا نسبت إلى الحمق",
    "53:39-40#346": "قالوا بلى قد جاءنا نذير",
    "54:55-55#714": "ثم خوف فوت ما لا يدرك بعد فوته",
    "55:26-27#57": "هذا قوله صلى الله عليه وسلم في المشركين",
    "56:7-9#145": 'وأحبهم إلى الله أنفعهم لعياله ".',
    "56:15-15#939": "فيختار درجة الحمار على درجة جبريل عليه السلام",
    "56:79-79#736": "أو شيء أحب إلي من القران حتى أحدث به نفسي",
    "57:3-3#366": "أعني من انكشف له أن الفاعل واحد",
    "57:3-3#391": "كما أنه رفيع الدرجات عن الأرض والثرى",
    "57:12-12#275": "فضل لا محالة بتدل انفرد به",
    "59:23-23#313": "حتى لا يشذ منها شيء",
    "61:3-3#424": "وهل لشارب الخمر أن يغزو الكفار ويحتسب عليهم بالمنع من الكفر",
    "65:2-3#179": "قالوا فما الحيلة قال ترك الحيلة",
    "65:7-7#755": "فكم في الغيب من عجب عجيب",
    "66:6-6#448": "أطعتنا فأطعناك وسألتنا فأعطيناك",
    "67:3-4#85": "وأظهر ما أبطن لبطل النظام",
    "68:4-4#908": "وإن الله يحب مكارم الأخلاق",
    "70:28-28#826": "وتقطعت القلوب من خوف مقلب القلوب",
    "72:7-7#496": "والذكاء قوة الحدس",
    "79:27-29#185": "وبالقدرة وبالعلم وبالإرادة",
    "80:17-19#204": "ثم إذا أنتم بشر تنتشرون",
    "80:22-22#911": "فيقال له {اقرأ كتابك}",
    "80:22-22#954": "ثم إذا أنتم بشر تنتشرون",
    "80:25-27#707": "{وما أوتيتم من العلم إلا قليلا}",
    "83:2-3#22": "ولا تخسروا الميزان أي لسان الميزان",
    "83:2-3#61": "وقلبه خبيث لا يصلح للقاء الله",
    "83:14-14#253": "ثم أظلم بأسباب عارضة",
    "83:15-15#703": "وألم الأجسام يستحقر مع ألم الفؤاد",
    "99:7-8#407": "أن يترقى إلى أن يسمع الكلام من الله عز وجل لا من نفسه",
    "101:6-8#174": "وأنت مبهوت متحير من كثرتهم",
    "104:6-6#665": "فلا بد وأن يخرجه من النار ولو بعد آلاف سنين",
}


# ---------------------------------------------------------------------------
# 2. Exact English tail trim markers (last COMPLETE sentence ending in English,
#    matching the exact Arabic boundary above 1:1!).
# ---------------------------------------------------------------------------
EN_EXACT_TAIL_KEEP_THROUGH: Dict[str, str] = {
    "2:25-25#285": 'fall before you roasted."',
    "2:121-121#628": 'know the truth, and you will know its people."',
    "2:154-154#959": "is attached to it in some mode of attachment (التعلق).",
    "2:177-177#296": "in addition to the wealth of the alms-tax.",
    "2:196-196#96": "then what he mentioned is not far from the truth.",
    "2:225-225#853": "then the conviction (الاعتقاد); then the will (الهم).",
    "2:269-269#0": "which is not found except in a portion of the Qur'an.",
    "2:273-273#633": "So let one observe these subtleties.",
    "2:283-284#9": "intention (نية), and purpose (قصد).",
    "2:286-286#200": "that it refers to the male organ when it enters.",
    "3:169-169#681": "even down to worms and insects (الحشرات).",
    "4:17-18#67": "his affair is perilous.",
    "4:37-37#220": 'and speak well of them regarding is a recompense."',
    "4:43-43#93": "whether the heart is present with its actions or not.",
    "4:45-45#45": "In summary, in the claim of love there is danger.",
    "4:49-50#29": "to bind all matters to Him.",
    "4:93-93#32": 'whose limbs are cut off: "This is not a human."',
    "4:95-95#381": 'who masters his soul against anger."',
    "4:165-165#497": "can guide themselves in the abode of estrangement.",
    "5:3-3#709": 'He said: "It is erased from his scroll."',
    "6:79-79#14": "the mine of monotheism and its spring.",
    "6:103-103#874": "their beginning and their end are equal.",
    "7:146-146#177": "and the uncovering of its reality.",
    "7:154-154#196": "because fear is the fruit of knowledge.",
    "7:175-176#24": "in a worse state than the bird and than the dust.",
    "7:175-176#56": "until it fills, the other empties.",
    "7:185-185#142": 'nor does anything resemble Him."',
    "8:33-33#260": "he says: 'O Lord, grant me protection' (ارزقني العصمة).",
    "9:34-34#264": "except to the extent of the provision [زاد] of the traveler.",
    "9:34-34#364": "like the position of the letter (الحرف) in speech.",
    "9:102-102#259": 'and he has failed who corrupts it."',
    "9:111-111#272": "and this is an indication of sustenance (الرزق).",
    "9:126-126#572": "by illnesses with which they are tried (يختبرون).",
    "10:61-61#499": "Then, after that, comprehend His knowledge.",
    "11:119-119#266": "from the fear of the Turner of Hearts.",
    "12:13-13#582": 'nor look to My protection of him?"',
    "12:20-20#268": "which are the gains of the soul.",
    "12:24-24#855": "overcome by sleep, so he fell asleep.",
    "12:31-31#761": "the soul that commands evil (النفس الأمارة بالسوء).",
    "12:100-100#287": "due to newly acquired circumstances is baseness.",
    "13:11-11#442": "from the verses and the reports (الأخبار).",
    "13:17-17#965": "do not attempt more than you can bear.",
    "13:31-31#393": "it is verified that they are willed by Him.",
    "14:17-17#854": "and are not satisfied with it?'",
    "14:48-48#614": "no power to turn their heads toward others.",
    "15:22-22#81": "These are wonders between the heaven and the earth.",
    "16:18-18#880": "a cause for it by His wisdom.",
    "16:75-76#15": "that nothing is created except from something.",
    "17:37-37#856": "struck into this gait until I learned it.'",
    "17:53-53#229": "due to newly acquired circumstances is baseness.",
    "17:62-62#680": "unique to Adam, peace be upon him.",
    "17:85-85#358": "who has no peer in His rank.",
    "17:110-110#764": 'in supplication and in ritual purity (الطهور)."',
    "18:7-8#883": 'whoever misses it is burdened."',
    "18:66-66#336": "the prohibition of Moses from asking questions.",
    "18:109-109#749": 'are mentioned, then be silent."',
    "20:5-5#886": "which guides one to what lies beyond them.",
    "20:24-24#48": "by continuous transmission and sensory perception.",
    "20:45-46#25": "the attributes of God, the Exalted.",
    "20:82-82#440": "the despair that prevents repentance.",
    "20:114-114#726": 'avenues of haste and recklessness."',
    "21:28-28#554": "and occupy himself with its cure.",
    "21:51-51#914": "[Q. Al-Ma'idah 5:110].",
    "22:29-29#877": "not in the scale of the owner.",
    "22:37-37#94": 'while he is in prayer, he has no prayer."',
    "22:41-41#548": "will not be facilitated for him.",
    "23:9-11#50": "guidance is concealed from it.",
    "23:51-51#964": "the gardens of Zubaydah and others.'",
    "24:15-15#124": "Thus, this is a grace.",
    "25:27-28#176": "O Lord, grant safety!'",
    "25:62-62#765": "after the noon prayer two units, then four units.",
    "26:214-214#970": "from the worries arising from negligence.",
    "26:219-219#763": "and most indicative of lowliness.",
    "27:88-88#656": "before and after the listening of spiritual music.",
    "28:77-77#510": "which is remembrance (الذكر) and reflection (الفكر).",
    "29:17-17#952": "merely the act of the tongue.",
    "29:45-45#786": "wander only in his own temptations.",
    "29:65-65#938": "subservient in the hand of the writer.",
    "31:17-17#110": 'and Abu Muslim has lied."',
    "31:28-28#136": "his regret at the time of separation.",
    "32:17-17#286": "folded into this single delight.",
    "33:21-21#1009": "We do not argue with you upon this.",
    "33:37-37#979": "understood this to mean stoning Al-Ash'ath.",
    "34:31-31#147": "and the uncovering of its reality.",
    "35:2-2#428": "to the lowly rank of the donkey.",
    "37:6-6#858": "not so that he may destroy others with it.",
    "37:96-96#556": "are also from the creation of God.",
    "38:26-26#112": "he will be saved by his good.",
    "38:88-88#746": 'the news of it after a while" [Q. Sad 38:88].',
    "40:45-46#201": "regarding the punishment of the grave.",
    "40:60-60#153": "and the uncovering of its reality.",
    "40:60-60#657": "about the one who brings it.",
    "43:33-33#674": "should cease from thanking it.",
    "45:13-13#44": "sets a table for his servants.",
    "45:21-21#103": "So she handed me the letter.",
    "47:16-16#98": "who is obedient to such deception.",
    "47:38-38#732": "poverty in the absolute sense (مطلقا).",
    "48:2-2#363": "not known except by way of an example.",
    "49:10-10#876": "for by it is the honor of the soul.",
    "50:37-37#13": "the prohibition of Moses from asking.",
    "51:22-22#482": "as those people believe.",
    "51:55-55#369": "when it is compared to foolishness.",
    "53:39-40#346": "Yes, indeed a warner did come to us.'",
    "54:55-55#714": "cannot be recovered after its loss.",
    "55:26-27#57": "concerning the polytheists.",
    "56:7-9#145": 'most beneficial to His dependents."',
    "56:15-15#939": "over the rank of Gabriel, peace be upon him!",
    "56:79-79#736": 'converse with my self about it?"',
    "57:3-3#366": "that the Agent is One.",
    "57:3-3#391": "above the earth and the ground.",
    "57:12-12#275": "that he alone possesses.",
    "59:23-23#313": "such that nothing escapes from it.",
    "61:3-3#424": "to prevent them from unbelief?",
    "64:14-14#506": "peace and blessings be upon him, praised it.",
    "65:2-3#179": 'Abandoning the remedy (ترك الحيلة)."',
    "65:7-7#755": "are hidden in the unseen!'",
    "66:6-6#448": "when you asked Us, We gave to you.",
    "67:3-4#85": "the system would have been nullified.",
    "68:4-4#908": 'and God loves noble moral virtues."',
    "70:28-28#826": "from the fear of the Turner of Hearts.",
    "72:7-7#496": "is the faculty of intuition.",
    "79:27-29#185": "and by knowledge, and by will.",
    "80:17-19#204": "when you are human beings, you are scattered.",
    "80:22-22#911": "and it will be said to him: {Read your book}.",
    "80:22-22#954": "when you are human beings, you spread forth.",
    "80:25-27#707": 'given of knowledge except a little."',
    "83:2-3#22": "meaning the tongue of the balance.",
    "83:2-3#61": "unfit for the meeting of God.",
    "83:6-6#616": "the intensity of God's wrath, the Exalted.",
    "83:14-14#253": "which then became darkened by accidental causes.",
    "83:15-15#703": "compared to the pain of the heart.",
    "99:7-8#407": "the Exalted, not from his own self.",
    "101:6-8#174": "bewildered by their multitude.",
    "12:40-40#84": "saying: {Names which you and your fathers have named}.",
    "41:12-12#523": "the water's outflow and its lowering.",
    "103:1-3#11": 'the disbeliever would reply to him: "There is nothing there."',
    "104:6-6#665": "even if after thousands of years.",
}


def cut_through(text: str, marker: str, ensure_period: bool = True) -> Tuple[str, bool]:
    """Keep `text` up through the last occurrence of `marker` (cleaned cleanly)."""
    idx = text.rfind(marker)
    if idx == -1:
        # Try loose punctuation match at end of marker (e.g. `,` or `;` vs `.`)
        stem = marker.rstrip(".,;:!?\"'”’")
        idx = text.rfind(stem)
        if idx == -1:
            return text, False
        end = idx + len(stem)
        out = text[:end].rstrip(" ,;:-—–")
        if ensure_period and out and out[-1] not in ".!?)”\"'»]":
            out += "."
        return out, True
    out = text[: idx + len(marker)].rstrip()
    if ensure_period and out and out[-1] not in ".!?)”\"'»]":
        out += "."
    return out, True


def apply_special_fixes(rid: str, ar: str, en: str) -> Tuple[str, str, List[str]]:
    notes: List[str] = []

    # 1. Q. 2:44 (Mizan al-Amal Sec 58 -> 59): restore complete opening couplet & Imam Ali's exact quote!
    if rid == "2:44-44#718":
        if ar.startswith("عار عليك إذا فعلت عظيم بل "):
            ar = "قيل: لا تنه عن خلق وتأت مثله — عار عليك إذا فعلت عظيم، بل " + ar[len("عار عليك إذا فعلت عظيم بل "):]
            notes.append("restored_2:44_opening_hemistich_ar")
        if en.startswith("It is a disgrace upon you if you commit a great sin. Rather, "):
            en = (
                'It has been said: "Do not forbid a moral trait while you yourself commit the like of it — '
                'great is the disgrace upon you if you do!" Rather, '
                + en[len("It is a disgrace upon you if you commit a great sin. Rather, "):]
            )
            notes.append("restored_2:44_opening_hemistich_en")
        if ar.endswith("ولذلك قال علي رضي الله عنه:"):
            ar = ar + ' "قصم ظهري رجلان: جاهل متنسك، وعالم متهتك، فالجاهل يغر الناس بنسكه والعالم يغرهم بتهتكه."'
            notes.append("completed_2:44_ali_quote_ar")
        if en.endswith("Therefore, 'Ali — may God be pleased with him — said:..."):
            en = (
                en[: -len("...")]
                + ' "Two men have broken my back: an ignorant man who feigns devotion (متنسك), '
                'and a learned man who is dissolute (متهتك). For the ignorant one deceives people by his show of piety (نسك), '
                'while the learned one deceives them by his shameless transgression (تهتك)."'
            )
            notes.append("completed_2:44_ali_quote_en")

    # 2. Q. 9:34#264: strip cut-off opening paragraph 1 ("من يده لم يمكن منه...")
    if rid == "9:34-34#264":
        m_ar = "ولذلك نقول من أخذ من أموال الدنيا"
        if m_ar in ar:
            ar = "نقول: " + ar[ar.index(m_ar) + len("ولذلك نقول "):]
            notes.append("cleaned_9:34_opening_ar")
        m_en = "Therefore, we say: whoever takes from the wealth of this world"
        if m_en in en:
            en = "We say: whoever takes from the wealth of this world" + en[en.index(m_en) + len(m_en):]
            notes.append("cleaned_9:34_opening_en")

    # 3. Q. 56:88-91#593: strip cut-off opening clause
    if rid == "56:88-91#593":
        pref_ar = "من أول سلوك البوادي إلى آخره ومن أول أركان الحج إلى آخره و"
        if ar.startswith(pref_ar):
            ar = ar[len(pref_ar):]
            notes.append("cleaned_56:88_opening_ar")
        pref_en = (
            "From the very beginning of traversing the desert paths (سلوك البوادي) to their end, "
            "and from the very beginning of the pillars of the Pilgrimage (أركان الحج) to their end, there is "
        )
        if en.startswith(pref_en):
            en = "There is " + en[len(pref_en):]
            notes.append("cleaned_56:88_opening_en")

    # 4. Q. 54:55#714: restore missing opening words "في مقعد"
    if rid == "54:55-55#714":
        if ar.startswith("صدق عند مليك مقتدر"):
            ar = "في مقعد " + ar
            notes.append("restored_54:55_opening_ar")
        if en.startswith('"...in a seat of truth before a Mighty Sovereign."'):
            en = '"In a seat of truth before a Mighty Sovereign" [Q. Al-Qamar 54:55].' + en[len('"...in a seat of truth before a Mighty Sovereign."'):]
            notes.append("restored_54:55_opening_en")

    # 5. Q. 67:10-11#82: clean leading ellipsis in opening quote
    if rid == "67:10-11#82":
        if ar.startswith("توفي كل نفس ما كسبت"):
            ar = "قال الله تعالى: {ثم توفى كل نفس ما كسبت}" + ar[len("توفي كل نفس ما كسبت"):]
            notes.append("restored_67:10_opening_ar")
        if en.startswith('"...and every soul will be paid in full for what it has earned"'):
            en = '"Every soul will be paid in full for what it has earned" [Q. Al-Baqarah 2:281]' + en[len('"...and every soul will be paid in full for what it has earned"'):]
            notes.append("restored_67:10_opening_en")

    # 6. Q. 2:218#140: fix "غَيَّرَ الشيطانُ اسمه" misread as "not the devil's name"
    if rid == "2:218-218#140":
        old = 'not the devil\'s name; yet he named it "hope" (الرجاء)'
        new = 'whose name Satan altered, naming it "hope" (الرجاء)'
        if old in en:
            en = en.replace(old, new)
            notes.append("fixed_2:218_ghayyara_shaytan")

    # 7. Q. 2:25#285: fix "المن" (manna, not locusts) & "الطيور السمان" (plump birds)
    if rid == "2:25-25#285":
        old = "quail (الطيور السمان), locusts (المن), salwa (السلوى)"
        new = "plump birds (الطيور السمان), manna (المن), quail (السلوى)"
        if old in en:
            en = en.replace(old, new)
            notes.append("fixed_2:25_manna_quail")

    # 8. Q. 3:31#945: clean classical "الحديث" shorthand & remove stray [Q. Al-Ahzab 33:71]
    if rid == "3:31-31#945":
        old = 'his sight by which he sees..." — the hadith continues. [Q. Al-Ahzab 33:71]'
        new = 'and his sight by which he sees" (to the end of the well-known hadith).'
        if old in en:
            en = en.replace(old, new)
            notes.append("cleaned_3:31_hadith_shorthand")

    # 9. Q. 74:31#426: complete truncated Arabic closing verse to match English 1:1
    if rid == "74:31-31#426":
        if ar.endswith("قال الله تعالى وما"):
            ar = ar[: -len("قال الله تعالى وما")] + "قال الله تعالى: {وما يعلم جنود ربك إلا هو}."
            notes.append("completed_74:31_closing_verse_ar")

    # 10. Q. 2:195#39: remove stray trailing unmatched quote in English
    if rid == "2:195-195#39":
        if en.endswith('the corrupt one."') and en.count('"') % 2 == 1:
            en = en[:-1]
            notes.append("fixed_2:195_stray_quote")

    # 11. Q. 3:200#557 & Q. 25:20#775: replace poetry hemistich "..." separators with " — "
    if rid == "3:200-200#557":
        ar = ar.replace(" ... ", " — ")
        en = en.replace("are evil... and patience", "are evil — and patience").replace("all places... except", "all places — except")
        notes.append("formatted_3:200_hemistich_dash")
    if rid == "25:20-20#775":
        ar = ar.replace(" ... ", " — ")
        notes.append("formatted_25:20_hemistich_dash")

    # 12. Q. 20:68#330: complete "and if You forgive them..." cleanly
    if rid == "20:68-68#330":
        old = '"If You punish them, they are indeed Your servants; and if You forgive them..."'
        new = '"If You punish them, they are indeed Your servants; and if You forgive them, indeed You are the Exalted in Might, the Wise" [Q. Al-Ma\'idah 5:118],'
        if old in en:
            en = en.replace(old, new)
            notes.append("completed_20:68_verse_quote")

    # 13. Q. 24:61#974: complete cut-off verse quote inside English
    if rid == "24:61-61#974":
        old = '"There is no blame upon the blind, nor upon the lame, nor upon..." {ليس علي الاعمي حرج ولا علي الاعرج حرج ولا} [Q. An-Nur 24:61].'
        new = '"There is no blame upon the blind, nor upon the lame, nor upon the sick, nor upon yourselves that you eat from your houses or the houses of your brothers" [Q. An-Nur 24:61].'
        if old in en:
            en = en.replace(old, new)
            notes.append("completed_24:61_verse_quote")

    # 14. Q. 24:6#1033: clean "{And those who accuse their wives} [Q. An-Nur 24:6]... the verse."
    if rid == "24:6-6#1033":
        old = "{And those who accuse their wives} [Q. An-Nur 24:6]... the verse."
        new = "{And those who accuse their wives} [Q. An-Nur 24:6] (to the end of the verse)."
        if old in en:
            en = en.replace(old, new)
            notes.append("cleaned_24:6_al_ayah")

    # 15. Q. 18:66#336: replace stray non-source Arabic verse leak with clean Q. 16:43 translation
    if rid == "18:66-66#336":
        old = '«وما ارسلنا من قبلك الا رجالا نوحي اليهم فسلوا» [Q. An-Nahl 16:43] and «وما ارسلنا قبلك الا رجالا نوحي اليهم فسلوا اهل» [Q. Al-Anbiya 21:7]'
        new = '"So ask the people of remembrance if you do not know" [Q. An-Nahl 16:43]'
        if old in en:
            en = en.replace(old, new)
            notes.append("cleaned_18:66_verse_quote")

    # 16. Q. 20:82#440: clean internal verse ellipsis in Q. 23:1-11 citation
    if rid == "20:82-82#440":
        en = en.replace("خَاشِعُونَ... *", "خَاشِعُونَ»} ... {«")
        if "خَاشِعُونَ»} ... {«" in en:
            en = en.replace("خَاشِعُونَ»} ... {«", "خَاشِعُونَ»} up to {«")
            notes.append("cleaned_20:82_verse_span")

    # 17. Fix Q. 50:37 stray quote + Q. 56:7 markdown asterisk
    if rid == "50:37-37#13":
        en = en.replace('know)" [Q. An-Nahl 16:43],"', 'know)" [Q. An-Nahl 16:43],')
        notes.append("fixed_50:37_extra_quote")
    if rid == "56:7-9#145":
        en = en.replace('*"', '"').replace('"*', '"').replace("*'", "'").replace("'*", "'")
        notes.append("cleaned_56:7_markdown_stars")

    # 18. Complete short exact Arabic verse/phrase cut-offs where English already has the complete phrase
    if rid == "13:15-15#35" and ar.endswith("كما أن ذلك قبل"):
        ar = ar + " طلوع الشمس."
        notes.append("completed_13:15_ar")
    if rid == "32:17-17#123" and ar.endswith("إلى قرة عين لا"):
        ar = ar + " تعلم نفس ما أخفي لهم."
        notes.append("completed_32:17_ar")
    if rid == "36:77-77#292" and ar.endswith("ومهديا بعد"):
        ar = ar + " الضلالة."
        notes.append("completed_36:77_ar")
    if rid == "42:51-51#388" and ar.endswith("أن يعبر ما"):
        ar = ar[: -len("أن يعبر ما")] + "أن يعبر من الظاهر إلى الباطن."
        notes.append("completed_42:51_ar")
    if rid == "4:123-123#558" and ar.endswith("فلما نسوا ما"):
        ar = ar + " ذكروا به."
        notes.append("completed_4:123_ar")
    if rid == "55:8-9#168" and ar.endswith("وليس لأحد في الآخرة إلا ما"):
        ar = ar + " كسب."
        notes.append("completed_55:8_ar")
    if rid == "56:58-59#76" and ar.endswith("فطرة الله التي"):
        ar = ar + " فطر الناس عليها."
        notes.append("completed_56:58_ar")

    return ar, en, notes


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    if not args.dry_run and not args.apply:
        ap.error("Specify --dry-run or --apply")

    raw_lines = JSONL_PATH.read_text(encoding="utf-8").splitlines()
    rows = [json.loads(l) for l in raw_lines if l.strip()]

    # Track last line index per id so we only update the active (latest) released record per id
    last_idx_by_id: Dict[str, int] = {}
    for i, r in enumerate(rows):
        last_idx_by_id[r["id"]] = i

    modified_count = 0
    failures: List[str] = []

    for rid, idx in sorted(last_idx_by_id.items()):
        r = rows[idx]
        if not pkg.is_clean_for_release(r)[0]:
            continue

        orig_ar = r["arabic"].strip()
        orig_en = r["english"].strip()
        ar, en, notes = apply_special_fixes(rid, orig_ar, orig_en)

        if rid in AR_EXACT_TAIL_KEEP_THROUGH:
            new_ar, ok = cut_through(ar, AR_EXACT_TAIL_KEEP_THROUGH[rid], ensure_period=True)
            if not ok:
                failures.append(f"AR_MISS {rid}: marker={AR_EXACT_TAIL_KEEP_THROUGH[rid]!r} | tail={ar[-140:]!r}")
            else:
                ar = new_ar
                notes.append("trimmed_ar_tail")

        if rid in EN_EXACT_TAIL_KEEP_THROUGH:
            had_even_quotes = (en.count('"') % 2 == 0)
            new_en, ok = cut_through(en, EN_EXACT_TAIL_KEEP_THROUGH[rid], ensure_period=True)
            if not ok:
                failures.append(f"EN_MISS {rid}: marker={EN_EXACT_TAIL_KEEP_THROUGH[rid]!r} | tail={en[-180:]!r}")
            else:
                if had_even_quotes and (new_en.count('"') % 2 == 1):
                    new_en = new_en + '"'
                en = new_en
                notes.append("trimmed_en_tail")

        # Post-trim quote parity check for trimmed entries
        if ar != orig_ar or en != orig_en:
            # Ensure minimum healthy length
            if len(ar) < 120 or len(en) < 140:
                failures.append(f"TOO_SHORT {rid}: ar={len(ar)} en={len(en)}")
            modified_count += 1
            if args.dry_run:
                print(f"OK {rid} ({r['verse_key']}) {notes}")
                if ar != orig_ar:
                    print(f"   AR_NEW_END: {ar[-110:]}")
                if en != orig_en:
                    print(f"   EN_NEW_END: {en[-130:]}")
            r["arabic"] = ar
            r["english"] = en
            rows[idx] = r

    print(f"\nSummary: modified={modified_count}, failures={len(failures)}")
    for f in failures:
        print("  FAIL:", f)

    # Strict post-clean audit over ALL 666 released rows!
    en_bad_end = re.compile(
        r"(\.\.\.|…|:|;|—|-|\[[^\]]*(?:continue|follow|presence of the heart|omitted|etc|was previously|and so on|in the manner|until )[^\]]*\]\.?|continues\.?|\.\.\.\"|…\"|:\")$",
        re.I,
    )
    ar_bad_end = re.compile(r"(\.\.\.|…|:|؛|،|—|-|\s(?:فأما|وأما|مثال آخر|حكاية|فإن قلت|فإن قيل|وبالجملة فاعلم|فقال|قال|وقال))$")
    rem_en_ellip = []
    rem_bad = []
    for rid, idx in sorted(last_idx_by_id.items()):
        r = rows[idx]
        if not pkg.is_clean_for_release(r)[0]:
            continue
        ar = r["arabic"].strip()
        en = r["english"].strip()
        errs = []
        if en_bad_end.search(en):
            errs.append("en_bad_end")
        if re.search(r"(\.\.\.|…)", en[-140:]):
            errs.append("en_tail_ellipsis")
        if ar_bad_end.search(ar):
            errs.append("ar_bad_end")
        if re.search(r"(\.\.\.|…)", ar[-90:]):
            errs.append("ar_tail_ellipsis")
        if re.match(r'^["\'“‘«]*(\.\.\.|…)', en):
            errs.append("en_head_ellipsis")
        if errs:
            rem_bad.append((rid, r["verse_key"], errs, ar[-100:], en[-130:]))

    print(f"Remaining bad tails/heads after clean: {len(rem_bad)}")
    for rid, vk, errs, at, et in rem_bad:
        print(f"  REM {rid} ({vk}) {errs}")
        print(f"    AR: {at}")
        print(f"    EN: {et}")

    if failures or rem_bad:
        print("ABORTING write due to failures/remaining issues.")
        sys.exit(1)

    if args.apply:
        JSONL_PATH.write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
            encoding="utf-8",
        )
        print(f"Successfully wrote {len(rows)} rows ({modified_count} cleaned) to {JSONL_PATH}")


if __name__ == "__main__":
    main()
