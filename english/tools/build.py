#!/usr/bin/env python3
"""
第四步（v0.38 牛津高阶双解版）：
  - 页面可见数据仅保留两个来源：课内（课本词表/课文旁注） + 牛津高阶英汉双解（english/OALDdict/oald.mdx）
  - 中国文化词（拼音）与课本专名走课本专名表 + 白名单兜底
  - ECDICT 仅在后台用于补全规则词形变化表（f）与不规则动词判定，页面不展示任何 ECDICT 释义、例句或词组
  - 彻底移除 Wiktionary 与 Tatoeba

输出：
  - english/data.js               主索引、课内释义、去重完整课本自然段（paras[]）、词组搭配、不规则动词
  - english/oald/a.js .. z.js     按首字母拆分的 26 个结构化牛津双解分片（支持线上按需加载与本地双击 file://）
  - english/extract/复核表.md      未知词人工复核记录
"""
import json
import os
import re
import sys
import urllib.request
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PARSED = os.path.join(ROOT, "extract", "parsed")
CACHE = os.path.join(HERE, "cache")
OUT_JS = os.path.join(ROOT, "data.js")
OALD_DIR = os.path.join(ROOT, "oald")
REVIEW_MD = os.path.join(ROOT, "extract", "复核表.md")

sys.path.insert(0, HERE)
from count import CULTURE_WORDS, EXTRA_ENGLISH, BOOK_ORDER, BOOK_RANK, load_ecdict
from oald import OALDDict

CACHE_URLS = {
    "ecdict.csv": "https://raw.githubusercontent.com/skywind3000/ECDICT/master/ecdict.csv",
    "TSCharacters.txt": "https://raw.githubusercontent.com/BYVoid/OpenCC/master/data/dictionary/TSCharacters.txt",
    "TSPhrases.txt": "https://raw.githubusercontent.com/BYVoid/OpenCC/master/data/dictionary/TSPhrases.txt",
}

# ECDICT exchange 代码规范：p=过去式, d=过去分词
EX_LABELS = {
    "p": "过去式",
    "d": "过去分词",
    "i": "现在分词",
    "3": "第三人称单数",
    "s": "复数",
    "r": "比较级",
    "t": "最高级",
}

# 明确不是不规则动词的误判词
NOT_IRREGULAR = {"commercialized", "daydream", "honey", "bound", "carter", "details", "ok", "grave"}

# 明确规范大小写的缩写、代词、特殊连字符/重音词与专名（覆盖默认小写）
CANONICAL_CASE = {
    # 代词与常用称谓/缩写
    "i": "I",
    "ar": "AR",
    "bce": "BCE",
    "cd": "CD",
    "ceo": "CEO",
    "cv": "CV",
    "dna": "DNA",
    "dr": "Dr",
    "dvd": "DVD",
    "elt": "ELT",
    "gm": "GM",
    "gmo": "GMO",
    "gps": "GPS",
    "ict": "ICT",
    "id": "ID",
    "mr": "Mr",
    "mrs": "Mrs",
    "ms": "Ms",
    "naacp": "NAACP",
    "ok": "OK",
    "pla": "PLA",
    "ppt": "PPT",
    "rsi": "RSI",
    "rsvp": "RSVP",
    "tv": "TV",
    "uk": "UK",
    "unesco": "UNESCO",
    "unicef": "UNICEF",
    "usa": "USA",
    "www": "WWW",
    # 混合大小写 / 连字符 / 重音专名
    "t-shirt": "T-shirt",
    "wi-fi": "Wi-Fi",
    "all-american": "all-American",
    "anglo-saxon": "Anglo-Saxon",
    "china-asean": "China-ASEAN",
    "china-us": "China-US",
    "el-rashid": "El-Rashid",
    "d'orsay": "d'Orsay",
    "xi'an": "Xi'an",
    "chang'e": "Chang'e",
    "chang'an": "Chang'an",
    "english-language": "English-language",
    "málaga": "Málaga",
    "lumière": "Lumière",
    "musée": "Musée",
    # 课本中仅作人名/地名/国家/月份/作品名出现的双大小写同形词
    "anna": "Anna",
    "atlantic": "Atlantic",
    "august": "August",
    "bill": "Bill",
    "billy": "Billy",
    "bob": "Bob",
    "brad": "Brad",
    "brazil": "Brazil",
    "carraway": "Carraway",
    "charlotte": "Charlotte",
    "china": "China",
    "cooper": "Cooper",
    "daisy": "Daisy",
    "dan": "Dan",
    "doe": "Doe",
    "guinea": "Guinea",
    "hamlet": "Hamlet",
    "harry": "Harry",
    "henry": "Henry",
    "jack": "Jack",
    "jade": "Jade",
    "jimmy": "Jimmy",
    "joe": "Joe",
    "john": "John",
    "ken": "Ken",
    "lily": "Lily",
    "mali": "Mali",
    "matt": "Matt",
    "max": "Max",
    "nick": "Nick",
    "oxford": "Oxford",
    "pacific": "Pacific",
    "peter": "Peter",
    "qin": "Qin",
    "remarkables": "Remarkables",
    "renaissance": "Renaissance",
    "roget": "Roget",
    "romeo": "Romeo",
    "sally": "Sally",
    "santa": "Santa",
    "sara": "Sara",
    "seth": "Seth",
    "shanghai": "Shanghai",
    "shotover": "Shotover",
    "smith": "Smith",
    "smithsonian": "Smithsonian",
    "stratford": "Stratford",
    "sue": "Sue",
    "tang": "Tang",
    "tom": "Tom",
    "twain": "Twain",
    "parisian": "Parisian",
}

# OALD 中存在无关小写同形异义词（如 john=厕所、tom=公猫、mali=园丁、id=本我、ms=多发性硬化），需严格只取匹配大小写条目
STRICT_CASE_OALD = {
    "am", "anna", "august", "bill", "billy", "bob", "brad", "brazil",
    "charlotte", "china", "cooper", "daisy", "dan", "doe", "gm", "guinea",
    "hamlet", "harry", "henry", "id", "jack", "jade", "jimmy", "joe", "john",
    "ken", "lily", "mali", "matt", "max", "ms", "nick", "oxford", "peter",
    "sally", "seth", "smith", "sue", "tom",
}

# 课本专名在 OALD 中误命中无关普通词/杂志（如 shanghai=诓骗、atlantic=大西洋月刊、pacific=和平的、carraway=葛缕子），跳过 OALD 走精准专名释义
SKIP_OALD_PROPER = {
    "atlantic", "pacific", "carraway",
    "shanghai", "qin", "tang", "twain", "romeo", "remarkables",
    "han", "evans", "cummins", "bowers", "martins", "hans",
}

# 中国文化词里属于普通名词（饮食/服饰/术语/汉语构词例词），保持小写；其余中国专名/地名/节日/人名首字母大写
CULTURE_LOWER_COMMON = {
    "qi", "qingtuan", "jiaozi", "zongzi", "yuanxiao", "xiaolongbao",
    "hanfu", "xiangsheng", "jinshi", "chezi", "fangzi", "lunzi", "renmin",
    "qipao", "mooncake", "kung", "tai", "tui", "shou",
}

# 牛津未收（或纯交叉引用/误命中普通词）的课本专名、地名、省区、人物名、文化词与少量派生/缩写词的干净中文兜底（绝不回退 ECDICT 脏释义）
KNOWN_FALLBACK_ZH = {
    "atlantic": ("n. / adj.", "大西洋（the Atlantic Ocean）；大西洋的", "课本专名"),
    "pacific": ("n. / adj.", "太平洋（the Pacific Ocean）；太平洋的", "课本专名"),
    "carraway": ("n.", "卡拉威（《了不起的盖茨比》叙述者尼克·卡拉威 Nick Carraway）", "课本专名"),
    "a": ("art.", "一（个）；每一", "课本词表"),
    "an": ("art.", "一（个）；每一（用于元音音素开头的词前，同 a）", "牛津高阶"),
    "am": ("v.", "是（be 的第一人称单数现在式，与 I 连用）", "牛津高阶"),
    "these": ("det. / pron.", "这些（this 的复数）", "牛津高阶"),
    "those": ("det. / pron.", "那些（that 的复数）", "牛津高阶"),
    "was": ("v.", "是（be 的第一、三人称单数过去式）", "牛津高阶"),
    "bitten": ("v.", "咬（bite 的过去分词）", "牛津高阶"),
    "id": ("n.", "身份证；身份证明", "补充"),
    "ms": ("n.", "女士（用于女子姓氏或姓名前，不指明婚否）", "补充"),
    "ar": ("n.", "增强现实（Augmented Reality）", "补充"),
    "gm": ("adj.", "转基因的（genetically modified）", "补充"),
    "ppt": ("n.", "演示文稿（PowerPoint）", "补充"),
    "floordrobe": ("n.", "「地板衣柜」（把脱下来的衣服堆在地板上，floor + wardrobe 造词）", "补充"),
    "quo": ("n.", "现状（多用于拉丁语词组 status quo 维持现状）", "补充"),
    "kung": ("n.", "功夫（kung fu）", "中国文化"),
    "che": ("n.", "车（汉语构词词根例词，见 chezi）", "中国文化"),
    "lun": ("n.", "轮（汉语构词词根例词，见 lunzi）", "中国文化"),
    "unesco": ("n.", "联合国教科文组织", "课本专名"),
    "unicef": ("n.", "联合国儿童基金会", "课本专名"),
    "yupik": ("n.", "尤皮克人；尤皮克语", "课本专名"),
    "murwillumbah": ("n.", "默威伦巴（澳大利亚地名）", "课本专名"),
    "el-rashid": ("n.", "拉希德（埃及城镇，罗塞塔石碑发现地）", "课本专名"),
    "verb-ing": ("n.", "动词 -ing 形式（现在分词 / 动名词）", "补充"),
    "to-infinitives": ("n.", "带 to 不定式（复数）", "补充"),
    "china-asean": ("n.", "中国—东盟", "课本专名"),
    "china-us": ("n.", "中美（中国—美国）", "课本专名"),
    "qipao": ("n.", "旗袍", "中国文化"),
    "mooncake": ("n.", "月饼", "中国文化"),
    "laba": ("n.", "腊八（节）", "中国文化"),
    "chongyang": ("n.", "重阳（节）", "中国文化"),
    "miao": ("n.", "苗族", "中国文化"),
    "tai": ("n.", "太极（Tai Chi）", "中国文化"),
    "tui": ("n.", "推拿（Tuina）", "中国文化"),
    "shou": ("n.", "手（汉语构词例词）", "中国文化"),
    "shanghainese": ("n. / adj.", "上海人；上海话；上海的", "中国文化"),
    # 中国城市、省区、朝代与文化地标
    "shanghai": ("n.", "上海（中国直辖市）", "课本专名"),
    "beijing": ("n.", "北京（中国首都）", "课本专名"),
    "chengdu": ("n.", "成都（四川首府）", "课本专名"),
    "changjiang": ("n.", "长江", "课本专名"),
    "dunhuang": ("n.", "敦煌（甘肃历史文化名城）", "课本专名"),
    "gansu": ("n.", "甘肃", "课本专名"),
    "guangxi": ("n.", "广西", "课本专名"),
    "guizhou": ("n.", "贵州", "课本专名"),
    "hainan": ("n.", "海南", "课本专名"),
    "hubei": ("n.", "湖北", "课本专名"),
    "hunan": ("n.", "湖南", "课本专名"),
    "ningbo": ("n.", "宁波", "课本专名"),
    "sichuan": ("n.", "四川", "课本专名"),
    "suzhou": ("n.", "苏州", "课本专名"),
    "tsinghua": ("n.", "清华（清华大学）", "课本专名"),
    "xi'an": ("n.", "西安", "课本专名"),
    "xinjiang": ("n.", "新疆", "课本专名"),
    "zhejiang": ("n.", "浙江", "课本专名"),
    "zhengzhou": ("n.", "郑州", "课本专名"),
    "zhongshan": ("n.", "中山", "课本专名"),
    "zhuang": ("n.", "壮族（广西壮族自治区）", "课本专名"),
    "qin": ("n.", "秦（秦朝 / 秦始皇 Emperor Qin Shihuang）", "课本专名"),
    "tang": ("n.", "唐（唐朝 Tang Dynasty；亦为中文姓氏「汤/唐」）", "课本专名"),
    "jin": ("n.", "晋（东晋 Eastern Jin Dynasty）", "课本专名"),
    "han": ("n.", "汉（汉朝 Han Dynasty；亦为中文姓氏「韩」）", "课本专名"),
    "kun": ("n.", "昆（昆曲 Kun opera）", "课本专名"),
    # 课本出现的中外历史文化名人与作家/科学家/艺术家
    "confucius": ("n.", "孔子", "课本专名"),
    "shakespeare": ("n.", "莎士比亚（英国剧作家）", "课本专名"),
    "picasso": ("n.", "毕加索（西班牙画家）", "课本专名"),
    "mozart": ("n.", "莫扎特（奥地利作曲家）", "课本专名"),
    "amadeus": ("n.", "阿玛迪乌斯（莫扎特中间名）", "课本专名"),
    "wolfgang": ("n.", "沃尔夫冈（莫扎特名）", "课本专名"),
    "einstein": ("n.", "爱因斯坦（物理学家）", "课本专名"),
    "mandela": ("n.", "曼德拉（南非前总统）", "课本专名"),
    "planck": ("n.", "普朗克（德国物理学家）", "课本专名"),
    "nobel": ("n.", "诺贝尔（诺贝尔奖）", "课本专名"),
    "napoleon": ("n.", "拿破仑", "课本专名"),
    "archimedes": ("n.", "阿基米德（古希腊数学家、物理学家）", "课本专名"),
    "fleming": ("n.", "弗莱明（发现青霉素的科学家）", "课本专名"),
    "hawthorne": ("n.", "霍桑（美国作家）", "课本专名"),
    "wordsworth": ("n.", "华兹华斯（英国诗人）", "课本专名"),
    "shelley": ("n.", "雪莱（英国诗人）", "课本专名"),
    "austen": ("n.", "奥斯汀（英国作家简·奥斯汀）", "课本专名"),
    "asimov": ("n.", "阿西莫夫（科幻作家）", "课本专名"),
    "rowling": ("n.", "罗琳（《哈利·波特》作者）", "课本专名"),
    "leonardo": ("n.", "列奥纳多（达·芬奇）", "课本专名"),
    "vinci": ("n.", "芬奇（达·芬奇 Leonardo da Vinci）", "课本专名"),
    "amundsen": ("n.", "阿蒙森（挪威极地探险家）", "课本专名"),
    "roald": ("n.", "罗尔德（人名，探险家阿蒙森名）", "课本专名"),
    "rosa": ("n.", "罗莎（罗莎·帕克斯 Rosa Parks）", "课本专名"),
    "luther": ("n.", "路德（马丁·路德·金）", "课本专名"),
    "marco": ("n.", "马可（马可·波罗）", "课本专名"),
    "marconi": ("n.", "马可尼（无线电发明家）", "课本专名"),
    "wagner": ("n.", "瓦格纳（德国作曲家）", "课本专名"),
    "braque": ("n.", "布拉克（法国立体派画家）", "课本专名"),
    "pablo": ("n.", "巴勃罗（毕加索名）", "课本专名"),
    "dumas": ("n.", "仲马（法国作家大仲马 Alexandre Dumas）", "课本专名"),
    "rubens": ("n.", "鲁本斯（佛兰德斯画家 Peter Paul Rubens）", "课本专名"),
    "twain": ("n.", "吐温（美国作家马克·吐温 Mark Twain）", "课本专名"),
    "romeo": ("n.", "罗密欧（莎士比亚戏剧《罗密欧与朱丽叶》主角）", "课本专名"),
    "hans": ("n.", "汉斯（男子名，见 Hans Christian Andersen 等）", "课本专名"),
    "mansfield": ("n.", "曼斯菲尔德（新西兰短篇小说家 Katherine Mansfield）", "课本专名"),
    "leacock": ("n.", "里柯克（加拿大幽默作家 Stephen Butler Leacock）", "课本专名"),
    "lowry": ("n.", "洛瑞（英国画家 L. S. Lowry / 曼彻斯特洛瑞艺术中心）", "课本专名"),
    "pritchard": ("n.", "普里查德（发明家 Michael Pritchard）", "课本专名"),
    "lazenby": ("n.", "拉赞贝（演员 George Lazenby）", "课本专名"),
    "autrey": ("n.", "奥特里（地铁救人英雄 Wesley Autrey）", "课本专名"),
    "wesley": ("n.", "韦斯利（男子名，见 Wesley Autrey）", "课本专名"),
    "tao": ("n.", "陶（东晋诗人陶渊明 / 陶潜 Tao Qian）", "课本专名"),
    "qian": ("n.", "潜（陶潜 Tao Qian）", "课本专名"),
    "xuan": ("n.", "玄（唐代高僧玄奘 Xuan Zang）", "课本专名"),
    "guo": ("n.", "郭（中文姓氏，见《流浪地球》导演郭帆 Guo Fan）", "课本专名"),
    "jing": ("n.", "京（人名，见演员吴京 Wu Jing）", "课本专名"),
    "yao": ("n.", "姚（中文姓氏，见篮球运动员姚明 Yao Ming）", "课本专名"),
    "teng": ("n.", "滕（中文姓氏，见马拉松跑者滕丽君 Teng Lijun）", "课本专名"),
    # 课文人物与常见中外人名/姓氏
    "aileen": ("n.", "艾琳（女子名）", "课本专名"),
    "ariel": ("n.", "阿里尔 / 爱丽儿（人名）", "课本专名"),
    "bai": ("n.", "白（中文姓氏，见 Bai Bo）", "课本专名"),
    "bowers": ("n.", "鲍尔斯（姓氏）", "课本专名"),
    "brady": ("n.", "布雷迪（姓氏，见欧·亨利小说 'Big Joe' Brady's）", "课本专名"),
    "bruno": ("n.", "布鲁诺（男子名，见机器人创始人 Bruno Maisonnier）", "课本专名"),
    "carlos": ("n.", "卡洛斯（男子名）", "课本专名"),
    "carterets": ("n.", "卡特雷特群岛（巴布亚新几内亚岛屿）", "课本专名"),
    "chen": ("n.", "陈（中文姓氏，见 Li Chen）", "课本专名"),
    "cowley": ("n.", "考利（地名/街道名，见 Cowley Road）", "课本专名"),
    "cummins": ("n.", "卡明斯（姓氏）", "课本专名"),
    "davies": ("n.", "戴维斯（姓氏）", "课本专名"),
    "evans": ("n.", "埃文斯（姓氏）", "课本专名"),
    "fels": ("n.", "费尔斯（人名/姓氏）", "课本专名"),
    "hawke": ("n.", "霍克（姓氏/街名，见 Hawke Street）", "课本专名"),
    "hebe": ("n.", "赫柏 / 希比（女子名）", "课本专名"),
    "hua": ("n.", "华（中文人名，见李华 Li Hua）", "课本专名"),
    "hui": ("n.", "慧 / 辉（中文人名，见 Zhang Hui）", "课本专名"),
    "hutchins": ("n.", "哈钦斯（姓氏）", "课本专名"),
    "hymers": ("n.", "海默斯（姓氏）", "课本专名"),
    "inga": ("n.", "英加（女子名）", "课本专名"),
    "jez": ("n.", "杰兹（男子名）", "课本专名"),
    "jia": ("n.", "佳 / 嘉（中文人名，见 Zhang Jia）", "课本专名"),
    "jie": ("n.", "杰 / 洁（中文人名，见 Li Jie）", "课本专名"),
    "jose": ("n.", "乔丝 / 何塞（人名，见《园会》人物 Jose）", "课本专名"),
    "kang": ("n.", "康（中文姓氏，见 Mrs Kang）", "课本专名"),
    "kara": ("n.", "卡拉（女子名）", "课本专名"),
    "laurie": ("n.", "劳里（人名，见《园会》人物 Laurie）", "课本专名"),
    "lili": ("n.", "丽丽（中文人名）", "课本专名"),
    "lin": ("n.", "林（中文姓氏，见 Lin Yi）", "课本专名"),
    "liu": ("n.", "刘（中文姓氏，见 Liu Wei / Liu Cixin）", "课本专名"),
    "mabel": ("n.", "梅布尔（女子名，曼德拉之妹）", "课本专名"),
    "martins": ("n.", "马丁斯（姓氏）", "课本专名"),
    "mei": ("n.", "梅 / 美（中文人名，见 Li Mei）", "课本专名"),
    "ming": ("n.", "明（中文人名，见 Li Ming / Yao Ming）", "课本专名"),
    "sheridan": ("n.", "谢里丹（姓氏，见《园会》人物 Mrs Sheridan）", "课本专名"),
    "wang": ("n.", "王（中文姓氏，见 Wang Wei）", "课本专名"),
    "wei": ("n.", "伟 / 薇（中文人名，见 Liu Wei / Wang Wei）", "课本专名"),
    "willis": ("n.", "威利斯（芝加哥威利斯大厦 Willis Tower）", "课本专名"),
    "xiao": ("n.", "晓 / 肖（中文人名，见 Zhang Xiao）", "课本专名"),
    "xin": ("n.", "欣 / 新（中文人名，见 Zhang Xin）", "课本专名"),
    "zhang": ("n.", "张（中文姓氏，见 Zhang Min / Zhang Hui）", "课本专名"),
    "zhao": ("n.", "赵（中文姓氏，见 Zhao Ping）", "课本专名"),
    "zhen": ("n.", "珍 / 真（中文人名，见 Li Zhen）", "课本专名"),
    "zhou": ("n.", "周（中文姓氏，见 Zhou Nan）", "课本专名"),
    # 世界著名城市、古迹与地理专名
    "rome": ("n.", "罗马（意大利首都）", "课本专名"),
    "angeles": ("n.", "洛杉矶（Los Angeles）", "课本专名"),
    "athens": ("n.", "雅典（希腊首都）", "课本专名"),
    "cairo": ("n.", "开罗（埃及首都）", "课本专名"),
    "angkor": ("n.", "吴哥（柬埔寨古迹吴哥窟）", "课本专名"),
    "wat": ("n.", "吴哥窟（Angkor Wat）", "课本专名"),
    "bengal": ("n.", "孟加拉", "课本专名"),
    "lanka": ("n.", "斯里兰卡（Sri Lanka）", "课本专名"),
    "papua": ("n.", "巴布亚（巴布亚新几内亚）", "课本专名"),
    "zealand": ("n.", "新西兰（New Zealand）", "课本专名"),
    "bondi": ("n.", "邦代海滩（悉尼）", "课本专名"),
    "rosetta": ("n.", "罗塞塔（罗塞塔石碑）", "课本专名"),
    "trafalgar": ("n.", "特拉法加（伦敦特拉法加广场）", "课本专名"),
    "tate": ("n.", "泰特（伦敦泰特美术馆）", "课本专名"),
    "downton": ("n.", "唐顿（《唐顿庄园》）", "课本专名"),
    "covent": ("n.", "考文特（伦敦考文特花园）", "课本专名"),
    "chawton": ("n.", "乔顿（英国村镇，简·奥斯汀故居）", "课本专名"),
    "salford": ("n.", "索尔福德（英国城市）", "课本专名"),
    "transkei": ("n.", "特兰斯凯（南非地名）", "课本专名"),
    "rivonia": ("n.", "里沃尼亚（南非地名）", "课本专名"),
    "robben": ("n.", "罗本岛（南非）", "课本专名"),
    "aztec": ("n. / adj.", "阿兹特克人；阿兹特克的", "课本专名"),
    "sami": ("n.", "萨米人（北欧原住民）", "课本专名"),
    "remarkables": ("n.", "卓越山脉（新西兰 The Remarkables）", "课本专名"),
    # 少量牛津未收的普通英语派生词/文化借词
    "parisian": ("adj. / n.", "巴黎的；巴黎人", "补充"),
    "birdlife": ("n.", "鸟类；鸟类生态", "补充"),
    "wishful": ("adj.", "一厢情愿的；渴望的", "补充"),
    "unteachable": ("adj.", "教不会的；不可教的", "补充"),
    "unready": ("adj.", "未准备好的", "补充"),
    "unlighted": ("adj.", "未点亮的；无照明的", "补充"),
    "tandoor": ("n.", "印度泥炉", "补充"),
    "neology": ("n.", "新词造法；新词学", "补充"),
    "don'ts": ("n.", "禁忌；不可做的事（do's and don'ts）", "补充"),
    "picador": ("n.", "斗牛长矛手", "补充"),
    "demoiselles": ("n.", "少女们（法语，见毕加索名画《亚维农的少女》Les Demoiselles d'Avignon）", "课本专名"),
    "beadle": ("n.", "教区执事；大学礼仪官（课文人物姓氏 Beadle）", "补充"),
    "endorphin": ("n.", "内啡肽", "补充"),
    "calory": ("n.", "卡路里（同 calorie）", "补充"),
    "adopter": ("n.", "采用者；收养人", "补充"),
    "attractiveness": ("n.", "吸引力；魅力", "补充"),
    "commercialization": ("n.", "商业化", "补充"),
    "computing": ("n.", "计算；计算机技术", "补充"),
    "conferencing": ("n.", "召开会议（如 video conferencing 视频会议）", "补充"),
    "songlines": ("n.", "歌之径（澳大利亚原住民以歌传述的祖灵之路）", "课本专名"),
    "icefalls": ("n.", "冰瀑（icefall 的复数）", "课文旁注"),
}

# 明确需要从词表里剔除的 PDF 残破排版碎片
PDF_JUNK_WORDS = {
    "afe", "ame", "caf", "clon", "ead", "eas", "eff", "em-and", "erp", "exc",
    "ight", "lis", "ma", "mus", "laga", "lumi", "nema", "ome", "oon",
    "ost", "ould", "panick", "prehension", "ruine", "tak", "wri",
}

# 精简中国文化词释义（使用者反馈：拼音中国文化词一看就懂，保持简洁清爽）
CONCISE_CULTURE_ZH = {
    "qi": "气（中国传统哲学与太极概念）",
    "qingtuan": "青团",
    "jiaozi": "饺子",
    "zongzi": "粽子",
    "yuanxiao": "元宵；汤圆",
    "xiaolongbao": "小笼包",
    "hanfu": "汉服",
    "xiangsheng": "相声",
    "beidou": "北斗（卫星导航系统）",
    "yutu": "玉兔（月球车 / 神话）",
    "queqiao": "鹊桥（中继卫星 / 七夕）",
    "chang'e": "嫦娥（探月工程 / 神话）",
    "mogao": "莫高（敦煌莫高窟）",
    "qomolangma": "珠穆朗玛峰",
    "qingming": "清明（节）",
    "hongcun": "宏村",
    "chang'an": "长安",
    "hanshi": "寒食（节）",
    "mozi": "墨子",
    "jinshi": "进士",
    "chongming": "崇明",
    "kunshan": "昆山",
    "taxkorgan": "塔什库尔干",
    "nanhu": "南湖",
    "nanning": "南宁（广西壮族自治区首府）",
    "longping": "隆平（袁隆平）",
    "luogeng": "罗庚（华罗庚）",
    "cixin": "慈欣（刘慈欣）",
    "xianzu": "显祖（汤显祖）",
    "shangyin": "商隐（李商隐）",
    "zitui": "子推（介子推）",
    "xinghua": "杏花（杏花楼）",
    "peijian": "培建（叶培建）",
    "chezi": "车子（汉语构词例词）",
    "fangzi": "房子（汉语构词例词）",
    "lunzi": "轮子（汉语构词例词）",
    "renmin": "人民（汉语例词）",
}


class SimpleT2S:
    """基于 OpenCC 官方 TSPhrases.txt + TSCharacters.txt 的纯 Python 繁转简转换器（零第三方依赖）。"""

    def __init__(self, cache_dir):
        self.phrases = {}
        self.max_plen = 1
        self.chars = {}
        simp_targets = set()
        with open(os.path.join(cache_dir, "TSPhrases.txt"), encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or "\t" not in line:
                    continue
                k, v = line.split("\t", 1)
                self.phrases[k] = v.split(" ")[0]
                if len(k) > self.max_plen:
                    self.max_plen = len(k)
        with open(os.path.join(cache_dir, "TSCharacters.txt"), encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or "\t" not in line:
                    continue
                k, v = line.split("\t", 1)
                cands = v.split(" ")
                self.chars[k] = cands[0]
                for c in cands:
                    simp_targets.add(c)
        self.strict_trad = set(self.chars.keys()) - simp_targets

    def convert(self, text):
        if not text:
            return text
        out = []
        i = 0
        n = len(text)
        while i < n:
            matched = False
            for L in range(min(self.max_plen, n - i), 1, -1):
                seg = text[i:i + L]
                if seg in self.phrases:
                    out.append(self.phrases[seg])
                    i += L
                    matched = True
                    break
            if not matched:
                ch = text[i]
                out.append(self.chars.get(ch, ch))
                i += 1
        return "".join(out)


def ensure_cache():
    os.makedirs(CACHE, exist_ok=True)
    for fn, url in CACHE_URLS.items():
        p = os.path.join(CACHE, fn)
        if not os.path.exists(p):
            print(f"正在下载 {fn} ...")
            urllib.request.urlretrieve(url, p)


def parse_exchange(ex_str):
    out = {}
    if not ex_str:
        return out
    for part in ex_str.split("/"):
        if ":" in part:
            k, v = part.split(":", 1)
            if k in EX_LABELS and v:
                out[k] = v
    return out


def is_regular_ed(base, form):
    b = base.lower()
    f = form.lower()
    if f == b + "ed":
        return True
    if b.endswith("e") and f == b + "d":
        return True
    if b.endswith("y") and len(b) >= 2 and b[-2] not in "aeiou" and f == b[:-1] + "ied":
        return True
    if len(b) >= 2 and b[-1] not in "aeiouwxy" and f == b + b[-1] + "ed":
        return True
    if b.endswith("c") and f == b + "ked":
        return True
    return False


def split_sentences(para_text):
    protected = re.sub(
        r"\b(Mr|Mrs|Ms|Dr|St|Prof|vs|etc|e\.g|i\.e|a\.m|p\.m|U\.S|U\.K)\.",
        lambda m: m.group(1) + "\x02",
        para_text,
    )
    marked = re.sub(r'([.!?]["”’\)]?)\s+(?=[A-Z“"‘\(0-9])', "\\1\x01", protected)
    return [p.replace("\x02", ".").strip() for p in marked.split("\x01") if p.strip()]


def is_proper_sentence(s):
    s = s.strip()
    if len(s) < 22:
        return False
    if not re.search(r'[.!?…]["”’\)]?$', s):
        return False
    if not re.match(r'^(?:[A-Z“"‘\(]|\d+\s+[A-Z“"‘])', s):
        return False
    if len(re.findall(r"[A-Za-z]+", s)) < 5:
        return False
    return True


def norm_en_quotes(s):
    """统一英文弯引号/弯撇号为半角 ASCII ' 与 \"，并清除零宽字符与异常空白。"""
    if not s:
        return s
    s = re.sub(r"[\u200b-\u200f\ufeff]", "", s)
    s = re.sub(r"[\u00a0\u2000-\u200a\u202f\u3000]", " ", s)
    return s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')


def clean_para_text(s):
    """清理课文自然段里的弯引号、零宽字符、中英混排残缺括号及段落/空号数字与单词粘连（保留 1st/2nd/3rd/4th/10km 等）。"""
    s = norm_en_quotes((s or "").strip())
    s = re.sub(r"（([^）)]+)\)", r"（\1）", s)
    s = re.sub(r"\(([^）(]+)）", r"（\1）", s)
    s = re.sub(
        r"(?<![A-Za-zÀ-ÿ0-9])(\d+)(?!(?:st|nd|rd|th|am|pm|km|kg|cm|mm|ml|gb|mb|hz|db|px)\b)([A-Za-zÀ-ÿ]{3,})",
        r"\1 \2",
        s,
        flags=re.I,
    )
    return re.sub(r"[ \t]{2,}", " ", s).strip()


def build_textbook_para_index(body, proper_list, word_set, forms_to_lemmas):
    paras_store = []
    para_key_to_id = {}

    def intern_para(text, loc, rd):
        key = (loc, text)
        if key in para_key_to_id:
            return para_key_to_id[key]
        pid = len(paras_store)
        paras_store.append({"t": text, "loc": loc, "rd": 1 if rd else 0})
        para_key_to_id[key] = pid
        return pid

    best = defaultdict(list)

    def try_add(lm, prio, pid, sent_str):
        lst = best[lm]
        if any(x[1] == pid for x in lst):
            return
        score = (prio, abs(len(sent_str) - 90))
        if len(lst) < 2:
            lst.append((score, pid, sent_str))
            lst.sort(key=lambda x: x[0])
        elif score < lst[-1][0]:
            lst[-1] = (score, pid, sent_str)
            lst.sort(key=lambda x: x[0])

    for page in body:
        bk, u, pg = page["book"], page["unit"], page["page"]
        for p_obj in page["paras"]:
            txt = clean_para_text(p_obj["text"] if isinstance(p_obj, dict) else p_obj)
            is_rd = p_obj.get("reading", False) if isinstance(p_obj, dict) else False
            pg_span = p_obj.get("page_span") if isinstance(p_obj, dict) else None
            loc = f"{bk}-U{u} p.{pg_span or pg}"
            if len(txt) < 24:
                continue
            sents = split_sentences(txt)
            is_instr_para = bool(re.match(
                r"^(?:\d+\s+(?:Read|Listen|Discuss|Work|Match|Complete|Choose|Answer|Look|Study|Write|Tick|Circle|Below)|"
                r"Work in |Read the |Listen |Discuss |Complete |Match |Choose |Answer |Look at |Study |Write |Tick |Circle )",
                txt,
            ))
            for sent in sents:
                if not is_proper_sentence(sent):
                    continue
                if is_rd:
                    prio = 0
                elif not is_instr_para and len(txt) >= 55:
                    prio = 1
                elif not is_instr_para:
                    prio = 2
                else:
                    prio = 3

                toks = set(t.lower() for t in re.findall(r"(?<![0-9A-Za-zÀ-ÿ])[A-Za-zÀ-ÿ]+(?:['-][A-Za-zÀ-ÿ]+)*", sent))
                for t in list(toks):
                    if t.endswith("'s"):
                        toks.add(t[:-2])
                matched_lms = set()
                for t in toks:
                    if t in word_set:
                        matched_lms.add(t)
                    if t in forms_to_lemmas:
                        for lm in forms_to_lemmas[t]:
                            matched_lms.add(lm)
                if matched_lms:
                    pid = intern_para(txt, loc, is_rd)
                    for lm in matched_lms:
                        try_add(lm, prio, pid, sent)

    proper_by_tok = defaultdict(list)
    for pr in proper_list:
        nm = norm_en_quotes(pr["name"])
        for t in re.findall(r"[A-Za-zÀ-ÿ]+(?:['-][A-Za-zÀ-ÿ]+)*", nm):
            tl = t.lower()
            proper_by_tok[tl].append(pr)
            if tl in forms_to_lemmas:
                for lm in forms_to_lemmas[tl]:
                    proper_by_tok[lm].append(pr)

    refs = {}
    missing = word_set - set(best.keys())
    if missing:
        for lm in list(missing):
            if lm in proper_by_tok:
                pr = proper_by_tok[lm][0]
                refs[lm] = [{
                    "ref": f"{norm_en_quotes(pr['name'])}（{pr['zh']}）",
                    "loc": f"{pr['book']}-U{pr['unit']} 专名/标题",
                    "kind": "title",
                }]
                missing.discard(lm)
    if missing:
        for page in body:
            bk, u, pg = page["book"], page["unit"], page["page"]
            loc = f"{bk}-U{u} p.{pg}"
            for p_obj in page["paras"]:
                txt = clean_para_text(p_obj["text"] if isinstance(p_obj, dict) else p_obj)
                toks = set(t.lower() for t in re.findall(r"(?<![0-9A-Za-zÀ-ÿ])[A-Za-zÀ-ÿ]+(?:['-][A-Za-zÀ-ÿ]+)*", txt))
                for t in list(toks):
                    if t.endswith("'s"):
                        toks.add(t[:-2])
                for t in toks:
                    cands = []
                    if t in missing:
                        cands.append(t)
                    if t in forms_to_lemmas:
                        for lm in forms_to_lemmas[t]:
                            if lm in missing:
                                cands.append(lm)
                    for lm in cands:
                        refs[lm] = [{
                            "ref": txt[:140],
                            "loc": f"{loc}（非完整句/表格项）",
                            "kind": "table",
                        }]
                        missing.discard(lm)

    used_pids = sorted({pid for lst in best.values() for _, pid, _ in lst})
    remap = {old: new for new, old in enumerate(used_pids)}
    compact_paras = [paras_store[old] for old in used_pids]

    tx_out = {}
    for lm, lst in best.items():
        tx_out[lm] = [{"pid": remap[pid], "s": sent} for _, pid, sent in lst]
    for lm, rlist in refs.items():
        if lm not in tx_out:
            tx_out[lm] = rlist

    print(f"课本完整自然段去重入库：{len(compact_paras)} 段（覆盖 {len(best)} 词；另有 {len(refs)} 词仅见于标题/表格）")
    return compact_paras, tx_out


def shard_bucket(word):
    c = word[0].lower() if word else "a"
    return c if "a" <= c <= "z" else "a"


def write_review_md(unknowns):
    lines = [
        "# 英语提取 · 人工复核表（v0.42）",
        "",
        "七本教材正文经坐标重建与逐篇通读校对后，词典及白名单之外的剩余词条如下。",
        f"合计剩余：**{len(unknowns)}** 条。",
        "",
        "| 词 | 次数 | 首次出现 | 大写比例 | 处置 | 备注 |",
        "|---|---:|---|---:|---|---|",
    ]
    for u in unknowns:
        w = u["word"]
        if u["upper_ratio"] >= 0.8 and w not in ("kwl", "helpfindkara"):
            action = "暂扔（人物/地名）"
            note = "练习/课文中的人物名或未注专名"
        elif w == "neighourhood":
            action = "扔（课本错印）"
            note = "原文漏拼了 b（neighbourhood）"
        elif w in ("kwl", "helpfindkara"):
            action = "扔（标签/缩写）"
            note = "KWL 学习表 / 社交话题标签"
        else:
            action = "扔（断词碎片）"
            note = "PDF 特殊排版碎片"
        lines.append(f"| `{w}` | {u['count']} | {u['first']} | {u['upper_ratio']} | {action} | {note} |")

    with open(REVIEW_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def clean_tb_en(en_raw):
    """清理课本词表英文释义里的 PDF 乱码音标残留与弯引号，并在词性切换处（n./v./adj./adv.）补规范分号。"""
    s = norm_en_quotes((en_raw or "").strip())
    if not s:
        return ""
    # 清除词表里从第二词性音标混入的旧版字体乱码（如 GrCdZuRt/、Ik9spO:t/、CdvRkeIt/、kRn9trCkt/ 与句首 /）
    s = re.sub(r"\s+[A-Za-z0-9:ˈˌəæɑɔɪʊʌʃʒθðŋ]+/(?=\s*(?:n|v|adj|adv|prep|conj|pron|det)\.)", "", s)
    s = re.sub(r"^/\s*", "", s)
    # 仅在明确词性切换处补分号（绝不在单句内部误插分号）
    s = re.sub(r"(?<=[a-z\.\)])\s+((?:n|v|adj|adv|prep|conj|pron|det)\.\s+)", r"; \1", s)
    return re.sub(r"\s+", " ", s).strip()


def clean_cjk_spaces(s):
    """清除 PDF 断行遗留的中文词内多余空格与异常空白（如 量 子 -> 量子、导 航 -> 导航）。"""
    if not s:
        return s
    s = re.sub(r"[\u200b-\u200f\ufeff]", "", s)
    s = re.sub(r"[\u00a0\u2000-\u200a\u202f\u3000]", " ", s)
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r"([\u4e00-\u9fff])\s+([\u4e00-\u9fff])", r"\1\2", s)
    return re.sub(r"\s+", " ", s).strip()


def clean_tb_zh(zh_raw, w=""):
    """清理课本词表/旁注中文释义里的乱码音标、错位词性分号、孤立前引号及已知 PDF 截断条目。"""
    if w == "depeople":
        return "古语，前缀 de-，表示“去掉；除掉”，例如：deforestation（砍伐森林）。depeople 的意思是“减少（某地）人口”，文中指“（因黑夜和风雨而）空无一人”。"
    s = clean_cjk_spaces(zh_raw or "")
    if not s:
        return ""
    # 清除 premier 词表里从前一条英释尾端串入的孤立右引号 ”
    if s.startswith(("”", "’")) and s.count("“") < s.count("”"):
        s = s.lstrip("”’ ").strip()
    # 修正 AR 旁注中音标与单词粘连 /ɔːɡˈmentɪd/reality -> /ɔːɡˈmentɪd/ reality
    s = re.sub(r"(/[a-zɪʊʌəæɑɔɒɛɜːˈˌɡŋʃʒθðː]+/)([A-Za-z])", r"\1 \2", s)
    s = re.sub(r"\s*/[A-Za-z0-9:;ˈˌəæɑɔɪʊʌʃʒθðŋ]+/\s*(n|v|vt|vi|adj|adv|prep|conj|pron|det|num|excl|aux|phr)[；;.]?\s*", r"；\1. ", s)
    s = re.sub(r"([^\s；;])\s+(n|v|vt|vi|adj|adv|prep|conj|pron|det|num|excl|aux|phr)\s*[;；]\s*", r"\1；\2. ", s)
    s = re.sub(r"^(n|v|vt|vi|adj|adv|prep|conj|pron|det|num|excl|aux|phr)\s*[;；]\s*", r"\1. ", s)
    s = re.sub(r"[；;]{2,}", "；", s)
    return re.sub(r"\s+", " ", s).strip()


def clean_tb_pos_zh(pos_raw, zh_raw, w=""):
    """把课本旁注里粘在词性后的括号限定说明（如 `n. ( 公园中的)`、`n. ( 旧式)`、`adj. (spoken)`）干净移入中文释义开头。"""
    p = clean_cjk_spaces(pos_raw or "")
    z = clean_tb_zh(zh_raw, w)
    m = re.match(r"^([a-z./ ]+?)\s*[(（]\s*([^)）]+?)\s*[)）]\s*$", p)
    if m:
        p = m.group(1).strip()
        note = clean_cjk_spaces(m.group(2))
        if note and note not in z:
            z = f"（{note}）{z}"
    return p, z


def clean_proper_zh(zh_raw):
    """清理课本专名表里双栏粘连出的第二条专名（如 Daming 粘进 Belt and Road、QUESS 粘进 Mozi）、异常空白与中文断字空格。"""
    s = re.sub(r"[\u200b-\u200f\ufeff]", "", zh_raw or "")
    # 先剥离 PDF 双栏同行拼进来的第二条专名（常以 \u2002 或中文后紧跟英文专名/大写标题起始）
    s = re.sub(r"\s+(?:the [A-Z]|FAST\b|Mozi\b|Marshall\b|Outstanding\b|“The\b).*$", "", s).strip()
    s = clean_cjk_spaces(s)
    return s


def resolve_display_word(w, x, oald_hws, proper_case_map, is_proper_fallback):
    """
    判定单词的规范展示大小写（保留人名、国名、国籍、语言、地名、月份、星期、节日、缩写与代词 I 的标准大写；
    绝不把仅因标题/句首大写出现的普通词错误大写）。
    """
    if w in CANONICAL_CASE:
        return CANONICAL_CASE[w]
    if w in CULTURE_WORDS:
        if w in CULTURE_LOWER_COMMON:
            return w
        return w[0].upper() + w[1:]
    if oald_hws:
        # 若 OALD 中该词所有合法词头均为大写（无任何小写普通词头），直接采用牛津规范写法
        if all(h != w for h in oald_hws):
            return oald_hws[0]
        return w
    # 无牛津条目：优先看是否专名/人名/地名（含课本专名表与 KNOWN_FALLBACK_ZH 中标为「课本专名」者）
    if is_proper_fallback:
        if w in proper_case_map:
            return proper_case_map[w]
        mc = x.get("mid_case") or {}
        ac = x.get("all_case") or {}
        for d_case in (mc, ac):
            for tok, _c in d_case.items():
                if tok.lower() == w and tok != w:
                    return tok
        return w[0].upper() + w[1:]
    return w


def main():
    ensure_cache()
    t2s = SimpleT2S(CACHE)
    # ECDICT 仅在后台用于补全规则词形变化表（f）与不规则动词判定，绝不输出到任何可见释义/例句/词组
    D, _lemma_map = load_ecdict()
    od = OALDDict()

    body = json.load(open(os.path.join(PARSED, "body.json"), encoding="utf-8"))
    vocab = json.load(open(os.path.join(PARSED, "vocab.json"), encoding="utf-8"))
    glosses = json.load(open(os.path.join(PARSED, "glosses.json"), encoding="utf-8"))
    proper = json.load(open(os.path.join(PARSED, "proper_nouns.json"), encoding="utf-8"))
    stats_all = json.load(open(os.path.join(PARSED, "word_stats.json"), encoding="utf-8"))
    phrases_raw = json.load(open(os.path.join(PARSED, "phrases.json"), encoding="utf-8"))
    unknowns = json.load(open(os.path.join(PARSED, "unknown_review.json"), encoding="utf-8"))

    # 过滤明确 PDF 排版残破碎片（仅保留真正课本词，剔除的词记录在日志）
    stats = [x for x in stats_all if x["word"] not in PDF_JUNK_WORDS]
    removed_junk = [x["word"] for x in stats_all if x["word"] in PDF_JUNK_WORDS]
    print(f"剔除 PDF 残破碎片 {len(removed_junk)} 个：{removed_junk}")

    vocab_idx = {}
    for v in vocab["words"]:
        lw = v["word"].lower()
        if lw not in vocab_idx:
            vocab_idx[lw] = v
    gloss_idx = {}
    for g in glosses:
        lw = g["word"].lower()
        if lw not in gloss_idx:
            gloss_idx[lw] = g
    proper_full = {}
    proper_parts = {}
    proper_case_map = {}
    for p in proper:
        nm = norm_en_quotes(p["name"])
        p_clean = dict(p, name=nm, zh=clean_proper_zh(p["zh"]))
        proper_full[nm.lower()] = p_clean
        for tok in re.findall(r"[A-Za-zÀ-ÿ]+(?:['-][A-Za-zÀ-ÿ]+)*", nm):
            tl = tok.lower()
            if any(c.isupper() for c in tok):
                proper_case_map.setdefault(tl, tok)
            if len(tl) >= 3 and tl not in {"the", "of", "and", "in", "on", "at", "for", "to", "new", "north", "south", "east", "west", "old", "great", "mrs", "day"}:
                proper_parts.setdefault(tl, p_clean)

    word_set = {x["word"] for x in stats}

    # 第一步：为每个词判定规范大小写（display_map）并跑 OALD 解析（全局启用 strict_case=True，彻底杜绝 pace/PACE、China/china 混用）
    display_map = {}
    oald_parsed = {}
    for x in stats:
        w = x["word"]
        skip_od = (w in CULTURE_WORDS) or (w in SKIP_OALD_PROPER)
        has_od = (not skip_od) and od.has_word(w)
        oald_hws = [] if skip_od else od.get_headwords(w)
        # 若 OALD 中该词为 @@@LINK= 跳转词（如 advisor->adviser、blogs->blog 或 Olympics->Olympic），
        # 用 MDX 原键大小写判断是否为纯大写专名，绝不把重定向普通词误判为专名大写
        if has_od and not oald_hws:
            mdx_keys = [k for _, k in od.lower_idx.get(w, ()) if not k.endswith(".") and not k.startswith("-")]
            if mdx_keys and all(k != w for k in mdx_keys):
                oald_hws = [mdx_keys[0]]
        is_proper_fb = (
            (w in KNOWN_FALLBACK_ZH and KNOWN_FALLBACK_ZH[w][2] == "课本专名")
            or (w in proper_full and w not in KNOWN_FALLBACK_ZH)
            or (w in proper_parts and not has_od and w not in vocab_idx and w not in gloss_idx and w not in KNOWN_FALLBACK_ZH)
            or (not has_od and w not in vocab_idx and w not in gloss_idx and w not in EXTRA_ENGLISH and "-" not in w and w not in KNOWN_FALLBACK_ZH)
        )
        disp = resolve_display_word(w, x, oald_hws, proper_case_map, is_proper_fb)
        display_map[w] = disp

        if skip_od:
            continue
        seen_list = list(x.get("forms_seen", {}).keys())
        # Renaissance 在 OALD 词头记作小写 renaissance（第一义即「文艺复兴」），展示保留大写同时正常吸收牛津全量双解
        oald_pref = "renaissance" if w == "renaissance" else disp
        info = od.parse_word(w, seen_forms=seen_list, prefer_case=oald_pref, strict_case=True)
        if info:
            # 补修 OALD 社区中文译文里 Cooper 漏词（以 闻名 -> 以 Mini Cooper 闻名）
            if w == "cooper":
                if info.get("summary_zh"):
                    info["summary_zh"] = info["summary_zh"].replace("以 闻名", "以 Mini Cooper 闻名")
                for s_it in info.get("s", []):
                    if s_it.get("zh"):
                        s_it["zh"] = s_it["zh"].replace("以 闻名", "以 Mini Cooper 闻名")
            oald_parsed[w] = info

    cap_cnt = sum(1 for k, v in display_map.items() if v != k)
    print(f"规范大小写识别：{cap_cnt} / {len(stats)} 词（含人名、国名、地名、国籍、月份、星期、缩写与代词 I）")
    print(f"牛津高阶（oald.mdx）成功解析：{len(oald_parsed)} / {len(stats)} 词（{len(oald_parsed)*100/len(stats):.1f}%）")

    # 构建全变形 -> 原形索引（合并 ECDICT exchange + OALD 官方不规则变形与动词五态）
    forms_to_lemmas = defaultdict(set)
    for x in stats:
        lm = x["word"]
        for f in x["forms_seen"]:
            forms_to_lemmas[f].add(lm)
        r = D.get(lm)
        if r and r["exchange"]:
            for v in parse_exchange(r["exchange"]).values():
                forms_to_lemmas[v.lower()].add(lm)
        oi = oald_parsed.get(lm)
        if oi:
            for tok in oi.get("infl_tokens", []):
                forms_to_lemmas[tok.lower()].add(lm)

    compact_paras, tb_ex = build_textbook_para_index(body, proper, word_set, forms_to_lemmas)

    # 整理词组与搭配（全为课本词表 / 课本旁注 / 动词句型 / 牛津高阶，零 ECDICT）
    ph_by_anchor = defaultdict(list)
    phrases_out = []
    for ph in phrases_raw:
        if ph["source"] == "ECDICT":
            continue
        p_clean = norm_en_quotes(ph["phrase"])
        item = {
            "p": p_clean,
            "zh": clean_cjk_spaces(t2s.convert(ph["zh"])),
            "src": ph["source"],
            "a": ph["anchor"],
            "cnt": ph["count"],
            "u": ph["units"],
        }
        if ph.get("en"):
            item["en"] = norm_en_quotes(ph["en"])[:200]
        if ph.get("examples"):
            ex0 = dict(ph["examples"][0])
            if ex0.get("en"):
                ex0["en"] = norm_en_quotes(ex0["en"])
            if ex0.get("zh"):
                ex0["zh"] = clean_cjk_spaces(t2s.convert(ex0["zh"]))
            item["ex"] = [ex0]
        phrases_out.append(item)
        if ph["anchor"] in word_set:
            ph_by_anchor[ph["anchor"]].append({
                "p": p_clean,
                "zh": item["zh"],
                "en": item.get("en", ""),
                "src": ph["source"],
            })

    # 逐词汇总：主索引 words_out + 按字母分片 shards[a..z]
    shards = {chr(c): {} for c in range(ord("a"), ord("z") + 1)}
    words_out = []
    irregular_verbs = []
    tb_para_covered = 0
    oald_ex_covered = 0
    oald_wf_count = 0
    oald_infl_count = 0
    oald_idm_count = 0
    oald_col_count = 0
    fallback_proper_cnt = 0

    for x in stats:
        w = x["word"]
        disp_w = display_map[w]
        r = D.get(w)          # 仅后台用于 exchange 规则变形表与不规则动词判定
        oi = oald_parsed.get(w)

        # ---- 来源 1：课内释义（课本词表 / 课文旁注） ----
        tb_obj = None
        tb_ipa = ""
        if w in vocab_idx:
            v = vocab_idx[w]
            tb_ipa = v["phonetic"]
            p_clean, z_clean = clean_tb_pos_zh(v["pos"], v["zh"], w)
            tb_obj = {
                "src": "课本词表",
                "pos": p_clean,
                "zh": t2s.convert(z_clean),
            }
            if v.get("en"):
                tb_obj["en"] = clean_tb_en(v["en"])
        elif w in gloss_idx:
            g = gloss_idx[w]
            tb_ipa = g["phonetic"]
            p_clean, z_clean = clean_tb_pos_zh(g["pos"], g["zh"], w)
            tb_obj = {
                "src": "课文旁注",
                "pos": p_clean,
                "zh": t2s.convert(z_clean),
            }

        # ---- 来源 2：牛津高阶 / 专名与文化词兜底（零 ECDICT） ----
        pos = ""
        zh = ""
        src = ""
        uk = ""
        us = ""
        syl = ""
        ox = ""
        cefr = ""

        if oi:
            uk = oi["uk"]
            us = oi["us"]
            syl = oi["syl"]
            ox = oi["ox"]
            cefr = oi["cefr"]

        if tb_obj:
            pos = tb_obj["pos"] or (oi["pos"] if oi else "")
            zh = tb_obj["zh"]
            src = tb_obj["src"]
        elif w in CULTURE_WORDS:
            pos = CULTURE_WORDS[w][0]
            zh = CONCISE_CULTURE_ZH.get(w, CULTURE_WORDS[w][1])
            src = "中国文化"
        elif oi and oi["summary_zh"]:
            pos = oi["pos"]
            zh = t2s.convert(oi["summary_zh"])
            src = "牛津高阶"
        elif w in KNOWN_FALLBACK_ZH:
            pos, zh, src = KNOWN_FALLBACK_ZH[w]
        elif w in proper_full:
            pos = "n."
            zh = t2s.convert(proper_full[w]["zh"])
            src = "课本专名"
        elif w in EXTRA_ENGLISH:
            pos, zh = EXTRA_ENGLISH[w]
            src = "补充"
        elif w in proper_parts:
            p = proper_parts[w]
            pos = "n."
            zh = t2s.convert(f"{p['zh']}（来自 {p['name']}）")
            src = "课本专名"
        elif "-" in w:
            # 复合词：用牛津高阶查各组成部分拼出清晰提示（先剥括号再截断，避免产生半边括号吃掉后续词段）
            seg_gloss_extra = {
                "e": "电子", "ed": "过去分词", "the": "定冠词", "did": "做(do过去式)",
                "english": "英语", "zealand": "新西兰",
            }
            part_zh = []
            for seg in w.split("-"):
                if seg in seg_gloss_extra:
                    part_zh.append(f"{seg}({seg_gloss_extra[seg]})")
                elif seg in CULTURE_WORDS:
                    s_c = re.sub(r"[（(][^）)]*[）)]?", "", CONCISE_CULTURE_ZH.get(seg, CULTURE_WORDS[seg][1])).strip()[:12]
                    part_zh.append(f"{seg}({s_c})" if s_c else seg)
                elif seg in KNOWN_FALLBACK_ZH:
                    s_k = re.sub(r"[（(][^）)]*[）)]?", "", KNOWN_FALLBACK_ZH[seg][1]).strip()[:12]
                    part_zh.append(f"{seg}({s_k})" if s_k else seg)
                else:
                    so = od.parse_word(seg, strict_case=False, max_senses=1, max_brief_senses=1, max_examples=0)
                    if so and so.get("summary_zh"):
                        short = re.sub(r"^[a-z./ ]+", "", so["summary_zh"]).split("；")[0].split("，")[0]
                        short = re.sub(r"[（(][^）)]*[）)]?", "", short).strip()[:14]
                        part_zh.append(f"{seg}({short})" if short else seg)
                    else:
                        part_zh.append(seg)
            zh = "复合词：" + " + ".join(part_zh)
            src = "复合词"
        else:
            pos = "n."
            zh = "人名 / 专名（课本出现）"
            src = "课本专名"
            fallback_proper_cnt += 1

        # 统一清理中文空白与括号
        zh = clean_cjk_spaces(t2s.convert(zh).replace("\\r", "").replace("\r", ""))
        if zh.count("（") > zh.count("）"):
            zh = re.sub(r"（[^）]*$", "", zh).strip("；; ")
        if zh.count("(") > zh.count(")"):
            zh = re.sub(r"\([^)]*$", "", zh).strip("；; ")
        if zh.count("）") > zh.count("（"):
            zh = zh.replace("）", "")
        if zh.count(")") > zh.count("("):
            zh = zh.replace(")", "")

        # 校准人名 / 专有名词分类标签（确保筛选「人名」「专有名词」覆盖莎士比亚、约翰、北京、中国等全部专名，同时清理 ECDICT 误标）
        tags = list(x["tags"])
        if disp_w == w and "中国文化" not in tags:
            # 规范小写的普通词（如 checklist/foody/umami/guy/protection/yang）不应带「人名」或「专有名词」误标
            tags = [t for t in tags if t not in ("人名", "专有名词", "地名/专名")] or ["正文词"]
        elif w == "kung":
            tags = [t for t in tags if t != "人名"]
        elif w in ("mr", "mrs", "ms", "dr"):
            tags = [t for t in tags if t != "人名"]
            if "专有名词" not in tags:
                tags.append("专有名词")
        else:
            is_person_zh = bool(re.search(r"男子名|女子名|人名|姓氏|剧作家|画家|诗人|作曲家|物理学家|数学家|科学家|作家|小说家|探险家|发明家|导演|演员|总统|高僧|孔子|拿破仑|阿基米德|诺贝尔|莎士比亚|毕加索|莫扎特|爱因斯坦|曼德拉|罗密欧|哈姆雷特", zh))
            if disp_w[0].isupper() and is_person_zh:
                if "人名" not in tags:
                    tags.append("人名")
                if "正文词" in tags and len(tags) > 1:
                    tags.remove("正文词")
            elif (disp_w[0].isupper() or w == "d'orsay") and (src == "课本专名" or (disp_w != w and w not in ("i", "ok", "t-shirt", "wi-fi") and not any(t in tags for t in ("必修", "选必", "高频", "人名", "专有名词", "地名/专名")))):
                if "专有名词" not in tags and "人名" not in tags:
                    tags.append("专有名词")
                if "正文词" in tags and len(tags) > 1:
                    tags.remove("正文词")

        # 音标：牛津英音优先，课本音标兜底
        ipa = uk or tb_ipa
        if not uk and tb_ipa:
            uk = tb_ipa

        # 合并词形变化表 f：ECDICT 规则变形做底，牛津官方动词五态与不规则复数覆盖增强
        # 专有名词/人名若严格匹配了大写的 OALD 专名条目，避免挂入无关小写同形词的动词变形（如 John/Sue/Tom）
        if w in STRICT_CASE_OALD and disp_w[0].isupper():
            forms = {}
        else:
            forms = parse_exchange(r["exchange"]) if r else {}
        if oi:
            for k_vf, v_vf in oi.get("vf", {}).items():
                forms[k_vf] = v_vf
            for inf_txt in oi.get("infl", []):
                m_pl = re.search(r"\bplural\s+([a-z'-]+)", inf_txt, re.I)
                if m_pl:
                    forms["s"] = m_pl.group(1)
        # 清理单字母冠词/代词的误判复数（a->As, I->Is）和缩写词的撇号动词形态（ID->ID'd）
        if len(w) == 1:
            forms.pop("s", None)
        forms = {k: v for k, v in forms.items() if not re.search(r"['‘’]", v)}

        # 不规则动词表（排除重定向派生/屈折词形如 blogs->blog；保留 come/cut/put/run/lay 等真正不规则原形；优先展示牛津动词义项中文并去重）
        is_inflected_entry = (w != "be") and bool(oi and oi.get("key") and oi["key"].lower().replace("-", "") != w.replace("-", ""))
        if w not in NOT_IRREGULAR and not is_inflected_entry and not disp_w[0].isupper() and "p" in forms and "d" in forms:
            past_form = re.split(r"[/,]", forms["p"])[0].strip()
            pp_form = re.split(r"[/,]", forms["d"])[0].strip()
            is_verb = (
                (oi and "v." in oi.get("pos", ""))
                or ("v." in pos or "vt." in pos or "vi." in pos)
                or (r and ("v." in (r["translation"] or "") or "i" in forms))
            )
            if is_verb and (not is_regular_ed(w, past_form) or not is_regular_ed(w, pp_form)):
                if w == "be":
                    irr_zh = "是；存在；成为"
                else:
                    irr_zh = zh
                    if oi and oi.get("s"):
                        v_zhs = [s_it["zh"] for s_it in oi["s"] if s_it.get("pos") == "v." and s_it.get("zh")]
                        if v_zhs:
                            seen_seg = []
                            for seg in re.split(r"[；;]+", t2s.convert("；".join(v_zhs[:2]))):
                                seg = seg.strip()
                                if seg and seg not in seen_seg:
                                    seen_seg.append(seg)
                            if seen_seg:
                                irr_zh = "；".join(seen_seg)
                irregular_verbs.append({
                    "base": w,
                    "past": forms["p"],
                    "pp": forms["d"],
                    "ing": forms.get("i", ""),
                    "s3": forms.get("3", ""),
                    "zh": irr_zh[:48],
                    "tags": tags,
                })

        tx = tb_ex.get(w, [])
        if tx and "pid" in tx[0]:
            tb_para_covered += 1

        # 挂在词卡上的课内+牛津匹配词组
        prio_ph = {"课本词表": 0, "课本旁注": 1, "动词句型": 2, "牛津高阶": 3}
        w_ph = sorted(ph_by_anchor.get(w, []), key=lambda z: (prio_ph.get(z["src"], 9), z["p"]))[:8]

        # 构造轻量主索引词条（放入 english/data.js；w 为规范展示拼写）
        rec = {
            "w": disp_w,
            "ipa": ipa,
            "pos": pos,
            "zh": zh,
            "src": src,
            "tags": tags,
            "cnt": x["count"],
            "first": f"{x['first']['book']}-U{x['first']['unit']}" + (f" p.{x['first']['page']}" if x["first"]["page"] else ""),
            "u": x["units"],
        }
        if syl:
            rec["syl"] = syl
        if uk:
            rec["uk"] = uk
        if us and us != uk:
            rec["us"] = us
        if ox:
            rec["ox"] = ox
        if cefr:
            rec["cefr"] = cefr
        if tb_obj:
            rec["tb"] = tb_obj
        if forms:
            rec["f"] = forms
        if x["forms_seen"] and (len(x["forms_seen"]) > 1 or w not in x["forms_seen"]):
            rec["seen"] = list(x["forms_seen"].keys())[:8]
        # 额外牛津变形词形（确保拼写模式防露底能遮住所有不规则/派生变体）
        if oi and oi.get("infl_tokens"):
            base_known = {w} | {v.lower() for v in forms.values()} | {s.lower() for s in rec.get("seen", [])}
            extra_inf = [t for t in oi["infl_tokens"] if t not in base_known and not (len(w) == 1 and t in ("as", "is"))]
            if extra_inf:
                rec["xf"] = extra_inf[:12]
        if w_ph:
            rec["ph"] = w_ph
        if tx:
            rec["tx"] = tx

        # 写入对应字母的完整牛津分片（english/oald/<bucket>.js，键统一用小写 w，方便前端 O(1) 定位）
        if oi and (oi["s"] or oi["ex"] or oi["infl"] or oi["wf"] or oi["idm"] or oi["col"]):
            rec["od"] = 1
            shard_rec = {}
            if oi["s"]:
                for s_item in oi["s"]:
                    if s_item.get("zh"):
                        s_item["zh"] = clean_cjk_spaces(t2s.convert(s_item["zh"]))
                shard_rec["s"] = oi["s"]
            if oi["ex"]:
                for e_item in oi["ex"]:
                    if e_item.get("zh"):
                        e_item["zh"] = clean_cjk_spaces(t2s.convert(e_item["zh"]))
                shard_rec["ex"] = oi["ex"]
                oald_ex_covered += 1
            if oi["infl"]:
                shard_rec["infl"] = oi["infl"]
                oald_infl_count += 1
            if oi["vfr"]:
                shard_rec["vfr"] = oi["vfr"]
            if oi["wf"]:
                shard_rec["wf"] = oi["wf"]
                rec["wf"] = 1
                oald_wf_count += 1
            if oi["idm"]:
                for im in oi["idm"]:
                    if im.get("zh"):
                        im["zh"] = clean_cjk_spaces(t2s.convert(im["zh"]))
                    if im.get("ex") and len(im["ex"]) > 1 and im["ex"][1]:
                        im["ex"][1] = clean_cjk_spaces(t2s.convert(im["ex"][1]))
                shard_rec["idm"] = oi["idm"]
                oald_idm_count += 1
            if oi["col"]:
                shard_rec["col"] = oi["col"]
                oald_col_count += 1
            shards[shard_bucket(w)][w] = shard_rec

        words_out.append(rec)

    od.close()

    # 写出 26 个字母分片 english/oald/a.js .. z.js
    os.makedirs(OALD_DIR, exist_ok=True)
    total_shard_bytes = 0
    for letter in sorted(shards.keys()):
        out_p = os.path.join(OALD_DIR, f"{letter}.js")
        with open(out_p, "w", encoding="utf-8") as f:
            f.write(f'window.EN_OALD=window.EN_OALD||{{}};window.EN_OALD["{letter}"]=' )
            json.dump(shards[letter], f, ensure_ascii=False, separators=(",", ":"))
            f.write(";\n")
        total_shard_bytes += os.path.getsize(out_p)

    payload = {
        "meta": {
            "version": "v0.42",
            "books": BOOK_ORDER,
            "wordCount": len(words_out),
            "oaldCovered": len(oald_parsed),
            "oaldExCovered": oald_ex_covered,
            "phraseCount": len(phrases_out),
            "irregularCount": len(irregular_verbs),
            "paraCount": len(compact_paras),
            "tbParaCovered": tb_para_covered,
        },
        "paras": compact_paras,
        "words": words_out,
        "phrases": phrases_out,
        "irregular": irregular_verbs,
    }

    header = (
        "/* 英语模块语料（v0.42 深度全库与交互排雷版）—— 由 english/tools/ 从七册上海高中英语课本 PDF 与牛津高阶英汉双解（oald.mdx）生成。\n"
        " * 可见来源仅两项：课内（课本词表/课文旁注） + 牛津高阶英汉双解（OALD 2024.09）；专名与拼音中国文化词走课本专名表与白名单兜底。\n"
        " */\nwindow.EN_DATA = "
    )
    with open(OUT_JS, "w", encoding="utf-8") as f:
        f.write(header)
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")

    write_review_md(unknowns)

    # ================= 十一道自动自检 =================
    print("\n================ v0.42 十一道自检报告 ================")
    words_by_lk = {r["w"].lower(): r for r in words_out}

    # 自检 1：书后词表单词全覆盖且均带课内释义 tb
    single_vocab = [v["word"].lower() for v in vocab["words"] if " " not in v["word"].strip()]
    miss_v = [w for w in single_vocab if w not in words_by_lk]
    no_tb = [w for w in single_vocab if w in words_by_lk and not words_by_lk[w].get("tb")]
    print(f"[自检 1] 书后词表单词 {len(set(single_vocab))} 个：漏收 {len(miss_v)}，缺课内释义 {len(no_tb)}")
    assert len(miss_v) == 0 and len(no_tb) == 0

    # 自检 2：零第三方可见残留（无 ECDICT / Wiktionary / Tatoeba）与零 <script>/51.la 注入
    bad_w_src = [r["w"] for r in words_out if r["src"] in ("ECDICT", "Wiktionary", "Tatoeba")]
    bad_p_src = [p["p"] for p in phrases_out if p["src"] in ("ECDICT", "Wiktionary", "Tatoeba")]
    script_leak = []
    for letter in sorted(shards.keys()):
        txt = open(os.path.join(OALD_DIR, f"{letter}.js"), encoding="utf-8").read()
        if "51.la" in txt or "<script" in txt.lower():
            script_leak.append(letter)
    print(f"[自检 2] 零第三方可见来源：词={len(bad_w_src)}，词组={len(bad_p_src)}，脚本泄露分片={len(script_leak)}")
    assert not bad_w_src and not bad_p_src and not script_leak

    # 自检 3：零繁体残留（扫描主文件与全部 26 个牛津分片）
    trad_hits = []
    for r in words_out:
        if any(c in t2s.strict_trad for c in r["zh"]):
            trad_hits.append((r["w"], r["zh"][:30]))
    for letter, bucket in shards.items():
        for w_k, sv in bucket.items():
            for s_item in sv.get("s", []):
                if s_item.get("zh") and any(c in t2s.strict_trad for c in s_item["zh"]):
                    trad_hits.append((w_k, s_item["zh"][:30]))
            for e_item in sv.get("ex", []):
                if e_item.get("zh") and any(c in t2s.strict_trad for c in e_item["zh"]):
                    trad_hits.append((w_k, e_item["zh"][:30]))
    print(f"[自检 3] 全量繁体扫描：{len(trad_hits)} 条")
    assert len(trad_hits) == 0, f"发现繁体: {trad_hits[:5]}"

    # 自检 4：释义洁净度 & 上限守卫（每词 <= 15 义项，<= 10 例句）
    no_zh = [r["w"] for r in words_out if not r["zh"]]
    has_r = [r["w"] for r in words_out if "\\r" in r["zh"] or "\r" in r["zh"]]
    bad_par = [r["w"] for r in words_out if r["zh"].count("(") != r["zh"].count(")") or r["zh"].count("（") != r["zh"].count("）")]
    over_senses = [wk for b in shards.values() for wk, sv in b.items() if len(sv.get("s", [])) > 15]
    over_ex = [wk for b in shards.values() for wk, sv in b.items() if len(sv.get("ex", [])) > 10]
    print(f"[自检 4] 洁净与上限：空={len(no_zh)}，\\r={len(has_r)}，半边括号={len(bad_par)}，超15义项={len(over_senses)}，超10例句={len(over_ex)}")
    assert not no_zh and not has_r and not bad_par and not over_senses and not over_ex

    # 自检 5：废词清零 & 不规则动词无误判
    junk_left = [w for w in PDF_JUNK_WORDS if w in words_by_lk]
    irr_bad = [v["base"] for v in irregular_verbs if v["base"] in NOT_IRREGULAR]
    print(f"[自检 5] PDF 碎片残留：{junk_left} | 不规则动词误判：{irr_bad}")
    assert not junk_left and not irr_bad

    # 自检 6：牛津变形/标签洁净度、精简例句覆盖率与词组锚点完好率
    glued_vfr = [
        (wk, vf["w"]) for b in shards.values() for wk, sv in b.items()
        for vf in sv.get("vfr", []) if re.search(r"[\u4e00-\u9fff]|English", vf["w"])
    ]
    glued_inf = [
        (wk, inf) for b in shards.values() for wk, sv in b.items()
        for inf in sv.get("infl", []) if re.search(r"[A-Za-z][\u4e00-\u9fff]|[\u4e00-\u9fff][A-Za-z]", inf)
    ]
    zero_brief_ex = [
        wk for b in shards.values() for wk, sv in b.items()
        if sv.get("ex") and not any(e.get("si") in {i for i, s in enumerate(sv.get("s", [])) if s.get("b")} for e in sv["ex"])
    ]
    dead_anchors = [p["p"] for p in phrases_out if p["a"] not in words_by_lk]
    print(f"[自检 6] 变形洁净与锚点：vfr粘连={len(glued_vfr)}，infl粘连={len(glued_inf)}，精简无例句={len(zero_brief_ex)}，词组死锚点={len(dead_anchors)}/{len(phrases_out)}")
    assert not glued_vfr and not glued_inf and not zero_brief_ex

    # 自检 7（v0.40 新增）：Extra Examples 译文恢复、义项零中文泄露、POS 无残余逗号、tb.en 无音标乱码、通用专名兜底清零
    ex_no_zh = [(wk, e["en"][:40]) for b in shards.values() for wk, sv in b.items() for e in sv.get("ex", []) if not e.get("zh")]
    zh_in_en = [(wk, s["en"][:40]) for b in shards.values() for wk, sv in b.items() for s in sv.get("s", []) if re.search(r"[\u4e00-\u9fff]", s.get("en", ""))]
    pos_comma = [r["w"] for r in words_out if "," in (r.get("pos") or "")]
    bad_tb_ipa = [
        (r["w"], (r["tb"].get("zh", "") + " | " + r["tb"].get("en", ""))[:50])
        for r in words_out
        if r.get("tb") and (
            (r["tb"].get("en") and (r["tb"]["en"].startswith("/") or re.search(r"[A-Za-z0-9:]+/\s*(?:n|v|adj|adv)\.", r["tb"]["en"])))
            or (r["tb"].get("zh") and re.search(r"/[A-Za-z0-9:]{4,}/", r["tb"]["zh"]))
        )
    ]
    print(f"[自检 7] 深度精修守卫：缺译例句={len(ex_no_zh)}，英释含中文={len(zh_in_en)}，词性残逗号={len(pos_comma)}，tb乱码音标={len(bad_tb_ipa)}，通用专名兜底={fallback_proper_cnt}")
    assert len(zh_in_en) == 0 and len(pos_comma) == 0 and len(bad_tb_ipa) == 0 and fallback_proper_cnt == 0

    # 自检 8（v0.40 新增）：人名/专名/缩写规范大写 & 同形异义词纠偏验收
    must_case = {
        "shakespeare": "Shakespeare", "einstein": "Einstein", "confucius": "Confucius",
        "china": "China", "shanghai": "Shanghai", "beijing": "Beijing", "nanning": "Nanning",
        "atlantic": "Atlantic", "pacific": "Pacific", "carraway": "Carraway", "renaissance": "Renaissance",
        "john": "John", "tom": "Tom", "jimmy": "Jimmy", "charles": "Charles", "james": "James",
        "thomas": "Thomas", "archimedes": "Archimedes", "dumas": "Dumas", "ernest": "Ernest",
        "mars": "Mars", "wales": "Wales", "xmas": "Xmas", "august": "August", "brazil": "Brazil",
        "oxford": "Oxford", "mali": "Mali", "i": "I", "id": "ID", "ms": "Ms", "tv": "TV",
        "uk": "UK", "usa": "USA", "unesco": "UNESCO", "t-shirt": "T-shirt", "wi-fi": "Wi-Fi",
        "málaga": "Málaga", "lumière": "Lumière", "musée": "Musée",
        # 确认重定向普通词绝不被误判大写
        "advisor": "advisor", "anymore": "anymore", "blogs": "blogs", "blond": "blond",
        "emails": "emails", "ethics": "ethics", "fewer": "fewer", "traveled": "traveled",
    }
    case_bad = [(k, words_by_lk[k]["w"] if k in words_by_lk else None, exp) for k, exp in must_case.items() if k not in words_by_lk or words_by_lk[k]["w"] != exp]
    homograph_bad = []
    for k, forbidden in [
        ("john", "厕所"), ("tom", "公猫"), ("jimmy", "撬棍"), ("mali", "园丁"),
        ("id", "本我"), ("ms", "多发性硬化"), ("am", "议员"), ("an", "来自"),
        ("do", "同上"), ("shanghai", "诓骗"), ("qin", "下巴"), ("tang", "刺鼻"),
        ("twain", "num. 二"), ("august", "威严"),
        ("atlantic", "月刊"), ("pacific", "和平"), ("carraway", "葛缕子"),
    ]:
        if k in words_by_lk and forbidden in words_by_lk[k]["zh"]:
            homograph_bad.append((k, words_by_lk[k]["zh"][:35]))
    print(f"[自检 8] 大小写与同形词纠偏：大小写异常={case_bad} | 误配释义={homograph_bad}")
    assert not case_bad and not homograph_bad

    # 自检 9：重点词抽查
    print("[自检 9] 重点词抽查：")
    for k in ["pace", "china", "renaissance", "cooper", "depeople", "premier", "daming", "quess", "coltan", "zealand-born", "depend", "rely", "atlantic", "shakespeare", "advisor"]:
        if k not in words_by_lk:
            continue
        r = words_by_lk[k]
        sd = shards[shard_bucket(k)].get(k, {})
        bs = sum(1 for x in sd.get("s", []) if x.get("b"))
        ts = len(sd.get("s", []))
        exn = len(sd.get("ex", []))
        print(
            f"  {r['w']:13s} | pos={r['pos']:10s} | src={r['src']:4s} | zh={r['zh'][:26]:26s} | s={bs}/{ts} ex={exn}"
        )

    # 自检 10（v0.41-v0.42 深度洁净守卫）：弯引号、大小写串台、词性分号、词性括号、零宽字符、孤立引号、中文断字空格、重复义项与词组误重定向
    curly_re = re.compile(r"[‘’“”]")
    zw_re = re.compile(r"[\u200b-\u200f\ufeff\u2002\u2003\u00a0]")
    curly_hits = []
    zw_hits = []
    for i, p in enumerate(compact_paras):
        if curly_re.search(p["t"]):
            curly_hits.append(("para", i, p["t"][:40]))
        if zw_re.search(p["t"]):
            zw_hits.append(("para", i))
    for r in words_out:
        if r.get("tb") and r["tb"].get("en") and curly_re.search(r["tb"]["en"]):
            curly_hits.append(("tb.en", r["w"], r["tb"]["en"][:40]))
        if zw_re.search(r["zh"]) or zw_re.search(r["pos"]):
            zw_hits.append(("word", r["w"]))
        for ph in r.get("ph", []):
            if curly_re.search(ph["p"]) or curly_re.search(ph.get("en", "")):
                curly_hits.append(("w.ph", r["w"], ph["p"]))
    for ph in phrases_out:
        if curly_re.search(ph["p"]) or curly_re.search(ph.get("en", "")):
            curly_hits.append(("ph", ph["p"], ph.get("en", "")[:30]))
        if zw_re.search(ph["p"] + ph["zh"] + ph.get("en", "")):
            zw_hits.append(("ph", ph["p"]))
        for e in ph.get("ex", []):
            if curly_re.search(e.get("en", "")):
                curly_hits.append(("ph.ex", ph["p"], e["en"][:30]))
    dup_s_hits = []
    for b in shards.values():
        for wk, sv in b.items():
            seen_s = set()
            for s in sv.get("s", []):
                sk = (s.get("pos", ""), s.get("en", ""))
                if sk in seen_s:
                    dup_s_hits.append((wk, sk[1][:30]))
                seen_s.add(sk)
                if curly_re.search(s.get("en", "")) or curly_re.search(s.get("cf", "")) or curly_re.search(s.get("g", "")) or curly_re.search(s.get("lb", "")):
                    curly_hits.append(("od.s", wk, s.get("en", "")[:30]))
                if zw_re.search(s.get("en", "") + s.get("zh", "") + s.get("cf", "")):
                    zw_hits.append(("od.s", wk))
            for e in sv.get("ex", []):
                if curly_re.search(e.get("en", "")):
                    curly_hits.append(("od.ex", wk, e["en"][:30]))
                if zw_re.search(e.get("en", "") + e.get("zh", "")):
                    zw_hits.append(("od.ex", wk))
            for im in sv.get("idm", []):
                if curly_re.search(im.get("p", "")) or curly_re.search(im.get("en", "")) or (im.get("ex") and curly_re.search(im["ex"][0])):
                    curly_hits.append(("od.idm", wk, im.get("p", "")))
            for col in sv.get("col", []):
                if curly_re.search(col.get("cat", "")) or any(curly_re.search(it) for it in col.get("items", [])):
                    curly_hits.append(("od.col", wk, col.get("cat", "")))

    strict_case_leaks = []
    for wk, bad_kw in [
        ("pace", "警察和刑事证据法"), ("pace", "Police and Criminal"),
        ("china", "瓷器"), ("china", "porcelain"),
        ("bat", "British American"), ("goat", "greatest of all time"),
        ("who", "World Health Organization"), ("steam", "science, technology"),
        ("stem", "science, technology"), ("sin", "Social Insurance"),
        ("kiss", "keep it simple"), ("salt", "Strategic Arms"),
    ]:
        sd = shards[shard_bucket(wk)].get(wk, {})
        blob = json.dumps(sd, ensure_ascii=False)
        if bad_kw in blob:
            strict_case_leaks.append((wk, bad_kw))

    bad_tb_pos = [
        (r["w"], r["tb"]["zh"][:40])
        for r in words_out
        if r.get("tb") and re.search(r"(?:^|\s)(?:n|v|vt|vi|adj|adv|prep|conj|pron|det|num|excl|aux|phr)\s*[;；]", r["tb"]["zh"])
    ]
    bad_pos_parens = [(r["w"], r["pos"]) for r in words_out if re.search(r"[()（）\u4e00-\u9fff]", r["pos"])]
    unclosed_q = [(r["w"], r["zh"][:35]) for r in words_out if r["zh"].count("“") != r["zh"].count("”") or r["zh"].count("‘") != r["zh"].count("’")]
    cjk_sp = [(r["w"], r["zh"][:40]) for r in words_out if re.search(r"[\u4e00-\u9fff] [\u4e00-\u9fff]", r["zh"])]
    ph_by_p = {p["p"].lower(): p for p in phrases_out}
    bad_ph_sense = []
    for p_chk, bad_zh in [
        ("mobile phone", "细胞"), ("in case of emergency", "冰"),
        ("giving up", "给；交给"), ("grew up", "扩大"), ("broke down", "破，裂，碎"),
        ("carried on", "拿；提；搬"), ("left out", "离开"),
    ]:
        if p_chk in ph_by_p and bad_zh in ph_by_p[p_chk]["zh"]:
            bad_ph_sense.append((p_chk, ph_by_p[p_chk]["zh"]))
    bad_phrases = [p["p"] for p in phrases_out if p["p"].lower() in ("c a", "d a", "e g", "p m", "t shirt", "e learning", "generation z z")]
    print(f"[自检 10] v0.42 深度洁净守卫：英文弯引号={len(curly_hits)}，零宽/异常空白={len(zw_hits)}，大小写串台={strict_case_leaks}，词性分号={len(bad_tb_pos)}，词性括号={len(bad_pos_parens)}，孤立引号={len(unclosed_q)}，中文断字空格={len(cjk_sp)}，重复义项={len(dup_s_hits)}，词组错义={bad_ph_sense}，废词组={bad_phrases}")
    assert not curly_hits, f"英文弯引号残留: {curly_hits[:5]}"
    assert not zw_hits, f"零宽/异常空白残留: {zw_hits[:5]}"
    assert not strict_case_leaks, f"大小写串台: {strict_case_leaks}"
    assert not bad_tb_pos, f"tb.zh 词性错位分号: {bad_tb_pos[:5]}"
    assert not bad_pos_parens, f"pos 残留括号/中文: {bad_pos_parens[:5]}"
    assert not unclosed_q, f"孤立中文引号: {unclosed_q[:5]}"
    assert not cjk_sp, f"中文断字空格: {cjk_sp[:5]}"
    assert not dup_s_hits, f"重复义项: {dup_s_hits[:5]}"
    assert not bad_ph_sense, f"词组误重定向: {bad_ph_sense}"
    assert not bad_phrases, f"废词组残留: {bad_phrases}"
    assert words_by_lk["renaissance"].get("od") == 1, "Renaissance 丢失牛津条目"
    assert "空无一人" in words_by_lk["depeople"]["zh"], "depeople 释义仍截断"
    assert not words_by_lk["premier"]["zh"].startswith("”"), "premier 仍有孤立引号"
    assert "Mini Cooper" in words_by_lk["cooper"]["zh"], "Cooper 仍漏 Mini Cooper"

    # 自检 11：体积报数
    main_mb = os.path.getsize(OUT_JS) / (1024 * 1024)
    shard_mb = total_shard_bytes / (1024 * 1024)
    print(f"\n[统计报数 v0.42]")
    print(f"  词表总数：{len(words_out)} 词（规范大写 {cap_cnt} 词；牛津高阶覆盖 {len(oald_parsed)} 词 = {len(oald_parsed)*100/len(words_out):.1f}%；通用兜底 {fallback_proper_cnt} 词）")
    print(f"  牛津例句覆盖：{oald_ex_covered} 词 | 官方不规则变形：{oald_infl_count} 词 | 官方 Word Family：{oald_wf_count} 词")
    print(f"  牛津习语/短语动词覆盖：{oald_idm_count} 词 | 牛津搭配提示覆盖：{oald_col_count} 词")
    print(f"  词组与搭配总栏：{len(phrases_out)} 条（有效跳转锚点 {len(phrases_out)-len(dead_anchors)} 条） | 不规则动词表：{len(irregular_verbs)} 个 | 课本完整自然段：{len(compact_paras)} 段（覆盖 {tb_para_covered} 词）")
    print(f"  文件体积：english/data.js = {main_mb:.2f} MB | english/oald/a..z.js 合计 = {shard_mb:.2f} MB（均每分片 {shard_mb*1024/26:.0f} KB）")


if __name__ == "__main__":
    main()
