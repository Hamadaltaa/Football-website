/* ==========================================================================
   Pitchside — app.js
   Page football de démonstration : i18n FR/EN/AR (RTL), données de démo
   isolées, couche API prête à brancher.
   ========================================================================== */

/* --------------------------------------------------------------------------
   1. Configuration
   -------------------------------------------------------------------------- */

/** Marque (générique, à remplacer librement). */
const BRAND = "Pitchside";

/**
 * Branchement API.
 * FastAPI local :
 *   GET /api/scores?lang={fr|en|ar}
 *   GET /api/standings/{PL|FL1|PD|SA|BL1}
 * news n'a pas encore d'endpoint : DEMO_DATA. Les scores et classements y
 * retombent automatiquement si le serveur est éteint (fallbackToDemo).
 */
const API_CONFIG = {
  useDemo: false,
  baseUrl: "https://football-website-production.up.railway.app",
   timeoutMs: 5000,
  fallbackToDemo: true,
  endpoints: {
    fixtures: "/api/scores?lang={lang}",
    standings: "/api/standings/{comp}",
    news: null,
  },
  /** Compétitions affichées dans le bloc Classements (ordre des cartes). */
  standingsLeagues: ["PL", "FL1"],
  /** Rafraîchissement automatique (ms). 0 = désactivé. */
  pollMs: {
    fixtures: 30000,
    standings: 300000,
    news: 120000,
  },
};

/* --------------------------------------------------------------------------
   2. Traductions
   -------------------------------------------------------------------------- */

const I18N = {
  fr: {
    "meta.title": "Pitchside — Football : scores, actualités, classements",
    "meta.description":
      "Scores en direct, actualités et classements de football. Maquette de démonstration.",
    "a11y.skip": "Aller au contenu",
    "brand.tag": "FOOTBALL",

    "actions.langLabel": "Langue",
    "actions.subscribe": "S'abonner",
    "actions.login": "Connexion",

    "nav.home": "Accueil",
    "nav.sports": "Sports",
    "nav.scores": "Scores",
    "nav.watch": "Watch",
    "nav.bet": "Paris",
    "nav.more": "Plus",
    "nav.footballAria": "Navigation football",
    "nav.mainAria": "Navigation principale",

    "subnav.home": "Accueil",
    "subnav.news": "Actualités",
    "subnav.watch": "Watch",
    "subnav.scoresFixtures": "Scores & Matchs",
    "subnav.tables": "Classements",
    "subnav.transfers": "Transferts",
    "subnav.teams": "Équipes",
    "subnav.competitions": "Compétitions",

    "sections.topStories": "À la une",
    "sections.fixtures": "Scores & Matchs",
    "sections.allScores": "Tous les scores",
    "sections.tables": "Classements",
    "sections.fullTable": "Classement complet",
    "sections.latestNews": "Dernières actualités",
    "sections.allNews": "Toute l'actualité",

    "status.liveShort": "LIVE",
    "status.live": "En direct",
    "status.ht": "Mi-temps",
    "status.ft": "Terminé",
    "status.scheduled": "À venir",
    "status.postponed": "Reporté",

    "fixtures.loading": "Chargement des rencontres…",
    "fixtures.empty": "Aucune rencontre à afficher.",
    "fixtures.error": "Impossible de charger les rencontres.",
    "fixtures.retry": "Réessayer",
    "standings.empty": "Classement indisponible.",

    "table.pos": "Pos",
    "table.team": "Équipe",
    "table.pl": "J",
    "table.w": "G",
    "table.d": "N",
    "table.l": "P",
    "table.gf": "BP",
    "table.ga": "BC",
    "table.gd": "Diff",
    "table.pts": "Pts",

    "table.pos.full": "Position",
    "table.team.full": "Équipe",
    "table.pl.full": "Matchs joués",
    "table.w.full": "Gagnés",
    "table.d.full": "Nuls",
    "table.l.full": "Perdus",
    "table.gf.full": "Buts pour",
    "table.ga.full": "Buts contre",
    "table.gd.full": "Différence de buts",
    "table.pts.full": "Points",

    "footer.note":
      "Maquette de démonstration — données fictives, aucun actif sous licence.",
    "footer.about": "À propos",
    "footer.privacy": "Confidentialité",
    "footer.cookies": "Cookies",
    "footer.accessibility": "Accessibilité",
    "footer.aria": "Liens de pied de page",
  },

  en: {
    "meta.title": "Pitchside — Football: scores, news, standings",
    "meta.description":
      "Live scores, football news and league tables. Demo layout.",
    "a11y.skip": "Skip to content",
    "brand.tag": "FOOTBALL",

    "actions.langLabel": "Language",
    "actions.subscribe": "Get access",
    "actions.login": "Log in",

    "nav.home": "Home",
    "nav.sports": "Sports",
    "nav.scores": "Scores",
    "nav.watch": "Watch",
    "nav.bet": "Betting",
    "nav.more": "More",
    "nav.footballAria": "Football navigation",
    "nav.mainAria": "Main navigation",

    "subnav.home": "Home",
    "subnav.news": "News",
    "subnav.watch": "Watch",
    "subnav.scoresFixtures": "Scores & Fixtures",
    "subnav.tables": "Tables",
    "subnav.transfers": "Transfers",
    "subnav.teams": "Teams",
    "subnav.competitions": "Competitions",

    "sections.topStories": "Top Stories",
    "sections.fixtures": "Scores & Fixtures",
    "sections.allScores": "All scores",
    "sections.tables": "Tables",
    "sections.fullTable": "Full table",
    "sections.latestNews": "Latest News",
    "sections.allNews": "All news",

    "status.liveShort": "LIVE",
    "status.live": "Live",
    "status.ht": "Half-time",
    "status.ft": "Full time",
    "status.scheduled": "Scheduled",
    "status.postponed": "Postponed",

    "fixtures.loading": "Loading fixtures…",
    "fixtures.empty": "No fixtures to display.",
    "fixtures.error": "Could not load fixtures.",
    "fixtures.retry": "Try again",
    "standings.empty": "Standings unavailable.",

    "table.pos": "Pos",
    "table.team": "Team",
    "table.pl": "P",
    "table.w": "W",
    "table.d": "D",
    "table.l": "L",
    "table.gf": "GF",
    "table.ga": "GA",
    "table.gd": "GD",
    "table.pts": "Pts",

    "table.pos.full": "Position",
    "table.team.full": "Team",
    "table.pl.full": "Played",
    "table.w.full": "Won",
    "table.d.full": "Drawn",
    "table.l.full": "Lost",
    "table.gf.full": "Goals for",
    "table.ga.full": "Goals against",
    "table.gd.full": "Goal difference",
    "table.pts.full": "Points",

    "footer.note":
      "Demo layout — fictional data, no licensed assets.",
    "footer.about": "About",
    "footer.privacy": "Privacy",
    "footer.cookies": "Cookies",
    "footer.accessibility": "Accessibility",
    "footer.aria": "Footer links",
  },

  ar: {
    "meta.title": "بيتشسايد — كرة القدم: النتائج والأخبار والترتيب",
    "meta.description":
      "نتائج مباشرة وأخبار وترتيب فرق كرة القدم. نموذج تجريبي.",
    "a11y.skip": "انتقل إلى المحتوى",
    "brand.tag": "كرة القدم",

    "actions.langLabel": "اللغة",
    "actions.subscribe": "اشترك",
    "actions.login": "تسجيل الدخول",

    "nav.home": "الرئيسية",
    "nav.sports": "الرياضات",
    "nav.scores": "النتائج",
    "nav.watch": "مشاهدة",
    "nav.bet": "الرهانات",
    "nav.more": "المزيد",
    "nav.footballAria": "تصفح كرة القدم",
    "nav.mainAria": "التنقل الرئيسي",

    "subnav.home": "الرئيسية",
    "subnav.news": "الأخبار",
    "subnav.watch": "مشاهدة",
    "subnav.scoresFixtures": "النتائج والمباريات",
    "subnav.tables": "الترتيب",
    "subnav.transfers": "الانتقالات",
    "subnav.teams": "الفرق",
    "subnav.competitions": "المسابقات",

    "sections.topStories": "أبرز الأخبار",
    "sections.fixtures": "النتائج والمباريات",
    "sections.allScores": "كل النتائج",
    "sections.tables": "الترتيب",
    "sections.fullTable": "الترتيب الكامل",
    "sections.latestNews": "آخر الأخبار",
    "sections.allNews": "كل الأخبار",

    "status.liveShort": "مباشر",
    "status.live": "مباشر",
    "status.ht": "استراحة",
    "status.ft": "انتهت",
    "status.scheduled": "قادمة",
    "status.postponed": "مؤجلة",

    "fixtures.loading": "جارٍ تحميل المباريات…",
    "fixtures.empty": "لا توجد مباريات لعرضها.",
    "fixtures.error": "تعذّر تحميل المباريات.",
    "fixtures.retry": "إعادة المحاولة",
    "standings.empty": "الترتيب غير متاح.",

    "table.pos": "المركز",
    "table.team": "الفريق",
    "table.pl": "لعب",
    "table.w": "فاز",
    "table.d": "تعادل",
    "table.l": "خسر",
    "table.gf": "له",
    "table.ga": "عليه",
    "table.gd": "الفارق",
    "table.pts": "النقاط",

    "table.pos.full": "المركز",
    "table.team.full": "الفريق",
    "table.pl.full": "المباريات الملعوبة",
    "table.w.full": "الفوز",
    "table.d.full": "التعادل",
    "table.l.full": "الخسارة",
    "table.gf.full": "الأهداف المسجلة",
    "table.ga.full": "الأهداف المستقبلة",
    "table.gd.full": "فارق الأهداف",
    "table.pts.full": "النقاط",

    "footer.note":
      "نموذج تجريبي — بيانات افتراضية دون أي أصول مرخّصة.",
    "footer.about": "من نحن",
    "footer.privacy": "الخصوصية",
    "footer.cookies": "ملفات الكوكيز",
    "footer.accessibility": "إمكانية الوصول",
    "footer.aria": "روابط التذييل",
  },
};

/* --------------------------------------------------------------------------
   3. Données de démonstration
   Remplacer cet objet par la réponse de votre API (voir adaptateurs).
   -------------------------------------------------------------------------- */

const DEMO_DATA = {
  news: [
    {
      id: "n1",
      kicker: { fr: "Analyse", en: "Analysis", ar: "تحليل" },
      title: {
        fr: "Le derby bascule dans les dix dernières minutes",
        en: "The derby turns inside the final ten minutes",
        ar: "الديربي يحسم في الدقائق العشر الأخيرة",
      },
      summary: {
        fr: "Menés à la pause, les visiteurs ont renversé la rencontre grâce à deux entrées décisives.",
        en: "Trailing at the break, the visitors turned the game around thanks to two decisive substitutions.",
        ar: "كانوا متأخرين في الشوط الأول، لكن التبديلات الحاسمة قلبت المباراة لصالح الضيوف.",
      },
      publishedAt: "2026-12-10T15:40:00Z",
      tag: { fr: "Premier League", en: "Premier League", ar: "الدوري الممتاز" },
    },
    {
      id: "n2",
      kicker: { fr: "Transferts", en: "Transfers", ar: "الانتقالات" },
      title: {
        fr: "Un milieu de terrain arrive en prêt jusqu'à la fin de saison",
        en: "Midfielder joins on loan until the end of the season",
        ar: "لاعب وسط ينضم على سبيل الإعارة حتى نهاية الموسم",
      },
      summary: {
        fr: "Le club a officialisé l'accord ce matin, avec une option d'achat.",
        en: "The club confirmed the agreement this morning, including an option to buy.",
        ar: "أعلن النادي عن الاتفاق صباح اليوم مع خيار الشراء.",
      },
      publishedAt: "2026-12-10T11:05:00Z",
      tag: { fr: "Mercato", en: "Transfers", ar: "سوق الانتقالات" },
    },
    {
      id: "n3",
      kicker: { fr: "Infirmerie", en: "Team news", ar: "أخبار الفريق" },
      title: {
        fr: "L'entraîneur confirme le retour de son capitaine",
        en: "Manager confirms his captain is back in contention",
        ar: "المدرب يؤكد عودة قائده إلى التشكيلة",
      },
      summary: {
        fr: "Absent depuis trois semaines, le défenseur central devrait débuter sur le banc.",
        en: "Out for three weeks, the centre-back is expected to start on the bench.",
        ar: "غاب ثلاثة أسابيع، ومن المتوقع أن يبدأ قلب الدفاع من مقاعد البدلاء.",
      },
      publishedAt: "2026-12-10T09:20:00Z",
      tag: { fr: "Effectif", en: "Squad", ar: "التشكيلة" },
    },
    {
      id: "n4",
      kicker: { fr: "Résumé", en: "Highlights", ar: "ملخص" },
      title: {
        fr: "Les cinq buts de la soirée, action par action",
        en: "All five goals from last night, action by action",
        ar: "أهداف الأمس الخمسة، هجمة بهجمة",
      },
      summary: {
        fr: "Retour sur une soirée prolifique, entre frappes de loin et erreurs défensives.",
        en: "A look back at a prolific night of long-range strikes and defensive mistakes.",
        ar: "نظرة على ليلة حافلة بالتصويبات البعيدة والأخطاء الدفاعية.",
      },
      publishedAt: "2026-12-09T22:55:00Z",
      tag: { fr: "Résultats", en: "Results", ar: "النتائج" },
    },
    {
      id: "n5",
      kicker: { fr: "Classement", en: "Standings", ar: "الترتيب" },
      title: {
        fr: "La course à l'Europe se resserre en haut de tableau",
        en: "The race for Europe tightens at the top",
        ar: "سباق أوروبا يشتد في قمة الجدول",
      },
      summary: {
        fr: "Quatre équipes se tiennent en trois points avant la trêve hivernale.",
        en: "Four teams are separated by three points before the winter break.",
        ar: "أربعة فرق تفصلها ثلاث نقاط قبل العطلة الشتوية.",
      },
      publishedAt: "2026-12-09T18:10:00Z",
      tag: { fr: "Analyse", en: "Analysis", ar: "تحليل" },
    },
    {
      id: "n6",
      kicker: { fr: "Interview", en: "Interview", ar: "حوار" },
      title: {
        fr: "Le gardien appelle à la patience avant le choc",
        en: "Goalkeeper calls for patience before the clash",
        ar: "الحارس يدعو إلى الصبر قبل القمة",
      },
      summary: {
        fr: "Le portier estime que son équipe doit « rester calme » malgré la série en cours.",
        en: "The keeper believes his side must stay calm despite their current run.",
        ar: "يرى الحارس أن فريقه يجب أن يحافظ على هدوئه رغم سلسلة النتائج الحالية.",
      },
      publishedAt: "2026-12-09T14:00:00Z",
      tag: { fr: "Effectif", en: "Squad", ar: "التشكيلة" },
    },
    {
      id: "n7",
      kicker: { fr: "Féminines", en: "Women's football", ar: "كرة القدم النسائية" },
      title: {
        fr: "Le championnat féminin adopte un nouveau format",
        en: "Women's league confirms a new format",
        ar: "الدوري النسائي يعتمد نظامًا جديدًا",
      },
      summary: {
        fr: "Deux journées supplémentaires et une phase finale à quatre équipes.",
        en: "Two extra matchdays and a four-team play-off phase.",
        ar: "جولتان إضافيتان ومرحلة نهائية بمشاركة أربعة فرق.",
      },
      publishedAt: "2026-12-08T16:30:00Z",
      tag: { fr: "Compétitions", en: "Competitions", ar: "المسابقات" },
    },
  ],

  fixtures: [
    {
      date: "2026-12-09",
      matches: [
        {
          id: "m1",
          time: "20:00",
          status: "ft",
          home: { name: "Arsenal", short: "ARS", color: "#c8102e" },
          away: { name: "Real Madrid", short: "RMA", color: "#1b3ef0" },
          score: { home: 2, away: 4 },
        },
        {
          id: "m2",
          time: "20:00",
          status: "ft",
          home: { name: "Bayern", short: "BAY", color: "#c8102e" },
          away: { name: "Inter", short: "INT", color: "#0a1a8a" },
          score: { home: 1, away: 1 },
        },
      ],
    },
    {
      date: "2026-12-10",
      matches: [
        {
          id: "m3",
          time: "18:30",
          status: "live",
          minute: 67,
          home: { name: "Manchester City", short: "MCI", color: "#3d9be9" },
          away: { name: "Brighton", short: "BHA", color: "#0057b8" },
          score: { home: 1, away: 0 },
        },
        {
          id: "m4",
          time: "19:00",
          status: "ht",
          minute: 45,
          home: { name: "Liverpool", short: "LIV", color: "#c8102e" },
          away: { name: "Chelsea", short: "CHE", color: "#034694" },
          score: { home: 2, away: 2 },
        },
        {
          id: "m5",
          time: "20:00",
          status: "scheduled",
          home: { name: "Newcastle", short: "NEW", color: "#241f20" },
          away: { name: "Tottenham", short: "TOT", color: "#132257" },
          score: null,
        },
      ],
    },
    {
      date: "2026-12-11",
      matches: [
        {
          id: "m6",
          time: "17:30",
          status: "scheduled",
          home: { name: "Aston Villa", short: "AVL", color: "#670e36" },
          away: { name: "Manchester United", short: "MUN", color: "#da020e" },
          score: null,
        },
        {
          id: "m7",
          time: "20:00",
          status: "scheduled",
          home: { name: "Arsenal", short: "ARS", color: "#c8102e" },
          away: { name: "Liverpool", short: "LIV", color: "#c8102e" },
          score: null,
        },
      ],
    },
  ],

  standings: [
    {
      id: "pl",
      name: {
        fr: "Premier League",
        en: "Premier League",
        ar: "الدوري الإنجليزي الممتاز",
      },
      rows: [
        { pos: 1, team: "Arsenal", short: "ARS", color: "#c8102e", played: 14, won: 9, drawn: 4, lost: 1, gf: 21, ga: 11, pts: 31 },
        { pos: 2, team: "Manchester City", short: "MCI", color: "#3d9be9", played: 14, won: 8, drawn: 3, lost: 3, gf: 27, ga: 17, pts: 27 },
        { pos: 3, team: "Liverpool", short: "LIV", color: "#c8102e", played: 14, won: 7, drawn: 4, lost: 3, gf: 21, ga: 15, pts: 25 },
        { pos: 4, team: "Chelsea", short: "CHE", color: "#034694", played: 14, won: 7, drawn: 3, lost: 4, gf: 24, ga: 18, pts: 24 },
        { pos: 5, team: "Tottenham", short: "TOT", color: "#132257", played: 14, won: 6, drawn: 4, lost: 4, gf: 22, ga: 19, pts: 22 },
        { pos: 6, team: "Newcastle", short: "NEW", color: "#241f20", played: 14, won: 6, drawn: 3, lost: 5, gf: 20, ga: 18, pts: 21 },
        { pos: 7, team: "Manchester United", short: "MUN", color: "#da020e", played: 14, won: 5, drawn: 4, lost: 5, gf: 18, ga: 19, pts: 19 },
        { pos: 8, team: "Aston Villa", short: "AVL", color: "#670e36", played: 14, won: 5, drawn: 3, lost: 6, gf: 17, ga: 20, pts: 18 },
      ],
    },
    {
      id: "championship",
      name: {
        fr: "Championship",
        en: "Championship",
        ar: "دوري البطولة",
      },
      rows: [
        { pos: 1, team: "Leicester", short: "LEI", color: "#003090", played: 17, won: 11, drawn: 3, lost: 3, gf: 31, ga: 17, pts: 36 },
        { pos: 2, team: "Ipswich", short: "IPS", color: "#0044a9", played: 17, won: 10, drawn: 4, lost: 3, gf: 29, ga: 18, pts: 34 },
        { pos: 3, team: "Leeds", short: "LEE", color: "#1d428a", played: 17, won: 9, drawn: 5, lost: 3, gf: 27, ga: 16, pts: 32 },
        { pos: 4, team: "Southampton", short: "SOU", color: "#d71920", played: 17, won: 9, drawn: 4, lost: 4, gf: 26, ga: 19, pts: 31 },
        { pos: 5, team: "Norwich", short: "NOR", color: "#00a650", played: 17, won: 8, drawn: 5, lost: 4, gf: 25, ga: 21, pts: 29 },
        { pos: 6, team: "Coventry", short: "COV", color: "#66b3e6", played: 17, won: 7, drawn: 6, lost: 4, gf: 22, ga: 19, pts: 27 },
        { pos: 7, team: "Middlesbrough", short: "MID", color: "#e21a23", played: 17, won: 7, drawn: 4, lost: 6, gf: 21, ga: 20, pts: 25 },
        { pos: 8, team: "West Brom", short: "WBA", color: "#122f67", played: 17, won: 6, drawn: 6, lost: 5, gf: 19, ga: 18, pts: 24 },
      ],
    },
  ],
};

/* --------------------------------------------------------------------------
   4. État & utilitaires
   -------------------------------------------------------------------------- */

const LOCALES = { fr: "fr-FR", en: "en-GB", ar: "ar-EG-u-nu-latn" };
const STORAGE_KEY = "pitchside.lang";

const state = {
  lang: "fr",
  data: { news: [], fixtures: [], standings: [] },
  loaded: { news: false, fixtures: false, standings: false },
};

const $ = (sel, root = document) => root.querySelector(sel);

const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (chr) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[chr]);

/** Traduit une clé pour la langue courante (repli : en, puis la clé). */
function t(key) {
  return I18N[state.lang]?.[key] ?? I18N.en[key] ?? key;
}

/** Sélectionne la variante linguistique d'un champ localisé. */
function loc(field) {
  if (field == null) return "";
  if (typeof field === "string") return field;
  return field[state.lang] ?? field.en ?? Object.values(field)[0] ?? "";
}

function fmtDay(isoDate) {
  const date = new Date(`${isoDate}T12:00:00`);
  const text = new Intl.DateTimeFormat(LOCALES[state.lang], {
    weekday: "long",
    day: "numeric",
    month: "long",
  }).format(date);
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function fmtRelative(iso) {
  const diff = new Date(iso).getTime() - Date.now();
  const abs = Math.abs(diff);
  const rtf = new Intl.RelativeTimeFormat(LOCALES[state.lang], { numeric: "auto" });
  const units = [
    [86400000, "day"],
    [3600000, "hour"],
    [60000, "minute"],
  ];
  for (const [ms, unit] of units) {
    if (abs >= ms) return rtf.format(Math.round(diff / ms), unit);
  }
  return rtf.format(0, "minute");
}

/* --------------------------------------------------------------------------
   5. Couche API
   -------------------------------------------------------------------------- */

async function apiGet(path) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), API_CONFIG.timeoutMs);
  try {
    const response = await fetch(`${API_CONFIG.baseUrl}${path}`, {
      signal: controller.signal,
      headers: { Accept: "application/json" },
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return await response.json();
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Adaptateurs : chaque fonction reçoit la réponse brute de l'API et renvoie
 * la structure attendue par le rendu (voir DEMO_DATA).
 */

/** Statuts textuels renvoyés par l'API, toutes langues confondues. */
const STATUS_ALIASES = {
  live: ["live", "en direct", "مباشر", "in play", "inplay", "playing"],
  ht: ["ht", "half-time", "half time", "halftime", "mi-temps", "mi temps", "استراحة"],
  ft: ["ft", "full-time", "full time", "fulltime", "finished", "terminé", "termine", "انتهت"],
  scheduled: ["scheduled", "à venir", "a venir", "upcoming", "not started", "قادمة"],
  postponed: ["postponed", "reporté", "reporte", "cancelled", "canceled", "مؤجلة"],
};

/** Normalise "En direct", "75'", "FT"… en statut interne + minute. */
function parseScoreStatus(raw) {
  const text = String(raw ?? "").trim();
  const minute = text.match(/^(\d{1,3})\s*['’]?$/);

  if (minute) return { status: "live", minute: Number(minute[1]) };

  const normalized = text.toLowerCase().replace(/\s+/g, " ");
  for (const [status, aliases] of Object.entries(STATUS_ALIASES)) {
    if (aliases.includes(normalized)) return { status, minute: null };
  }

  // Statut inconnu : on affichera le libellé brut renvoyé par l'API.
  return { status: "other", minute: null, label: text };
}

const BADGE_COLORS = [
  "#c8102e", "#034694", "#132257", "#0057b8", "#670e36",
  "#241f20", "#0a7d33", "#8b1e3f", "#1b3ef0", "#a35b00",
];

const TEAM_STOPWORDS = new Set([
  "le", "la", "les", "l", "de", "du", "des", "the",
  "fc", "cf", "ac", "as", "us", "sc", "afc", "cd", "ca",
  "sv", "vfl", "vfb", "ss", "ssc", "ud", "rc", "rcd", "club",
]);

/** Code court (3 lettres) déduit du nom d'équipe. */
function teamShort(name) {
  const cleaned = String(name ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
  const words = cleaned.split(/\s+/).filter(Boolean);
  const picked =
    words.find((word) => !TEAM_STOPWORDS.has(word.toLowerCase().replace(/[^a-z0-9]/g, ""))) ??
    words[0] ??
    "";
  return picked.slice(0, 3).toUpperCase() || "?";
}

/** Couleur de vignette stable pour une équipe donnée. */
function teamColor(name) {
  const text = String(name ?? "");
  let hash = 0;
  for (let i = 0; i < text.length; i++) {
    hash = (hash * 31 + text.charCodeAt(i)) >>> 0;
  }
  return BADGE_COLORS[hash % BADGE_COLORS.length];
}

/**
 * GET /api/scores renvoie une liste plate :
 * { id, competition, home_team, away_team, home_score, away_score, status }
 * On regroupe par compétition pour alimenter les blocs du rendu.
 */
function adaptScores(payload) {
  const rows = Array.isArray(payload) ? payload : payload?.scores ?? [];
  const groups = new Map();
  const today = new Date().toISOString().slice(0, 10);

  for (const row of rows) {
    const competition = String(row.competition ?? "").trim() || "Football";
    if (!groups.has(competition)) {
      groups.set(competition, { date: today, label: competition, matches: [] });
    }

    const { status, minute, label } = parseScoreStatus(row.status);
    const hasScore =
      Number.isFinite(row.home_score) && Number.isFinite(row.away_score);

    groups.get(competition).matches.push({
      id: String(row.id ?? `${competition}-${groups.get(competition).matches.length}`),
      time: "",
      status,
      minute,
      statusLabel: label,
      home: {
        name: row.home_team,
        short: teamShort(row.home_team),
        color: teamColor(row.home_team),
      },
      away: {
        name: row.away_team,
        short: teamShort(row.away_team),
        color: teamColor(row.away_team),
      },
      score: hasScore ? { home: row.home_score, away: row.away_score } : null,
    });
  }

  return [...groups.values()];
}

/** Noms localisés des compétitions connues (le code sert de repli). */
const LEAGUE_NAMES = {
  PL: { fr: "Premier League", en: "Premier League", ar: "الدوري الإنجليزي الممتاز" },
  FL1: { fr: "Ligue 1", en: "Ligue 1", ar: "الدوري الفرنسي" },
  PD: { fr: "Liga", en: "LaLiga", ar: "الدوري الإسباني" },
  SA: { fr: "Serie A", en: "Serie A", ar: "الدوري الإيطالي" },
  BL1: { fr: "Bundesliga", en: "Bundesliga", ar: "الدوري الألماني" },
};

/**
 * GET /api/standings/{comp} renvoie une liste plate :
 * { position, team, played, won, draw, lost, goal_diff, points }
 */
function adaptStandings(payload, code) {
  const rows = (Array.isArray(payload) ? payload : payload?.standings ?? [])
    .map((row) => {
      const name = String(row.team ?? row.name ?? "").trim();
      return {
        pos: Number(row.position ?? row.pos ?? 0),
        team: name,
        short: teamShort(name),
        color: teamColor(name),
        played: row.played ?? 0,
        won: row.won ?? 0,
        drawn: row.draw ?? row.drawn ?? 0,
        lost: row.lost ?? 0,
        gd: Number(row.goal_diff ?? row.gd ?? 0),
        pts: row.points ?? row.pts ?? 0,
      };
    })
    .sort((a, b) => a.pos - b.pos);

  return {
    id: code,
    name: LEAGUE_NAMES[code] ?? { fr: code, en: code, ar: code },
    rows,
  };
}

const adapters = {
  news: (payload) => payload.items ?? payload.news ?? payload,
  fixtures: adaptScores,
  standings: (entries) => entries.map(({ code, data }) => adaptStandings(data, code)),
};

/** Évite de répéter le même avertissement de repli à chaque polling. */
const warned = new Set();

/** Construit l'URL de l'endpoint avec la langue active. */
function buildPath(key) {
  const today = new Date().toISOString().slice(0, 10);
  return API_CONFIG.endpoints[key]
    .replace("{today}", today)
    .replace("{season}", "2026")
    .replace("{id}", "pl")
    .replace("{lang}", encodeURIComponent(state.lang));
}

async function loadResource(key) {
  const endpoint = API_CONFIG.endpoints[key];

  // Aucun endpoint pour cette ressource (ou mode démo forcé) : mock local.
  if (API_CONFIG.useDemo || !endpoint) {
    // Petite latence simulée pour visualiser les états de chargement.
    await new Promise((resolve) => setTimeout(resolve, 120));
    return DEMO_DATA[key];
  }

  try {
    let payload;

    if (endpoint.includes("{comp}")) {
      // Plusieurs compétitions (classements) : un appel par code.
      payload = await Promise.all(
        API_CONFIG.standingsLeagues.map(async (code) => ({
          code,
          data: await apiGet(endpoint.replace("{comp}", encodeURIComponent(code))),
        })),
      );
    } else {
      payload = await apiGet(buildPath(key));
    }

    warned.delete(key);
    return adapters[key](payload);
  } catch (error) {
    if (!API_CONFIG.fallbackToDemo) throw error;
    if (!warned.has(key)) {
      warned.add(key);
      console.warn(
        `[${key}] API indisponible (${error.message}) — repli sur DEMO_DATA.`,
      );
    }
    return DEMO_DATA[key];
  }
}

/* --------------------------------------------------------------------------
   6. Rendu — actualités
   -------------------------------------------------------------------------- */

function tileMarkup(item, { hero = false } = {}) {
  const kicker = loc(item.kicker);
  const title = loc(item.title);
  const summary = loc(item.summary);
  const tag = loc(item.tag);
  const live = item.live === true;

  return `
    <article class="tile${hero ? " tile--hero" : ""}">
      <div class="tile__media tile__media--placeholder" data-label="${esc(tag)}" role="img"
           aria-label="${esc(tag)}"></div>
      <div class="tile__body">
        <span class="tile__kicker${live ? " tile__kicker--live" : ""}">${esc(kicker)}</span>
        <h3 class="tile__headline">${esc(title)}</h3>
        ${summary ? `<p class="tile__summary">${esc(summary)}</p>` : ""}
        <span class="tile__meta">${esc(fmtRelative(item.publishedAt))}</span>
      </div>
      <a class="tile__link" href="#" aria-label="${esc(title)}"></a>
    </article>`;
}

function renderNews() {
  const items = state.data.news ?? [];
  const grid = $("#news-grid");
  const latest = $("#latest-grid");
  if (!grid || !latest) return;

  if (!items.length) {
    grid.innerHTML = "";
    latest.innerHTML = "";
    return;
  }

  const [hero, ...rest] = items;
  grid.innerHTML = tileMarkup(hero, { hero: true }) +
    rest.slice(0, 3).map((item) => tileMarkup(item)).join("");
  latest.innerHTML = rest.slice(3, 6)
    .map((item) => tileMarkup(item))
    .join("");
}

/* --------------------------------------------------------------------------
   7. Rendu — scores & matchs
   -------------------------------------------------------------------------- */

function statusMarkup(match) {
  const liveBadge = (text) => `<span class="badge-live">${esc(text)}</span>`;
  switch (match.status) {
    case "live":
      return liveBadge(
        match.minute != null ? `${t("status.live")} ${match.minute}'` : t("status.live"),
      );
    case "ht":
      return liveBadge(t("status.ht"));
    case "ft":
      return esc(t("status.ft"));
    case "postponed":
      return esc(t("status.postponed"));
    case "scheduled":
      return esc(t("status.scheduled"));
    default:
      // Statut non standard renvoyé par l'API : on l'affiche tel quel.
      return esc(match.statusLabel || t("status.scheduled"));
  }
}

function scoreMarkup(match) {
  if (!match.score) return "–";
  const isLive = match.status === "live" || match.status === "ht";
  const isFt = match.status === "ft";
  const value = `${match.score.home} - ${match.score.away}`;
  return `<span class="${isLive ? "is-live" : isFt ? "is-ft" : ""}">${esc(value)}</span>`;
}

function matchRowMarkup(match) {
  return `
    <div class="match-row">
      <div class="match-row__info">${esc(match.time || "–")}</div>
      <div class="match-row__badge" style="background:${esc(match.home.color)}">${esc(match.home.short)}</div>
      <div class="match-row__team match-row__team--home">${esc(match.home.name)}</div>
      <div class="match-row__score">${scoreMarkup(match)}</div>
      <div class="match-row__team match-row__team--away">${esc(match.away.name)}</div>
      <div class="match-row__badge" style="background:${esc(match.away.color)}">${esc(match.away.short)}</div>
      <div class="match-row__status">${statusMarkup(match)}</div>
    </div>`;
}

function renderFixtures() {
  const root = $("#fixtures");
  if (!root) return;

  const days = state.data.fixtures ?? [];
  if (!days.length) {
    root.innerHTML = `<p class="fixtures-card__state">${esc(t("fixtures.empty"))}</p>`;
    return;
  }

  root.innerHTML = days.map((day) => `
    <section class="fixtures-card__day">
      <h3 class="fixtures-card__day-title">${esc(day.label ?? fmtDay(day.date))}</h3>
      ${day.matches.map(matchRowMarkup).join("")}
    </section>`).join("");
}

function renderRibbon() {
  const list = $("#scores-ribbon-list");
  if (!list) return;

  const live = (state.data.fixtures ?? [])
    .flatMap((day) => day.matches)
    .filter((match) => (match.status === "live" || match.status === "ht") && match.score);

  list.innerHTML = live.map((match) => `
    <li class="score-pill">
      <span class="score-pill__team">${esc(match.home.short)}</span>
      <span class="score-pill__score">${esc(match.score.home)} - ${esc(match.score.away)}</span>
      <span class="score-pill__team">${esc(match.away.short)}</span>
      <span class="score-pill__status">${esc(
        match.minute != null ? `${match.minute}'` : t("status.live"),
      )}</span>
    </li>`).join("");
}

/* --------------------------------------------------------------------------
   8. Rendu — classements
   -------------------------------------------------------------------------- */

function thCell(key, extraClass = "") {
  return `<th scope="col" class="${extraClass}" title="${esc(t(`table.${key}.full`))}">
    <span aria-hidden="true">${esc(t(`table.${key}`))}</span>
    <span class="visually-hidden">${esc(t(`table.${key}.full`))}</span>
  </th>`;
}

function standingsMarkup(competition) {
  const head = `
      <div class="standings-card__head">
        <span class="standings-card__crest" aria-hidden="true"></span>
        <h3 class="standings-card__title">${esc(loc(competition.name))}</h3>
      </div>`;

  if (!competition.rows.length) {
    return `<section class="standings-card">${head}
      <p class="fixtures-card__state">${esc(t("standings.empty"))}</p>
    </section>`;
  }

  const rows = competition.rows.map((row) => {
    const gd = row.gd ?? ((row.gf ?? 0) - (row.ga ?? 0));
    return `
      <tr>
        <td class="cell-pos">${esc(row.pos)}</td>
        <td class="cell-team">
          <span class="cell-team__inner">
            <span class="team-dot" style="background:${esc(row.color)}" aria-hidden="true">${esc(row.short)}</span>
            <span class="cell-team__name">${esc(row.team)}</span>
          </span>
        </td>
        <td>${esc(row.played)}</td>
        <td>${esc(row.won)}</td>
        <td>${esc(row.drawn)}</td>
        <td>${esc(row.lost)}</td>
        <td class="cell-hide-sm">${gd > 0 ? "+" : ""}${esc(gd)}</td>
        <td class="cell-pts">${esc(row.pts)}</td>
      </tr>`;
  }).join("");

  return `
    <section class="standings-card">
      ${head}
      <table class="table">
        <caption class="visually-hidden">${esc(loc(competition.name))}</caption>
        <thead>
          <tr>
            ${thCell("pos", "cell-pos")}
            ${thCell("team", "cell-team-col")}
            ${thCell("pl")}
            ${thCell("w")}
            ${thCell("d")}
            ${thCell("l")}
            ${thCell("gd", "cell-hide-sm")}
            ${thCell("pts")}
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    </section>`;
}

function renderStandings() {
  const root = $("#standings-layout");
  if (!root) return;

  const competitions = state.data.standings ?? [];
  if (!competitions.length) {
    root.innerHTML = `<p class="fixtures-card__state">${esc(t("fixtures.empty"))}</p>`;
    return;
  }
  root.innerHTML = competitions.map(standingsMarkup).join("");
}

/* --------------------------------------------------------------------------
   9. Chargements & rafraîchissement
   -------------------------------------------------------------------------- */

const timers = {};

function showSkeletons() {
  const grid = $("#news-grid");
  if (grid && !grid.children.length) {
    grid.innerHTML =
      `<div class="skeleton skeleton--hero"></div>` +
      `<div class="skeleton"></div>`.repeat(4);
  }
}

async function refreshFixtures({ silent = false } = {}) {
  const root = $("#fixtures");
  if (!root) return;
  if (!silent && !state.loaded.fixtures) {
    root.innerHTML = `<p class="fixtures-card__state">${esc(t("fixtures.loading"))}</p>`;
  }
  try {
    state.data.fixtures = await loadResource("fixtures");
    state.loaded.fixtures = true;
    renderFixtures();
    renderRibbon();
  } catch (error) {
    if (!state.loaded.fixtures) {
      root.innerHTML = `
        <p class="fixtures-card__state fixtures-card__state--error">
          ${esc(t("fixtures.error"))}
          <button type="button" class="section__link" data-action="retry-fixtures"
                  style="background:none;border:0;cursor:pointer;margin-inline-start:8px">
            ${esc(t("fixtures.retry"))}
          </button>
        </p>`;
    }
    console.warn("[fixtures]", error);
  }
}

async function refreshNews({ silent = false } = {}) {
  if (!silent && !state.loaded.news) showSkeletons();
  try {
    state.data.news = await loadResource("news");
    state.loaded.news = true;
    renderNews();
  } catch (error) {
    console.warn("[news]", error);
  }
}

async function refreshStandings({ silent = false } = {}) {
  const root = $("#standings-layout");
  if (root && !state.loaded.standings) {
    root.innerHTML =
      `<div class="skeleton" style="min-height:420px"></div>`.repeat(2);
  }
  try {
    state.data.standings = await loadResource("standings");
    state.loaded.standings = true;
    renderStandings();
  } catch (error) {
    console.warn("[standings]", error);
  }
}

const REFRESHERS = {
  fixtures: refreshFixtures,
  standings: refreshStandings,
  news: refreshNews,
};

function schedulePolling() {
  if (API_CONFIG.useDemo) return;
  Object.entries(API_CONFIG.pollMs).forEach(([key, delay]) => {
    if (!delay || delay < 1000) return;
    clearInterval(timers[key]);
    timers[key] = setInterval(() => {
      if (document.hidden) return;
      REFRESHERS[key]?.({ silent: true });
    }, delay);
  });
}

/* --------------------------------------------------------------------------
   10. Internationalisation
   -------------------------------------------------------------------------- */

function applyStaticI18n() {
  document.querySelectorAll("[data-i18n]").forEach((node) => {
    const value = t(node.dataset.i18n);
    if (value) node.textContent = value;
  });

  document.querySelectorAll("[data-i18n-aria]").forEach((node) => {
    const value = t(node.dataset.i18nAria);
    if (value) node.setAttribute("aria-label", value);
  });

  const description = document.querySelector('meta[name="description"]');
  if (description) description.setAttribute("content", t("meta.description"));
  document.title = t("meta.title");
}

function renderAll() {
  renderNews();
  renderFixtures();
  renderRibbon();
  renderStandings();
}

function setLanguage(lang) {
  if (!I18N[lang]) return;

  state.lang = lang;
  document.documentElement.lang = lang;
  document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";

  const select = $("#lang-select");
  if (select) select.value = lang;

  try {
    localStorage.setItem(STORAGE_KEY, lang);
  } catch {
    /* stockage indisponible : on ignore */
  }

  applyStaticI18n();
  renderAll();

  // L'API reçoit la langue : on recharge les scores dans la nouvelle langue.
  if (!API_CONFIG.useDemo && API_CONFIG.endpoints.fixtures) {
    refreshFixtures({ silent: true });
  }
}

/* --------------------------------------------------------------------------
   11. Démarrage
   -------------------------------------------------------------------------- */

function bindEvents() {
  $("#lang-select")?.addEventListener("change", (event) => {
    setLanguage(event.target.value);
  });

  document.addEventListener("click", (event) => {
    if (event.target.closest('[data-action="retry-fixtures"]')) {
      state.loaded.fixtures = false;
      refreshFixtures();
    }
  });
}

async function init() {
  let saved = null;
  try {
    saved = localStorage.getItem(STORAGE_KEY);
  } catch {
    saved = null;
  }

  state.lang = I18N[saved] ? saved : "fr";

  const requested = new URLSearchParams(location.search).get("lang");
  if (I18N[requested]) state.lang = requested;

  const wordmark = $(".brand__wordmark");
  if (wordmark) wordmark.textContent = BRAND;

  document.documentElement.lang = state.lang;
  document.documentElement.dir = state.lang === "ar" ? "rtl" : "ltr";
  const select = $("#lang-select");
  if (select) select.value = state.lang;
  applyStaticI18n();

  bindEvents();
  showSkeletons();

  await Promise.all([
    refreshNews(),
    refreshFixtures(),
    refreshStandings(),
  ]);

  schedulePolling();
}

init();
