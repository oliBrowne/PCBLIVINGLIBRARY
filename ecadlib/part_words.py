"""The words parts lists in other languages have for a part, in English: 'P-Kanal MOSFET' -> 'P-channel MOSFET', '四运放' -> 'quad op amp',
'стабилитрон 3,3В' -> 'Zener diode 3.3V'. A line's words are read through english() before they are compared with what is known of the part
(part_kinds.plain), so that no rule needs to know a language of its own. German, French, Spanish, Portuguese, Italian, Russian and Chinese, the
languages of the lists people publish, with a few words of Dutch, Polish and Japanese; a word that means two things is left out."""
import functools
import re

# (English, the words for it), the longer phrase before the shorter; \1 is what a group caught. Words in Chinese and Japanese stand without spaces
_WORDS = (
    # how many, which way
    (r"\1-channel", r"([np])[- ]?(?:kan[aá]le?|kanaal|kana[lł])|([np])[- ]?канал\w*|([np])(?:沟道?|通道|型沟道|チャ(?:ンネル|ネル))"),
    (r"\1-channel", r"(?:canale?|kana[lł]|kanaal|канал) ([np])"),
    ("bidirectional ", r"bidirektional\w*|bidirectionnel\w*|bidirec{1,2}ional\w*|bidire[cz]+ional\w*|двунаправленн\w*|двусторонн\w*|двухсторонн\w*|双向"),
    ("unidirectional ", r"unidirektional\w*|unidirectionnel\w*|unidirec{1,2}ional\w*|unidire[cz]+ional\w*|однонаправленн\w*|односторонн\w*|单向"),
    ("common anode ", r"gemeinsamer? anode|anode commune|[aá]nodo com[uú]ne?|общ\w+ анод\w*|共阳极?"),
    ("common cathode ", r"gemeinsamer? kathode|cathode commune|c[aá]todo com[uú]ne?|общ\w+ катод\w*|共阴极?"),
    ("adjustable ", r"einstellbar\w*|verstellbar\w*|r[eé]glables?|ajust(?:able|[aá]vel|[aá]veis)|regolabil[ei]|регулируем\w+|可调(?!电阻)"),
    ("fixed voltage regulator ", r"festspannungsregler"), ("fixed ", r"фиксированн\w+|固定(?=电压|输出)"),
    ("quad ", r"vierfach\w*|4[- ]?fach|cu[aá]druple|qu[aá]druplo|с?четвер[её]нн\w+|четыр[её]хканальн\w+|四(?:路|通道|个)|四(?=\d|运|比较|与|或|非|门)"),
    ("triple ", r"dreifach\w*|3[- ]?fach|triplo|строенн\w+|тр[её]хканальн\w+|三(?:路|通道|个)|三(?=\d|运|比较|与|或|非|门)"),
    ("dual ", r"zweifach\w*|2[- ]?fach|doble|doppi[oa]|dupl[oa]|двойн\w+|сдвоенн\w+|двухканальн\w+|双(?:路|通道|个)|双(?=\d|运|比较|与|或|非|门|N|P|MOS|二极管|三极管)"),
    (r"dual \1", r"(?<![a-zà-öø-ÿ])doppelt?[- ]?(?=(?:op|komparator|diode|transistor|mosfet|gatter|schottky|inverter)\w*)()"),
    ("hex ", r"sechsfach\w*|6[- ]?fach|六(?:路|通道|个)?(?=与|或|非|反|施|门)"), ("octal ", r"achtfach\w*|8[- ]?fach|восьмиканальн\w+|八(?:路|通道)"),
    ("single ", r"einfach(?:er|es|e)?(?=[- ])|singol[oa]|sencill[oa]|одиночн\w+|одноканальн\w+|单(?:路|通道|个)|单(?=\d|运|比较|与|或|非|门|N|P|MOS)"), ("SMD ", r"贴片(?!陶瓷)"),
    # gates before the words they are made of
    ("Schmitt trigger ", r"триггер\w* шмитта|施密特(?:触发器?)?"),
    ("NAND gate ", r"nand[- ]?(?:gatter|glied)|nicht-und(?:-gatter|-glied)?|portes? (?:nand|non-et)|puertas? nand|port[ae] nand|и-не(?![а-я])|与非门?"),
    ("NOR gate ", r"nor[- ]?(?:gatter|glied)|nicht-oder(?:-gatter|-glied)?|portes? (?:nor|non-ou)|puertas? nor|port[ae] nor|или-не(?![а-я])|或非门?"),
    ("XOR gate ", r"xor[- ]?(?:gatter|glied)|exklusiv-oder\w*(?:-gatter)?|portes? (?:xor|ou exclusif)|puertas? xor|port[ae] xor|исключающ\w+ или|异或门?"),
    ("AND gate ", r"und-?(?:gatter|glied)|and-?(?:gatter|glied)|portes? et|puertas? and|port[ae] and|элемент и(?![а-я-])|与门"),
    ("OR gate ", r"oder-?(?:gatter|glied)|or-?(?:gatter|glied)|portes? ou|puertas? or?|port[ae] or|элемент или(?![а-я-])|或门"),
    ("logic gate ", r"logik-?gatter|gatter|portes? logiques?|puertas? l[oó]gicas?|port[ae] logic(?:a|he)|логическ\w+ (?:элемент\w*|вентил\w*)|逻辑门|逻辑芯片"),
    ("inverter ", r"invertierer|inverseurs?|inversor(?:es)?|invertitore|инвертор\w*|反相器|非门"),
    ("shift register ", r"schieberegister|registres? [aà] d[eé]calage|registros? de desplazamiento|registro a scorrimento|сдвигов\w+ регистр\w*|регистр\w* сдвига|移位寄存器"),
    ("flip-flop ", r"bascules?|biestable|триггер\w*|触发器"),
    ("multiplexer ", r"multiplexeurs?|multiplexor(?:es)?|мультиплексор\w*|многоканальн\w+ переключател\w*|多路复用器|多路开关|模拟开关|analogschalter"),
    ("level shifter ", r"pegel(?:wandler|umsetzer)\w*|(?:convertisseur|translateur|adaptateur)s? de niveaux?|(?:conversor|adaptador)(?:es)? de niveles?|traslatore di livello|"
                       r"(?:преобразовател\w*|сдвиг\w*) уровн\w+|согласовател\w* уровн\w+|电平转换(?:器|芯片)?"),
    ("buffer ", r"puffer|b[uú]fer|буфер\w*|缓冲器"),
    # power
    ("step-down converter ", r"abw[aä]rts(?:wandler|regler)|tiefsetzsteller|(?:convertisseurs? )?abaisseurs?(?: de tension)?|понижающ\w+(?: преобразовател\w*| стабилизатор\w*)?|降压型?(?:转换器|稳压器)"), ("step-down ", r"降压(?:芯片|型)?"),      # (an LDO too)
    ("step-up converter ", r"aufw[aä]rts(?:wandler|regler)|hochsetzsteller|(?:convertisseurs? )?[eé]l[eé]vateurs?(?: de tension)?|повышающ\w+(?: преобразовател\w*| стабилизатор\w*)?|升压型?(?:转换器|稳压器)"), ("step-up ", r"升压(?:芯片|型)?"),
    ("DC-DC converter ", r"schaltregler|spannungswandler|convertisseurs? dc[-/ ]?dc|convertidor(?:es)? dc[-/ ]?dc|dc[-/ ]?dc[- ]?wandler|преобразовател\w* (?:напряжения|dc[-/ ]?dc)|dc[-/ ]?dc преобразовател\w*|开关稳压器"),
    ("charge pump ", r"ladungspumpen?|pompes? de charge|bombas? de carga|pompa di carica|зарядов\w+ насос\w*|电荷泵"),
    ("voltage reference ", r"(?:spannungs)?referenzspannung\w*|spannungsreferenz\w*|r[eé]f[eé]rences? de tension|referencias? de (?:tensi[oó]n|voltaje)|riferimento di tensione|"
                           r"источник\w* опорн\w+ напряжени\w+|опорн\w+ напряжени\w+|基准(?:电压|源)(?:源|芯片)?|电压基准"),
    ("voltage regulator ", r"(?:spannungs|l[aä]ngs)regler|r[eé]gulateurs?(?: de tension)?|regulador(?:es)?(?: de (?:tensi[oó]n|voltaje|tens[aã]o))?|regolator[ei](?: di tensione)?|"
                           r"стабилизатор\w*(?: напряжения)?|稳压(?:器|芯片|ic|模块)|レギュレータ"),
    ("battery charger ", r"lade(?:regler|controller|schaltung|ic)|chargeurs?(?: de batteries?)?|cargador(?:es)?(?: de bater[ií]as?)?|caricabatteri[ae]|"
                         r"зарядн\w+ (?:устройств\w*|контроллер\w*)|контроллер\w* заряда|充电(?:管理)?(?:芯片|ic|器)"),
    # other chips
    ("op amp ", r"operationsverst[aä]rker|op[- ]?verst[aä]rker|opv|ampli(?:ficateur)?s? op[eé]rationnels?|aop|amplificador(?:es)? operacional(?:es)?|amplificator[ei] operazional[ei]|"
                r"операционн\w+ усилител\w*|оу(?![а-я])|运算放大器|运放|オペアンプ"),
    ("comparator ", r"komparator\w*|comparateurs?|comparador(?:es)?|comparator[ei]|компаратор\w*|比较器|コンパレータ"),
    ("amplifier ", r"verst[aä]rker|amplificateurs?|amplificador(?:es)?|amplificator[ei]|усилител\w*|放大器"),
    ("microcontroller ", r"mi[ck]ro[- ]?[kc]ontroll?ern?|microcontr[oô]leurs?|microcontrolador(?:es)?|microcontrollor[ei]|микроконтроллер\w*|单片机|微控制器|マイコン"),
    ("flash memory ", r"flash-?speicher|m[eé]moires? flash|memorias? flash|闪存|флеш-?память|флэш-?память"),
    ("transceiver ", r"при[её]мопередатчик\w*|收发器"),
    ("motor driver ", r"motor-?treiber|(?:pilote|driver)s? (?:de )?moteurs?|(?:controlador|driver)(?:es)? de motor(?:es)?|driver (?:per )?motor[ei]|драйвер\w* (?:\w+ )?(?:двигател\w+|мотор\w*)|(?:电机|马达)驱动(?:器|芯片)?|h-?br[uü]cke"),
    ("LED driver ", r"led-?treiber|pilotes? (?:de )?leds?|драйвер\w* светодиод\w*|led驱动(?:器|芯片)?"),
    ("gate driver ", r"(?:gate|mosfet)-?treiber|драйвер\w* (?:затвор\w*|mosfet|полев\w+ транзистор\w*|моп\w*)|栅极驱动(?:器|芯片)?"),
    ("relay driver ", r"relais-?treiber|treiber f[uü]r relais|драйвер\w* реле|继电器驱动(?:器|芯片)?"), ("driver ", r"treiber|драйвер\w*|驱动(?:器|芯片)"),
    ("optocoupler ", r"opto-?koppler\w*|(?:opto|photo)-?coupleurs?|(?:opto|foto)-?acoplador(?:es)?|(?:opto|foto)-?accoppiator[ei]|оптопар\w*|оптрон\w*|光耦(?:合器)?"),
    ("real-time clock ", r"echtzeituhr\w*|horloges? temps r[eé]el|reloj(?:es)? (?:de|en) tiempo real|orologio (?:in )?tempo reale|час\w* реального времени|实时时钟|时钟芯片"),
    ("timer ", r"zeitgeber|minuteries?|temporizador(?:es)?|temporizzator[ei]|таймер\w*|定时器"),
    ("oscillator ", r"oszillator\w*|oscillateurs?|oscilador(?:es)?|oscillator[ei]|кварцев\w+ генератор\w*|тактов\w+ генератор\w*|генератор\w*|有源晶振"),
    ("temperature sensor ", r"temperatur-?(?:sensor|f[uü]hler)\w*|(?:capteur|sonde)s? de temp[eé]rature|sensor(?:es)? de temperatura|sensor[ei] di temperatura|датчик\w* температуры|термодатчик\w*|温度传感器"),
    ("current monitor ", r"strom(?:sensor|monitor|mess\w*)|(?:mesure|capteur)s? de courant|(?:medida|medici[oó]n|sensor(?:es)?) de corriente|(?:misura|sensor[ei]) di corrente|"
                         r"(?:измерени\w+|датчик\w*|монитор\w*) тока|电流(?:检测|监测|传感器|采样)(?:芯片|放大器)?"),
    (r"\1 sensor ", r"(pressure|humidity|light)sensor"), ("pressure sensor ", r"druck-?sensor\w*|capteurs? de pression|sensor(?:es)? de presi[oó]n|sensor[ei] di pressione|датчик\w* давления|压力传感器|气压传感器"),
    ("humidity sensor ", r"feuchte?(?:igkeits)?-?sensor\w*|capteurs? d'humidit[eé]|sensor(?:es)? de humedad|sensor[ei] di umidit[aà]|датчик\w* влажности|(?:温)?湿度传感器"),
    ("motion sensor imu ", r"beschleunigungssensor\w*|acc[eé]l[eé]rom[eè]tres?|aceler[oó]metros?|accelerometr[io]|акселерометр\w*|加速度(?:计|传感器)|陀螺仪"),
    ("sensor ", r"capteurs?|sensor[ei]|датчик\w*|传感器"),
    # diodes and transistors, the telling ones first
    ("LED ", r"leuchtdioden?|diodes? [eé]lectroluminescentes?|diodos? (?:led|emisor(?:es)? de luz)|светодиод\w*|发光二极管|发光管"),
    ("photodiode ", r"[fp]h?otodioden?|фотодиод\w*|光电二极管"),
    ("Zener diode ", r"z-?dioden?|zener-?dioden?|diodes? zener|diodos? zener|стабилитрон\w*|稳压二极管|稳压管|齐纳(?:二极管)?"),
    ("Schottky diode ", r"schottky-?dioden?|diodes? schottky|диод\w* шоттки|шоттки|肖特基(?:二极管)?"),
    ("TVS diode ", r"suppressor-?dioden?|супрессор\w*|瞬态(?:电压)?抑制(?:二极管|器)?|TVS管|ESD-?dioden?|静电保护"),
    ("bridge rectifier ", r"br[uü]ckengleichrichter|ponts? (?:de diodes|redresseurs?)|puentes? (?:rectificador(?:es)?|de diodos)|ponte (?:raddrizzatore|a diodi|retificadora)|диодн\w+ мост\w*|整流桥|桥堆"),
    ("rectifier diode ", r"gleichrichter-?(?:dioden?)?|diodes? de redressement|redresseurs?|rectificador(?:es)?|raddrizzator[ei]|выпрямител\w*(?: диод\w*)?|整流(?:二极管|管)"),
    ("switching diode ", r"schalt-?dioden?|импульсн\w+ диод\w*|开关二极管"), ("protection diode ", r"schutz-?dioden?|защитн\w+ диод\w*|保护二极管"), ("clamp diode ", r"klemm-?dioden?|ограничительн\w+ диод\w*|钳位二极管"), ("flyback diode ", r"freilauf-?dioden?|续流二极管"), ("diode ", r"dioden|diodos?|diodi|диод\w*|二极管|ダイオード"),
    ("triac ", r"симистор\w*|双向可控硅"), ("thyristor ", r"тиристор\w*|可控硅|tiristor(?:es)?|tiristor[ei]"), ("JFET ", r"sperrschicht-?fet\w*"),
    ("MOSFET ", r"feldeffekt-?transistor\w*|transistors? [aà] effet de champ|transistor(?:es)? de efecto (?:de )?campo|(?:полев\w+|моп|мдп)[- ]?транзистор\w*|полевик\w*|моп(?![а-я])|mos管|场效应(?:晶体)?管"),
    ("transistor ", r"transistoren|transistor(?:es|i)|транзистор\w*|三极管|晶体管|トランジスタ"),
    # passives and the rest
    ("ferrite bead ", r"ferrit-?perlen?|perles? (?:de )?ferrites?|perlas? de ferrita|ferrite perle|ферритов\w+ (?:бусин\w*|фильтр\w*|шарик\w*)|磁珠"),
    ("varistor ", r"варистор\w*|压敏电阻|varistance"), ("thermistor ", r"hei[sß]+leiter|kaltleiter|thermistances?|termistor(?:es|i|e)?|термистор\w*|терморезистор\w*|热敏电阻"),
    ("potentiometer ", r"potentiom[eè]tres?|potenci[oó]metros?|potenziometr[io]|poti|trimmpoti?|потенциометр\w*|подстроечн\w+(?: резистор\w*)?|переменн\w+ резистор\w*|电位器|可调电阻"),
    ("resettable fuse ", r"polyfuses?|(?:selbst)?r[uü]ck(?:stell|setz)\w+ sicherung(?:en)?|fusibles? r[eé]\w*armables?|самовосстанавлива\w+ предохранител\w*|自恢复保险(?:丝)?"),
    ("fuse ", r"(?:schmelz|fein)?sicherung(?:en)?|fusibles?(?! res)|предохранител\w*|保险丝"),
    ("decoupling capacitor ", r"(?:abblock|entkoppl?ungs|st[uü]tz)-?kondensator(?:en)?|condensateurs? de d[eé]couplage|condensador(?:es)? de desacopl[eo]|condensator[ei] di disaccoppiamento|"
                              r"(?:блокировочн\w+|развязывающ\w+) конденсатор\w*|去耦电容|旁路电容"),
    ("tantalum capacitor ", r"tantal(?:-?kondensator(?:en)?|-?elko)?|condensateurs? (?:au )?tantale|condensador(?:es)? de t[aá]ntalo|condensator[ei] al tantalio|танталов\w+(?: конденсатор\w*)?|钽电容"),
    ("electrolytic capacitor ", r"elkos?|elektrolyt-?kondensator(?:en)?|condensateurs? (?:[eé]lectrolytiques?|chimiques?)|condensador(?:es)? electrol[ií]ticos?|condensator[ei] elettrolitic[io]|"
                                r"электролитическ\w+(?: конденсатор\w*)?|(?:铝)?电解电容"),
    ("ceramic capacitor ", r"keramik-?kondensator(?:en)?|kerko|condensateurs? c[eé]ramiques?|condensador(?:es)? cer[aá]micos?|condensator[ei] ceramic[io]|керамическ\w+(?: конденсатор\w*)?|(?:贴片)?陶瓷电容"),
    ("capacitor ", r"kondensator(?:en)?|condensateurs?|condensador(?:es)?|condensator[ei]|конденсатор\w*|电容(?:器)?|コンデンサ"),
    ("resistor array ", r"widerstands-?(?:netzwerk|array)\w*|r[eé]seaux? de r[eé]sistances?|резисторн\w+ сборк\w+|排阻"),
    ("resistor ", r"\w*widerst[aä]nde?|résistances?|resistencias?|resistenz[ae]|резистор\w*|сопротивлени\w+|电阻(?:器)?"),
    ("inductor ", r"induktivit[aä]t(?:en)?|(?:speicher|leistungs)?drosseln?|spulen?|bobines?|bobinas?|indutt(?:ore|anza)|inductancias?|дроссел\w*|катушк\w+(?: индуктивности)?|индуктивност\w*|电感(?:器)?"),
    ("transformer ", r"[uü]bertrager|transformator\w*|trafos?|transformateurs?|transformador(?:es)?|trasformator[ei]|трансформатор\w*|变压器"),
    ("crystal ", r"schwingquarze?|quarze?|cristal(?:es)?(?! l[ií]quid)|cuarzos?|quarzo|кварцев\w+ резонатор\w*|кварц\w*|резонатор\w*|晶振|晶体(?!管)|水晶振動子"),
    ("filter ", r"filtres?|filtros?|filtri|фильтр\w*|滤波器"), ("relay ", r"relais|rel[eé]s?|rel[eè]|реле|继电器|リレー"),
    ("display ", r"anzeigen?|[eé]crans?|pantallas?|дисплей\w*|显示屏|显示器|数码管"),
    ("test point ", r"(?:test|mess)punkte?|points? de test|puntos? de prueba|punt[oi] di test|контрольн\w+ точк\w*|测试点"),
    ("connector ", r"steckverbinder|stecker|buchsen?|(?:stift|buchsen)leisten?|klemm(?:e|en|leiste)|anschlussklemmen?|connecteurs?|borniers?|embases?|conector(?:es)?|connettor[ei]|morsettier[ae]|"
                   r"разъ[её]м\w*|клеммник\w*|连接器|接插件|排针|排母|接线端子"),
    ("push button ", r"(?:druck)?taster|bouton(?:s|-poussoirs?)?|pulsador(?:es)?|pulsant[ei]|кнопк\w+|按键|轻触开关|按钮"),
    ("switch ", r"schalter|interrupteurs?|interruptor(?:es)?|interruttor[ei]|переключател\w*|выключател\w*|拨码开关|拨动开关"),
    # an LED's colour; the short ones only beside the word LED ('CONN VERT', 'ROT ENC')
    ("infrared ", r"infrarot\w*|infrarouges?|infrarroj[oa]|infraross[oa]|инфракрасн\w+|ик(?=[- ]?led)|红外(?:线)?"),
    ("red ", r"rote?[rsn]?(?= led)|(?<=led )rote?|rouges?|roj[oa]|ross[oa]|vermelh[oa]|красн(?:ый|ого|ая|ые)|红色?"),
    ("green ", r"(?:gr[uü]ne?[rsn]?|verte?s?)(?= led)|(?<=led )(?:gr[uü]ne?|verte?s?)|verde|зел[её]н(?:ый|ого|ая|ые)|(?:翠)?绿色?"),
    ("blue ", r"(?:blaue?[rsn]?|bleue?s?|blu)(?= led)|(?<=led )(?:blaue?|bleue?s?|blu)|azul|син(?:ий|его|яя|ие)|蓝(?!牙)色?"),
    ("yellow ", r"gelbe?[rsn]?(?= led)|(?<=led )gelbe?|jaunes?|amarill[oa]|amarel[oa]|giall[oa]|ж[её]лт(?:ый|ого|ая|ые)|黄色?"),
    ("white ", r"(?:wei(?:ß|ss)e?[rsn]?|blanc(?:he)?s?)(?= led)|(?<=led )(?:wei(?:ß|ss)e?|blanc(?:he)?s?)|blanc[oa]|bianc[oa]|branc[oa]|бел(?:ый|ого|ая|ые)|白色?"),
    ("general purpose ", r"usage g[eé]n[eé]ral|uso general[ei]?|allzweck|общего (?:назначения|применения)|通用型?"),
    # what stands before a use
    (" drives ", r"驱动(?= ?(?!器|芯片)[^\W\d_])"), (" supply for ", r"(?-i:(?:Strom|Spannungs)?[Vv]ersorgung|[Пп]итание)(?= [^\W\d_])"),          # ('питание микроконтроллера')
    ("supply ", r"(?:strom|spannungs)?versorgung|供电|电源(?!管理|芯片|模块|开关)"),
    (" for ", r"f[uü]r|pour|para|для|voor|dla|用于"), (" with ", r"(?-i:mit|avec|с)(?= )"), (" and ", r"(?-i:und|et|и)(?= )"), (" or ", r"(?-i:oder|ou|или)(?= )"), (" from ", r"(?-i:von|aus|от)(?= )"), (" to ", r"(?<!\d )(?-i:к|ко)(?= [а-яё])"),
    # units
    *((rf"\1{ours}", rf"(?<=\d)()\s?{theirs}(?![а-яёa-z])") for ours, theirs in (("V", "В(?:ольт)?"), ("mA", "мА"), ("A", "А(?:мпер)?"), ("mW", "мВт"), ("W", "Вт"), ("uF", "мкФ"),
                                                                            ("nF", "нФ"), ("pF", "пФ"), ("MHz", "МГц"), ("kHz", "кГц"), ("uH", "мкГн"), ("kohm", "[кk]Ом"), ("Mohm", "МОм"), ("ohm", "Ом"))))
_CJK = r"\u3040-\u30ff\u4e00-\u9fff"
_IS_CJK, _LETTER = re.compile(f"[{_CJK}]"), r"a-zà-öø-ÿœłа-яё"


def _umlauts(theirs):
    """'Verstaerker', 'Ruecksetzbare Sicherung': the way German is typed without its own letters."""
    return re.sub(r"\[([aou])([äöü])\]", r"(?:\1e|[\1\2])", theirs)


def _bounded(theirs):
    """Each alternative with a boundary where it begins or ends with a letter of an alphabet; none beside a Chinese or Japanese word."""
    return rf"(?:(?<![{_LETTER}\d])|(?=[{_CJK}]))(?:{theirs})(?:(?![{_LETTER}\d])|(?<=[{_CJK}]))"


_TABLE = [(ours, re.compile("(?i)" + (theirs if "()" in theirs else _bounded(_umlauts(theirs))))) for ours, theirs in _WORDS]          # (one with a () has its own)
_ANY = re.compile("|".join(rx.pattern.removeprefix("(?i)") for _, rx in _TABLE), re.I)


# how lists head a column for remarks
REMARKS = r"notes?|remarks?|hints?|bemerkung\w*|anmerkung\w*|hinweise?|remarques?|notas?|observa\w+|osservazion[ei]|opmerking\w*|uwagi|примечани\w+|备注|備註|注释|备考|備考|メモ"


def _in_place_of(ours, m):
    """`ours` with what the match caught, a space away from a word that Chinese writes against it: 'CAN收发器', 'N沟道MOS管'."""
    text, ours = m.string, ours.replace(r"\1", next((g for g in m.groups() if g), ""))
    before = m.start() and text[m.start() - 1].isalnum() and _IS_CJK.match(m[0][:1])
    after = text[m.end():m.end() + 1].isalnum() and _IS_CJK.match(m[0][-1:])
    return (" " if before else "") + ours + (" " if after else "")


@functools.lru_cache(maxsize=8192)
def english(text):
    """`text` with the part words of other languages in English; a text without any as it is."""
    if not _ANY.search(text):
        return text
    for ours, rx in _TABLE:
        text = rx.sub(functools.partial(_in_place_of, ours), text)
    return re.sub(r" {2,}", " ", text).strip()
