/* Noms d'usage des clubs, par identifiant football-data.org.
 * Format : id: [nom latin (FR et EN), nom arabe]. Un club absent garde le nom reçu. */
(function () {
  "use strict";
  const CLUBS = Object.freeze({
    1: ["Köln", "كولن"], // 1. FC Köln
    2: ["Hoffenheim", "هوفنهايم"], // TSG 1899 Hoffenheim
    3: ["Bayer Leverkusen", "باير ليفركوزن"], // Bayer 04 Leverkusen
    4: ["Borussia Dortmund", "بوروسيا دورتموند"], // Borussia Dortmund
    5: ["Bayern München", "بايرن ميونخ"], // FC Bayern München
    6: ["Schalke 04", "شالكه 04"], // FC Schalke 04
    7: ["Hamburg", "هامبورغ"], // Hamburger SV
    10: ["Stuttgart", "شتوتغارت"], // VfB Stuttgart
    12: ["Werder Bremen", "فيردر بريمن"], // SV Werder Bremen
    15: ["Mainz", "ماينتس"], // 1. FSV Mainz 05
    16: ["Augsburg", "أوغسبورغ"], // FC Augsburg
    17: ["Freiburg", "فرايبورغ"], // SC Freiburg
    18: ["M'gladbach", "بوروسيا مونشنغلادباخ"], // Borussia Mönchengladbach
    19: ["Eintracht Frankfurt", "آينتراخت فرانكفورت"], // Eintracht Frankfurt
    28: ["Union Berlin", "أونيون برلين"], // 1. FC Union Berlin
    29: ["Paderborn", "بادربورن"], // SC Paderborn 07
    57: ["Arsenal", "أرسنال"], // Arsenal FC
    58: ["Aston Villa", "أستون فيلا"], // Aston Villa FC
    61: ["Chelsea", "تشيلسي"], // Chelsea FC
    62: ["Everton", "إيفرتون"], // Everton FC
    63: ["Fulham", "فولهام"], // Fulham FC
    64: ["Liverpool", "ليفربول"], // Liverpool FC
    65: ["Manchester City", "مانشستر سيتي"], // Manchester City FC
    66: ["Manchester United", "مانشستر يونايتد"], // Manchester United FC
    67: ["Newcastle", "نيوكاسل"], // Newcastle United FC
    71: ["Sunderland", "سندرلاند"], // Sunderland AFC
    73: ["Tottenham", "توتنهام"], // Tottenham Hotspur FC
    77: ["Athletic Club", "أتلتيك بلباو"], // Athletic Club
    78: ["Atlético Madrid", "أتلتيكو مدريد"], // Club Atlético de Madrid
    79: ["Osasuna", "أوساسونا"], // CA Osasuna
    80: ["Espanyol", "إسبانيول"], // RCD Espanyol de Barcelona
    81: ["Barcelona", "برشلونة"], // FC Barcelona
    82: ["Getafe", "خيتافي"], // Getafe CF
    84: ["Málaga", "مالقة"], // Málaga CF
    86: ["Real Madrid", "ريال مدريد"], // Real Madrid CF
    87: ["Rayo Vallecano", "رايو فاليكانو"], // Rayo Vallecano de Madrid
    88: ["Levante", "ليفانتي"], // Levante UD
    90: ["Real Betis", "ريال بيتيس"], // Real Betis Balompié
    92: ["Real Sociedad", "ريال سوسيداد"], // Real Sociedad de Fútbol
    94: ["Villarreal", "فياريال"], // Villarreal CF
    95: ["Valencia", "فالنسيا"], // Valencia CF
    98: ["AC Milan", "ميلان"], // AC Milan
    99: ["Fiorentina", "فيورنتينا"], // ACF Fiorentina
    100: ["Roma", "روما"], // AS Roma
    102: ["Atalanta", "أتالانتا"], // Atalanta BC
    103: ["Bologna", "بولونيا"], // Bologna FC 1909
    104: ["Cagliari", "كالياري"], // Cagliari Calcio
    107: ["Genoa", "جنوى"], // Genoa CFC
    108: ["Inter", "إنتر ميلان"], // FC Internazionale Milano
    109: ["Juventus", "يوفنتوس"], // Juventus FC
    110: ["Lazio", "لاتسيو"], // SS Lazio
    112: ["Parma", "بارما"], // Parma Calcio 1913
    113: ["Napoli", "نابولي"], // SSC Napoli
    115: ["Udinese", "أودينيزي"], // Udinese Calcio
    263: ["Alavés", "ألافيس"], // Deportivo Alavés
    285: ["Elche", "إلتشي"], // Elche CF
    322: ["Hull City", "هال سيتي"], // Hull City AFC
    341: ["Leeds United", "ليدز يونايتد"], // Leeds United FC
    349: ["Ipswich Town", "إيبسويتش تاون"], // Ipswich Town FC
    351: ["Nottingham Forest", "نوتنغهام فورست"], // Nottingham Forest FC
    354: ["Crystal Palace", "كريستال بالاس"], // Crystal Palace FC
    397: ["Brighton", "برايتون"], // Brighton & Hove Albion FC
    402: ["Brentford", "برينتفورد"], // Brentford FC
    454: ["Venezia", "فينيسيا"], // Venezia FC
    470: ["Frosinone", "فروزينوني"], // Frosinone Calcio
    471: ["Sassuolo", "ساسولو"], // US Sassuolo Calcio
    498: ["Sporting CP", "سبورتينغ لشبونة"], // Sporting Clube de Portugal
    503: ["Porto", "بورتو"], // FC Porto
    511: ["Toulouse", "تولوز"], // Toulouse FC
    512: ["Brest", "بريست"], // Stade Brestois 29
    516: ["Marseille", "مارسيليا"], // Olympique de Marseille
    519: ["Auxerre", "أوكسير"], // AJ Auxerre
    521: ["Lille", "ليل"], // Lille OSC
    522: ["Nice", "نيس"], // OGC Nice
    523: ["Lyon", "ليون"], // Olympique Lyonnais
    524: ["Paris Saint-Germain", "باريس سان جيرمان"], // Paris Saint-Germain FC
    525: ["Lorient", "لوريان"], // FC Lorient
    529: ["Rennes", "رين"], // Stade Rennais FC 1901
    531: ["Troyes", "تروا"], // ES Troyes AC
    532: ["Angers", "أنجيه"], // Angers SCO
    533: ["Le Havre", "لوهافر"], // Le Havre AC
    535: ["Le Mans", "لومان"], // Le Mans FC
    546: ["Lens", "لانس"], // Racing Club de Lens
    548: ["Monaco", "موناكو"], // AS Monaco FC
    558: ["Celta Vigo", "سيلتا فيغو"], // RC Celta de Vigo
    559: ["Sevilla", "إشبيلية"], // Sevilla FC
    560: ["Deportivo La Coruña", "ديبورتيفو لاكورونيا"], // RC Deportivo La Coruña
    576: ["Strasbourg", "ستراسبورغ"], // RC Strasbourg Alsace
    586: ["Torino", "تورينو"], // Torino FC
    610: ["Galatasaray", "غلطة سراي"], // Galatasaray SK
    613: ["Fenerbahçe", "فنربخشة"], // Fenerbahçe SK
    666: ["Twente", "تفينتي"], // FC Twente '65
    670: ["Excelsior", "إكسلسيور"], // SBV Excelsior
    672: ["Willem II", "فيليم تفيه"], // Willem II Tilburg
    673: ["Heerenveen", "هيرينفين"], // SC Heerenveen
    674: ["PSV", "بي إس في آيندهوفن"], // PSV
    675: ["Feyenoord", "فينورد"], // Feyenoord Rotterdam
    676: ["Utrecht", "أوتريخت"], // FC Utrecht
    677: ["Groningen", "خرونينغن"], // FC Groningen
    678: ["Ajax", "أياكس"], // AFC Ajax
    680: ["ADO Den Haag", "أدو دين هاخ"], // ADO Den Haag
    682: ["AZ", "إيه زد ألكمار"], // AZ
    684: ["PEC Zwolle", "زفوله"], // PEC Zwolle
    718: ["Go Ahead Eagles", "غو أهيد إيغلز"], // Go Ahead Eagles
    719: ["Elversberg", "إلفرسبرغ"], // SV 07 Elversberg
    721: ["RB Leipzig", "لايبزيغ"], // RB Leipzig
    851: ["Club Brugge", "كلوب بروج"], // Club Brugge KV
    930: ["Slavia Praha", "سلافيا براغ"], // SK Slavia Praha
    1044: ["Bournemouth", "بورنموث"], // AFC Bournemouth
    1045: ["Paris FC", "باريس إف سي"], // Paris FC
    1076: ["Coventry City", "كوفنتري سيتي"], // Coventry City FC
    1887: ["Shakhtar Donetsk", "شاختار دونيتسك"], // FK Shakhtar Donetsk
    1899: ["AEK", "آيك أثينا"], // PAE AEK
    1909: ["Cambuur", "كامبور"], // SC Cambuur-Leeuwarden
    1912: ["Telstar", "تيلستار"], // Telstar 1963
    1915: ["NEC", "إن إي سي نيميخن"], // NEC
    1920: ["Fortuna Sittard", "فورتونا سيتارد"], // Fortuna Sittard
    2016: ["LASK", "لاسك"], // LASK Linz
    5335: ["Racing Santander", "راسينغ سانتاندير"], // Real Racing Club de Santander
    5720: ["Viking", "فايكنغ"], // Viking FK
    5721: ["Bodø/Glimt", "بودو/غليمت"], // FK Bodø/Glimt
    5890: ["Lecce", "ليتشي"], // US Lecce
    5911: ["Monza", "مونزا"], // AC Monza
    6806: ["Sparta Rotterdam", "سبارتا روتردام"], // Sparta Rotterdam
    7397: ["Como", "كومو"], // Como 1907
    7509: ["Slovan Bratislava", "سلوفان براتيسلافا"], // ŠK Slovan Bratislava
    10233: ["Sabah", "صباح"], // Sabah FK
  });

  function name(teamId, fallback, lang) {
    const id = Number(teamId);
    if (!Number.isInteger(id) || !Object.prototype.hasOwnProperty.call(CLUBS, id)) return fallback;
    return CLUBS[id][lang === "ar" ? 1 : 0];
  }

  window.PitchsideClubs = Object.freeze({ name });
})();
