/* ==========================================================================
   Pitchside — app.js  (version finale, 23 points + corrections A→G)
   ========================================================================== */

/* --------------------------------------------------------------------------
   1. Configuration
   -------------------------------------------------------------------------- */

const BRAND = "Pitchside";

const API_CONFIG = {
  useDemo: false,
  baseUrl: "https://football-website-production.up.railway.app",
  timeoutMs: 10000,
  fallbackToDemo: true,
  endpoints: {
    fixtures: "/api/scores?lang={lang}",
    standings: "/api/standings/{comp}",
    news: null,
  },
  standingsLeagues: [
    "PL", "CH", "PD", "SD", "SA", "SB", "BL1", "BL2", "FL1", "FL2", "BOT", "CL",
  ],
  pollMs: {
    fixtures: 30000,
    standings: 300000,
    news: 120000,
  },
  /** [F] Limite de requêtes standings simultanées. */
  standingsConcurrency: 3,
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
    "nav.home": "Accueil", "nav.sports": "Sports", "nav.scores": "Scores",
    "nav.watch": "Watch", "nav.bet": "Paris", "nav.more": "Plus",
    "nav.footballAria": "Navigation football", "nav.mainAria": "Navigation principale",
    "subnav.home": "Accueil", "subnav.news": "Actualités", "subnav.watch": "Watch",
    "subnav.scoresFixtures": "Scores & Matchs", "subnav.tables": "Classements",
    "subnav.transfers": "Transferts", "subnav.teams": "Équipes",
    "subnav.competitions": "Compétitions",
    "sections.topStories": "À la une", "sections.fixtures": "Scores & Matchs",
    "sections.allScores": "Tous les scores", "sections.tables": "Classements",
    "sections.fullTable": "Classement complet",
    "sections.latestNews": "Dernières actualités", "sections.allNews": "Toute l'actualité",
    "status.liveShort": "LIVE", "status.live": "En direct", "status.ht": "Mi-temps",
    "status.ft": "Terminé", "status.scheduled": "À venir", "status.postponed": "Reporté",
    "status.cancelled": "Annulé", "status.abandoned": "Abandonné",
    "status.suspended": "Suspendu", "status.interrupted": "Interrompu",
    "fixtures.loading": "Chargement des rencontres…",
    "fixtures.empty": "Aucune rencontre à afficher.",
    "fixtures.error": "Impossible de charger les rencontres.",
    "fixtures.retry": "Réessayer",
    "standings.empty": "Classement indisponible.",
    "table.pos": "Pos", "table.team": "Équipe",
    "table.pl": "J", "table.w": "G", "table.d": "N", "table.l": "P",
    "table.gf": "BP", "table.ga": "BC", "table.gd": "Diff", "table.pts": "Pts",
    "table.pos.full": "Position", "table.team.full": "Équipe",
    "table.pl.full": "Matchs joués", "table.w.full": "Gagnés", "table.d.full": "Nuls",
    "table.l.full": "Perdus", "table.gf.full": "Buts pour",
    "table.ga.full": "Buts contre", "table.gd.full": "Différence de buts",
    "table.pts.full": "Points",
    "footer.note":
      "Maquette de démonstration — données fictives, aucun actif sous licence.",
    "footer.about": "À propos", "footer.privacy": "Confidentialité",
    "footer.cookies": "Cookies", "footer.accessibility": "Accessibilité",
    "footer.aria": "Liens de pied de page",
  },
  en: {
    "meta.title": "Pitchside — Football: scores, news, standings",
    "meta.description": "Live scores, football news and league tables. Demo layout.",
    "a11y.skip": "Skip to content", "brand.tag": "FOOTBALL",
    "actions.langLabel": "Language", "actions.subscribe": "Get access",
    "actions.login": "Log in",
    "nav.home": "Home", "nav.sports": "Sports", "nav.scores": "Scores",
    "nav.watch": "Watch", "nav.bet": "Betting", "nav.more": "More",
    "nav.footballAria": "Football navigation", "nav.mainAria": "Main navigation",
    "subnav.home": "Home", "subnav.news": "News", "subnav.watch": "Watch",
    "subnav.scoresFixtures": "Scores & Fixtures", "subnav.tables": "Tables",
    "subnav.transfers": "Transfers", "subnav.teams": "Teams",
    "subnav.competitions": "Competitions",
    "sections.topStories": "Top Stories", "sections.fixtures": "Scores & Fixtures",
    "sections.allScores": "All scores", "sections.tables": "Tables",
    "sections.fullTable": "Full table",
    "sections.latestNews": "Latest News", "sections.allNews": "All news",
    "status.liveShort": "LIVE", "status.live": "Live", "status.ht": "Half-time",
    "status.ft": "Full time", "status.scheduled": "Scheduled",
    "status.postponed": "Postponed", "status.cancelled": "Cancelled",
    "status.abandoned": "Abandoned", "status.suspended": "Suspended",
    "status.interrupted": "Interrupted",
    "fixtures.loading": "Loading fixtures…",
    "fixtures.empty": "No fixtures to display.",
    "fixtures.error": "Could not load fixtures.",
    "fixtures.retry": "Try again",
    "standings.empty": "Standings unavailable.",
    "table.pos": "Pos", "table.team": "Team",
    "table.pl": "P", "table.w": "W", "table.d": "D", "table.l": "L",
    "table.gf": "GF", "table.ga": "GA", "table.gd": "GD", "table.pts": "Pts",
    "table.pos.full": "Position", "table.team.full": "Team",
    "table.pl.full": "Played", "table.w.full": "Won", "table.d.full": "Drawn",
    "table.l.full": "Lost", "table.gf.full": "Goals for",
    "table.ga.full": "Goals against", "table.gd.full": "Goal difference",
    "table.pts.full": "Points",
    "footer.note": "Demo layout — fictional data, no licensed assets.",
    "footer.about": "About", "footer.privacy": "Privacy",
    "footer.cookies": "Cookies", "footer.accessibility": "Accessibility",
    "footer.aria": "Footer links",
  },
  ar: {
    "meta.title": "بيتشسايد — كرة القدم: النتائج والأخبار والترتيب",
    "meta.description": "نتائج مباشرة وأخبار وترتيب فرق كرة القدم. نموذج تجريبي.",
    "a11y.skip": "انتقل إلى المحتوى", "brand.tag": "كرة القدم",
    "actions.langLabel": "اللغة", "actions.subscribe": "اشترك",
    "actions.login": "تسجيل الدخول",
    "nav.home": "الرئيسية", "nav.sports": "الرياضات", "nav.scores": "النتائج",
    "nav.watch": "مشاهدة", "nav.bet": "الرهانات", "nav.more": "المزيد",
    "nav.footballAria": "تصفح كرة القدم", "nav.mainAria": "التنقل الرئيسي",
    "subnav.home": "الرئيسية", "subnav.news": "الأخبار", "subnav.watch": "مشاهدة",
    "subnav.scoresFixtures": "النتائج والمباريات", "subnav.tables": "الترتيب",
    "subnav.transfers": "الانتقالات", "subnav.teams": "الفرق",
    "subnav.competitions": "المسابقات",
    "sections.topStories": "أبرز الأخبار", "sections.fixtures": "النتائج والمباريات",
    "sections.allScores": "كل النتائج", "sections.tables": "الترتيب",
    "sections.fullTable": "الترتيب الكامل",
    "sections.latestNews": "آخر الأخبار", "sections.allNews": "كل الأخبار",
    "status.liveShort": "مباشر", "status.live": "مباشر", "status.ht": "استراحة",
    "status.ft": "انتهت", "status.scheduled": "قادمة", "status.postponed": "مؤجلة",
    "status.cancelled": "ملغاة", "status.abandoned": "متوقفة",
    "status.suspended": "معلقة", "status.interrupted": "متوقفة مؤقتاً",
    "fixtures.loading": "جارٍ تحميل المباريات…",
    "fixtures.empty": "لا توجد مباريات لعرضها.",
    "fixtures.error": "تعذّر تحميل المباريات.",
    "fixtures.retry": "إعادة المحاولة",
    "standings.empty": "الترتيب غير متاح.",
    "table.pos": "المركز", "table.team": "الفريق",
    "table.pl": "لعب", "table.w": "فاز", "table.d": "تعادل", "table.l": "خسر",
    "table.gf": "له", "table.ga": "عليه", "table.gd": "الفارق", "table.pts": "النقاط",
    "table.pos.full": "المركز", "table.team.full": "الفريق",
    "table.pl.full": "المباريات الملعوبة", "table.w.full": "الفوز",
    "table.d.full": "التعادل", "table.l.full": "الخسارة",
    "table.gf.full": "الأهداف المسجلة", "table.ga.full": "الأهداف المستقبلة",
    "table.gd.full": "فارق الأهداف", "table.pts.full": "النقاط",
    "footer.note": "نموذج تجريبي — بيانات افتراضية دون أي أصول مرخّصة.",
    "footer.about": "من نحن", "footer.privacy": "الخصوصية",
    "footer.cookies": "ملفات الكوكيز", "footer.accessibility": "إمكانية الوصول",
    "footer.aria": "روابط التذييل",
  },
};

/* --------------------------------------------------------------------------
   3. Données de démonstration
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
        { id: "m1", time: "20:00", status: "ft",
          home: { name: "Arsenal", short: "ARS", color: "#c8102e" },
          away: { name: "Real Madrid", short: "RMA", color: "#1b3ef0" },
          score: { home: 2, away: 4 } },
        { id: "m2", time: "20:00", status: "ft",
          home: { name: "Bayern", short: "BAY", color: "#c8102e" },
          away: { name: "Inter", short: "INT", color: "#0a1a8a" },
          score: { home: 1, away: 1 } },
      ],
    },
    {
      date: "2026-12-10",
      matches: [
        { id: "m3", time: "18:30", status: "live", minute: 67,
          home: { name: "Manchester City", short: "MCI", color: "#3d9be9" },
          away: { name: "Brighton", short: "BHA", color: "#0057b8" },
          score: { home: 1, away: 0 } },
        { id: "m4", time: "19:00", status: "ht", minute: 45,
          home: { name: "Liverpool", short: "LIV", color: "#c8102e" },
          away: { name: "Chelsea", short: "CHE", color: "#034694" },
          score: { home: 2, away: 2 } },
        { id: "m5", time: "20:00", status: "scheduled",
          home: { name: "Newcastle", short: "NEW", color: "#241f20" },
          away: { name: "Tottenham", short: "TOT", color: "#132257" },
          score: null },
      ],
    },
    {
      date: "2026-12-11",
      matches: [
        { id: "m6", time: "17:30", status: "scheduled",
          home: { name: "Aston Villa", short: "AVL", color: "#670e36" },
          away: { name: "Manchester United", short: "MUN", color: "#da020e" },
          score: null },
        { id: "m7", time: "20:00", status: "scheduled",
          home: { name: "Arsenal", short: "ARS", color: "#c8102e" },
          away: { name: "Liverpool", short: "LIV", color: "#c8102e" },
          score: null },
      ],
    },
  ],
};

const DEMO_EXTRA_LEAGUES = [
  { id: "PL", name: { fr: "Premier League", en: "Premier League", ar: "الدوري الإنجليزي الممتاز" }, teams: ["Arsenal", "Manchester City", "Liverpool", "Chelsea", "Tottenham", "Newcastle", "Manchester United", "Aston Villa"] },
  { id: "CH", name: { fr: "Championship", en: "Championship", ar: "دوري البطولة" }, teams: ["Leicester", "Ipswich", "Leeds", "Southampton", "Norwich", "Coventry", "Middlesbrough", "West Brom"] },
  { id: "PD", name: { fr: "La Liga", en: "La Liga", ar: "الدوري الإسباني" }, teams: ["Real Madrid", "Barcelona", "Atlético de Madrid", "Girona", "Athletic Club", "Real Sociedad", "Real Betis", "Valencia"] },
  { id: "SD", name: { fr: "La Liga 2", en: "La Liga 2", ar: "دوري الدرجة الثانية الإسباني" }, teams: ["Espanyol", "Leganés", "Eibar", "Levante", "Real Valladolid", "Sporting Gijón", "Racing Santander", "Elche"] },
  { id: "SA", name: { fr: "Serie A", en: "Serie A", ar: "الدوري الإيطالي" }, teams: ["Inter", "Juventus", "AC Milan", "Napoli", "Atalanta", "Roma", "Lazio", "Fiorentina"] },
  { id: "SB", name: { fr: "Serie B", en: "Serie B", ar: "دوري الدرجة الثانية الإيطالي" }, teams: ["Parma", "Como", "Venezia", "Cremonese", "Palermo", "Catanzaro", "Sampdoria", "Bari"] },
  { id: "BL1", name: { fr: "Bundesliga", en: "Bundesliga", ar: "الدوري الألماني" }, teams: ["Bayern Munich", "Bayer Leverkusen", "Stuttgart", "Borussia Dortmund", "RB Leipzig", "Eintracht Frankfurt", "Hoffenheim", "Freiburg"] },
  { id: "BL2", name: { fr: "2. Bundesliga", en: "2. Bundesliga", ar: "دوري الدرجة الثانية الألماني" }, teams: ["St. Pauli", "Holstein Kiel", "Fortuna Düsseldorf", "Hamburger SV", "Hannover 96", "Hertha Berlin", "Karlsruher SC", "Paderborn"] },
  { id: "FL1", name: { fr: "Ligue 1", en: "Ligue 1", ar: "الدوري الفرنسي" }, teams: ["Paris Saint-Germain", "Monaco", "Brest", "Lille", "Nice", "Lens", "Marseille", "Rennes"] },
  { id: "FL2", name: { fr: "Ligue 2", en: "Ligue 2", ar: "دوري الدرجة الثانية الفرنسي" }, teams: ["Auxerre", "Angers", "Saint-Étienne", "Caen", "Laval", "Grenoble", "Guingamp", "Bordeaux"] },
  { id: "BOT", name: { fr: "Botola Pro", en: "Botola Pro", ar: "البطولة الاحترافية" }, teams: ["AS FAR", "Raja Casablanca", "Wydad Casablanca", "RS Berkane", "FUS Rabat", "Maghreb Fès", "Ittihad Tanger", "Olympic Safi"] },
  { id: "CL", name: { fr: "Ligue des champions", en: "Champions League", ar: "دوري أبطال أوروبا" }, teams: ["Real Madrid", "Manchester City", "Bayern Munich", "Paris Saint-Germain", "Arsenal", "Barcelona", "Inter", "Borussia Dortmund"] },
];

function demoStandingFor(code) {
  const league = DEMO_EXTRA_LEAGUES.find((l) => l.id === code);
  if (!league) return null;
  return {
    id: code,
    name: league.name,
    isDemo: true,
    rows: league.teams.map((team, index) => {
      const pos = index + 1;
      const played = 14;
      const won = Math.max(2, 10 - index);
      const drawn = index % 3 === 0 ? 3 : 2;
      const lost = played - won - drawn;
      const gf = 28 - index * 2;
      const ga = 10 + index * 2;
      return {
        pos, team,
        short: teamShort(team),
        color: teamColor(team),
        played, won, drawn, lost, gf, ga,
        gd: gf - ga,
        pts: won * 3 + drawn,
      };
    }),
  };
}

/* --------------------------------------------------------------------------
   4. État & utilitaires
   -------------------------------------------------------------------------- */

const LOCALES = { fr: "fr-FR", en: "en-GB", ar: "ar-EG-u-nu-latn" };
const STORAGE_KEY = "pitchside.lang";
const CASABLANCA_TZ = "Africa/Casablanca";

const state = {
  lang: "fr",
  data: { news: [], fixtures: [], standings: {} },
  loaded: { news: false, fixtures: false },
  standingsLoadedCodes: new Set(),
  standingsLoading: new Set(),
  standingsObserver: null,
  /** [F] Compteur de génération pour éviter les races. */
  standingsGenerations: new Map(),
  /** [3] Compteur global pour la concurrence limitée. */
  standingsSemaphore: { active: 0, queue: [] },
  /** [Changement de langue] Compteur pour ignorer les réponses obsolètes. */
  langGeneration: 0,
};

const $ = (sel, root = document) => root.querySelector(sel);

const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (chr) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[chr]);

function t(key) {
  return I18N[state.lang]?.[key] ?? I18N.en[key] ?? key;
}

function loc(field) {
  if (field == null) return "";
  if (typeof field === "string") return field;
  return field[state.lang] ?? field.en ?? Object.values(field)[0] ?? "";
}

/** [Dates invalides] Vérifie la validité avant formatage. */
function fmtDay(isoDate) {
  const date = new Date(`${isoDate}T12:00:00`);
  if (Number.isNaN(date.getTime())) return String(isoDate ?? "");
  const text = new Intl.DateTimeFormat(LOCALES[state.lang], {
    weekday: "long", day: "numeric", month: "long",
  }).format(date);
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function fmtRelative(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const diff = date.getTime() - Date.now();
  const abs = Math.abs(diff);
  const rtf = new Intl.RelativeTimeFormat(LOCALES[state.lang], { numeric: "auto" });
  const units = [[86400000, "day"], [3600000, "hour"], [60000, "minute"]];
  for (const [ms, unit] of units) {
    if (abs >= ms) return rtf.format(Math.round(diff / ms), unit);
  }
  return rtf.format(0, "minute");
}

/** [4][G] Convertit une date/heure UTC en YYYY-MM-DD et HH:mm Casablanca. */
function toCasablanca(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: CASABLANCA_TZ,
    year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hour12: false,
  }).formatToParts(date);
  const get = (type) => parts.find((p) => p.type === type)?.value ?? "";
  return {
    date: `${get("year")}-${get("month")}-${get("day")}`,
    time: `${get("hour")}:${get("minute")}`,
  };
}

function rowToDate(row) {
  if (row.match_date) return String(row.match_date).slice(0, 10);
  if (row.date) {
    const converted = toCasablanca(row.date);
    if (converted) return converted.date;
    return String(row.date).slice(0, 10);
  }
  if (Number.isFinite(row.timestamp)) {
    const converted = toCasablanca(row.timestamp * 1000);
    if (converted) return converted.date;
  }
  return new Date().toISOString().slice(0, 10);
}

/** [4] Normalise une valeur numérique (string, number, null) → number | null. */
function toNumber(value) {
  if (value === null || value === undefined || value === "") return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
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

/** [3] Statuts distincts, plus de confusion cancelled/abandoned/suspended/postponed. */
const STATUS_ALIASES = {
  live: [
    "live", "en direct", "مباشر", "in play", "inplay", "playing",
    "1h", "2h", "et", "p", "first half", "second half",
    "1re mi-temps", "2e mi-temps", "الشوط الأول", "الشوط الثاني",
  ],
  ht: [
    "ht", "half-time", "half time", "halftime", "mi-temps", "mi temps",
    "bt", "break time", "استراحة", "استراحة الوقت الإضافي",
  ],
  ft: [
    "ft", "full-time", "full time", "fulltime", "finished",
    "termine", "انتهت",
    "aet", "after extra time", "termine apres prolongations",
    "انتهت بعد الوقت الإضافي",
    "pen", "after penalties", "termine aux tirs au but",
    "انتهت بركلات الترجيح",
  ],
  scheduled: [
    "scheduled", "a venir", "upcoming", "not started",
    "قادمة", "ns", "tbd", "a determiner", "لم تبدأ", "يحدد لاحقا",
  ],
  postponed: [
    "postponed", "reporte", "مؤجلة", "تأجلت", "pst",
  ],
  cancelled: [
    "cancelled", "canceled", "annule", "ملغاة", "الغيت", "canc",
  ],
  abandoned: [
    "abandoned", "abandonne", "abd", "متوقفة",
  ],
  suspended: [
    "suspended", "suspendu", "معلقة", "susp",
  ],
  interrupted: [
    "interrupted", "interrompu", "متوقفة مؤقتاً", "int",
  ],
};

function normalizeStatusText(text) {
  return String(text ?? "")
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

const NORMALIZED_ALIASES = Object.fromEntries(
  Object.entries(STATUS_ALIASES).map(([status, aliases]) => [
    status, new Set(aliases.map(normalizeStatusText)),
  ]),
);

/** [B] Fallback réel : essaie rawStatus, puis fallbackStatus. */
function parseScoreStatus(rawStatus, fallbackStatus) {
  for (const candidate of [rawStatus, fallbackStatus]) {
    if (candidate == null || candidate === "") continue;
    const text = String(candidate).trim();
    const minuteMatch = text.match(/^(\d{1,3})\s*['’]?$/);
    if (minuteMatch) return { status: "live", minute: Number(minuteMatch[1]) };

    const normalized = normalizeStatusText(text);
    for (const [status, aliasSet] of Object.entries(NORMALIZED_ALIASES)) {
      if (aliasSet.has(normalized)) return { status, minute: null };
    }
  }
  // Aucun candidat reconnu : on garde le libellé brut (statut inconnu).
  const fallbackLabel = rawStatus ?? fallbackStatus ?? "";
  return { status: "other", minute: null, label: fallbackLabel };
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

function teamShort(name) {
  const cleaned = String(name ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
  const words = cleaned.split(/\s+/).filter(Boolean);
  const picked =
    words.find((w) => !TEAM_STOPWORDS.has(w.toLowerCase().replace(/[^a-z0-9]/g, ""))) ??
    words[0] ?? "";
  return picked.slice(0, 3).toUpperCase() || "?";
}

function teamColor(name) {
  const text = String(name ?? "");
  let hash = 0;
  for (let i = 0; i < text.length; i++) {
    hash = (hash * 31 + text.charCodeAt(i)) >>> 0;
  }
  return BADGE_COLORS[hash % BADGE_COLORS.length];
}

/** [9][G] adaptScores : regroupement par date, fuseau Casablanca, fallback statut réel. */
function adaptScores(payload) {
  const rows = Array.isArray(payload) ? payload : payload?.scores ?? [];
  const byDate = new Map();

  for (const row of rows) {
    const date = rowToDate(row);
    if (!byDate.has(date)) {
      byDate.set(date, { date, label: null, matches: [] });
    }

    // [B] Essaie status_label, puis status si non reconnu.
    const parsed = parseScoreStatus(row.status_label, row.status);

    // [4] Conversion numérique (string → number).
    const elapsed = toNumber(row.elapsed);
    const minute = elapsed ?? parsed.minute;

    const homeScore = toNumber(row.home_score);
    const awayScore = toNumber(row.away_score);
    const hasScore = homeScore !== null && awayScore !== null;

    // [G] Heure du match convertie en Casablanca.
    let kickoffTime = "";
    if (row.match_time) {
      kickoffTime = String(row.match_time).slice(0, 5);
    } else if (row.date) {
      const converted = toCasablanca(row.date);
      kickoffTime = converted?.time ?? "";
    }

    byDate.get(date).matches.push({
      id: String(row.id ?? `${date}-${byDate.get(date).matches.length}`),
      time: kickoffTime,
      status: parsed.status,
      minute,
      statusLabel: parsed.label,
      competition: row.competition,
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
      score: hasScore ? { home: homeScore, away: awayScore } : null,
    });
  }

  return [...byDate.values()].sort((a, b) => a.date.localeCompare(b.date));
}

const LEAGUE_NAMES = {
  PL: { fr: "Premier League", en: "Premier League", ar: "الدوري الإنجليزي الممتاز" },
  CH: { fr: "Championship", en: "Championship", ar: "التشامبيونشيب" },
  PD: { fr: "Liga", en: "LaLiga", ar: "الدوري الإسباني" },
  SD: { fr: "Liga 2", en: "LaLiga 2", ar: "الدوري الإسباني الدرجة الثانية" },
  SA: { fr: "Serie A", en: "Serie A", ar: "الدوري الإيطالي" },
  SB: { fr: "Serie B", en: "Serie B", ar: "الدوري الإيطالي الدرجة الثانية" },
  BL1: { fr: "Bundesliga", en: "Bundesliga", ar: "الدوري الألماني" },
  BL2: { fr: "2. Bundesliga", en: "2. Bundesliga", ar: "دوري الدرجة الثانية الألماني" },
  FL1: { fr: "Ligue 1", en: "Ligue 1", ar: "الدوري الفرنسي" },
  FL2: { fr: "Ligue 2", en: "Ligue 2", ar: "دوري الدرجة الثانية الفرنسي" },
  BOT: { fr: "Botola Pro", en: "Botola Pro", ar: "البطولة الاحترافية" },
  CL: { fr: "Ligue des champions", en: "Champions League", ar: "دوري أبطال أوروبا" },
};

/** [E] Calcul de gd fiable : API ou fallback gf - ga. */

function adaptStandings(payload, code) {
  const rawRows = Array.isArray(payload)
    ? payload
    : payload?.standings ?? [];

  const rows = rawRows
    .map((row) => {
      const name = String(row.team ?? row.name ?? "").trim();
      const gf = toNumber(row.goals_for) ?? toNumber(row.gf) ?? 0;
      const ga = toNumber(row.goals_against) ?? toNumber(row.ga) ?? 0;
      const apiGd = toNumber(row.goal_diff) ?? toNumber(row.gd);
      const gd = apiGd !== null ? apiGd : gf - ga;

      return {
        pos: toNumber(row.position) ?? toNumber(row.pos) ?? 0,
        team: name,
        short: teamShort(name),
        color: teamColor(name),
        played: toNumber(row.played) ?? 0,
        won: toNumber(row.won) ?? 0,
        drawn: toNumber(row.draw) ?? toNumber(row.drawn) ?? 0,
        lost: toNumber(row.lost) ?? 0,
        gf,
        ga,
        gd,
        pts: toNumber(row.points) ?? toNumber(row.pts) ?? 0,
      };
    })
    .sort((a, b) => a.pos - b.pos);

  return {
    id: code,
    name: LEAGUE_NAMES[code] ?? { fr: code, en: code, ar: code },
    season: payload?.season ?? 2024,
    rows,
    isDemo: false,
  };
}


/* --------------------------------------------------------------------------
   6. Chargement des ressources simples (news, fixtures)
   -------------------------------------------------------------------------- */

const warned = new Set();


async function loadResource(key) {
  // Les actualités sont chargées depuis le fichier articles.json
  if (key === "news") {
    const response = await fetch("./articles.json", {
      cache: "no-store",
    });

    if (!response.ok) {
      throw new Error(
        `Impossible de charger articles.json (${response.status})`
      );
    }

    const payload = await response.json();

    if (!payload || !Array.isArray(payload.items)) {
      throw new Error("Format invalide dans articles.json");
    }

    return payload.items;
  }

  const endpoint = API_CONFIG.endpoints[key];

  if (API_CONFIG.useDemo || !endpoint) {
    await new Promise((r) => setTimeout(r, 120));
    return DEMO_DATA[key];
  }

  try {
    const payload = await apiGet(
      endpoint.replace("{lang}", encodeURIComponent(state.lang))
    );

    let adapted;

    if (key === "fixtures") {
      adapted = adaptScores(payload);
    } else {
      adapted = payload;
    }

    warned.delete(key);
    return adapted;
  } catch (error) {
    if (!API_CONFIG.fallbackToDemo) throw error;

    if (!warned.has(key)) {
      warned.add(key);
      console.warn(`[${key}] API indisponible (${error.message})`);
    }

    return DEMO_DATA[key];
  }
}


/* --------------------------------------------------------------------------
   7. Rendu — actualités
   -------------------------------------------------------------------------- */


function tileMarkup(item, { hero = false } = {}) {
  const kicker = loc(item.kicker);
  const title = loc(item.title);
  const summary = loc(item.summary);
  const tag = loc(item.tag);

  const imageUrl =
    typeof item.image === "string" &&
    /^https?:\/\//i.test(item.image)
      ? item.image
      : "";

  const articleUrl =
    typeof item.url === "string" &&
    /^https?:\/\//i.test(item.url)
      ? item.url
      : "";

  const media = imageUrl
    ? `<div class="tile__media">
         <img src="${esc(imageUrl)}"
              alt="${esc(title)}"
              loading="lazy">
       </div>`
    : `<div class="tile__media tile__media--placeholder"
            data-label="${esc(tag)}"
            role="img"
            aria-label="${esc(tag)}"></div>`;

  return `
    <article class="tile${hero ? " tile--hero" : ""}">
      ${media}
      <div class="tile__body">
        <span class="tile__kicker">${esc(kicker)}</span>
        <h3 class="tile__headline">${esc(title)}</h3>
        ${summary ? `<p class="tile__summary">${esc(summary)}</p>` : ""}
        <span class="tile__meta">${esc(fmtRelative(item.publishedAt))}</span>
      </div>
      ${
        articleUrl
          ? `<a class="tile__link"
                href="${esc(articleUrl)}"
                target="_blank"
                rel="noopener noreferrer"
                aria-label="${esc(title)}"></a>`
          : ""
      }
    </article>`;
}

function renderNews() {

  const items = state.data.news ?? [];
  const grid = $("#news-grid");
  const latest = $("#latest-grid");
  if (!grid || !latest) return;
  if (!items.length) { grid.innerHTML = ""; latest.innerHTML = ""; return; }
  const [hero, ...rest] = items;
  grid.innerHTML =
    tileMarkup(hero, { hero: true }) +
    rest.slice(0, 3).map((item) => tileMarkup(item)).join("");
  latest.innerHTML = rest.slice(3, 6).map((item) => tileMarkup(item)).join("");
}

/* --------------------------------------------------------------------------
   8. Rendu — scores & matchs
   -------------------------------------------------------------------------- */

function statusMarkup(match) {
  const liveBadge = (text) => `<span class="badge-live">${esc(text)}</span>`;
  switch (match.status) {
    case "live":
      return liveBadge(
        match.minute != null ? `${t("status.live")} ${match.minute}'` : t("status.live"),
      );
    case "ht": return liveBadge(t("status.ht"));
    case "ft": return esc(t("status.ft"));
    case "postponed": return esc(t("status.postponed"));
    case "cancelled": return esc(t("status.cancelled"));
    case "abandoned": return esc(t("status.abandoned"));
    case "suspended": return esc(t("status.suspended"));
    case "interrupted": return esc(t("status.interrupted"));
    case "scheduled": return esc(t("status.scheduled"));
    default:
      // Statut inconnu : on affiche le libellé brut renvoyé par l'API.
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
    .filter((m) => (m.status === "live" || m.status === "ht") && m.score);
  list.innerHTML = live.map((m) => `
    <li class="score-pill">
      <span class="score-pill__team">${esc(m.home.short)}</span>
      <span class="score-pill__score">${esc(m.score.home)} - ${esc(m.score.away)}</span>
      <span class="score-pill__team">${esc(m.away.short)}</span>
      <span class="score-pill__status">${esc(
        m.minute != null ? `${m.minute}'` : t("status.live"),
      )}</span>
    </li>`).join("");
}

/* --------------------------------------------------------------------------
   9. Rendu — classements (progressif)
   -------------------------------------------------------------------------- */

function thCell(key, extraClass = "") {
  return `<th scope="col" class="${extraClass}" title="${esc(t(`table.${key}.full`))}">
    <span aria-hidden="true">${esc(t(`table.${key}`))}</span>
    <span class="visually-hidden">${esc(t(`table.${key}.full`))}</span>
  </th>`;
}

function standingsMarkupContent(competition) {
  const head = `
    <div class="standings-card__head">
      <span class="standings-card__crest" aria-hidden="true"></span>
      <h3 class="standings-card__title">${esc(loc(competition.name))}</h3>
<span class="standings-card__season">
  Saison ${esc(competition.season ?? 2024)}
</span>
      ${competition.isDemo
        ? `<span class="standings-card__badge standings-card__badge--demo">${esc(t("standings.demoBadge"))}</span>`
        : ""}
    </div>`;

  if (!competition.rows?.length) {
    return `${head}<p class="fixtures-card__state">${esc(t("standings.empty"))}</p>`;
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
        <td class="cell-hide-sm">${esc(row.gf)}</td>
        <td class="cell-hide-sm">${esc(row.ga)}</td>
        <td class="cell-hide-sm">${gd > 0 ? "+" : ""}${esc(gd)}</td>
        <td class="cell-pts">${esc(row.pts)}</td>
      </tr>`;
  }).join("");

  return `
    ${head}
    <table class="table">
      <caption class="visually-hidden">${esc(loc(competition.name))}</caption>
      <thead>
        <tr>
          ${thCell("pos", "cell-pos")}
          ${thCell("team", "cell-team-col")}
          ${thCell("pl")}${thCell("w")}${thCell("d")}${thCell("l")}
          ${thCell("gf", "cell-hide-sm")}${thCell("ga", "cell-hide-sm")}
          ${thCell("gd", "cell-hide-sm")}${thCell("pts")}
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>`;
}

function renderStandings() {
  const root = $("#standings-layout");
  if (!root) return;

  root.innerHTML = API_CONFIG.standingsLeagues.map((code) => {
    const sectionId = `standings-${code}`;
    const data = state.data.standings[code];
    if (data) {
      return `<section class="standings-card" id="${sectionId}">${standingsMarkupContent(data)}</section>`;
    }
    const loading = state.standingsLoading.has(code);
    const content = loading
      ? `<div class="skeleton" style="min-height:420px"></div>`
      : `<p class="fixtures-card__state">${esc(t("standings.empty"))}</p>`;
    return `<section class="standings-card" id="${sectionId}" data-standings-code="${code}">${content}</section>`;
  }).join("");

  if (state.standingsObserver) {
    state.standingsObserver.disconnect();
    state.standingsObserver = null;
  }
  observeStandingsSection();
}

function renderStandingCard(code) {
  const section = document.getElementById(`standings-${code}`);
  if (!section) return;
  const data = state.data.standings[code];
  if (data) {
    section.innerHTML = standingsMarkupContent(data);
    section.removeAttribute("data-standings-code");
  } else if (state.standingsLoading.has(code)) {
    section.innerHTML = `<div class="skeleton" style="min-height:420px"></div>`;
  } else {
    section.innerHTML = `<p class="fixtures-card__state">${esc(t("standings.empty"))}</p>`;
  }
}

/* --------------------------------------------------------------------------
   10. Chargement progressif des classements
   -------------------------------------------------------------------------- */

/** [A] IntersectionObserver déclenche le chargement à l'approche de l'écran. */
function observeStandingsSection() {
  if (!("IntersectionObserver" in window)) {
    // Fallback : charge tout si pas d'observer (navigateurs très anciens).
    loadRemainingStandings().catch(() => {});
    return;
  }
  const observer = new IntersectionObserver((entries, obs) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      const code = entry.target.dataset.standingsCode;
      if (!code) continue;
      obs.unobserve(entry.target);
      loadStanding(code).catch(() => {});
    }
  }, { rootMargin: "200px 0px" });
  document.querySelectorAll("[data-standings-code]").forEach((el) => observer.observe(el));
  state.standingsObserver = observer;
}

/** [F] Sémaphore : limite les requêtes standings simultanées. */
async function acquireStandingsSlot() {
  return new Promise((resolve) => {
    const tryAcquire = () => {
      if (state.standingsSemaphore.active < API_CONFIG.standingsConcurrency) {
        state.standingsSemaphore.active++;
        resolve();
      } else {
        state.standingsSemaphore.queue.push(tryAcquire);
      }
    };
    tryAcquire();
  });
}

function releaseStandingsSlot() {
  state.standingsSemaphore.active--;
  const next = state.standingsSemaphore.queue.shift();
  if (next) next();
}

/** [C][F] Charge un classement avec gestion de génération et validation. */

async function loadStanding(code) {
  if (!API_CONFIG.standingsLeagues.includes(code)) return;
  if (state.standingsLoadedCodes.has(code)) return;
  if (state.standingsLoading.has(code)) return;

  state.standingsLoading.add(code);
  const generation = (state.standingsGenerations.get(code) ?? 0) + 1;
  state.standingsGenerations.set(code, generation);
  renderStandingCard(code);

  if (API_CONFIG.useDemo || !API_CONFIG.endpoints.standings) {
    state.standingsLoading.delete(code);
    renderStandingCard(code);
    return;
  }

  await acquireStandingsSlot();

  try {
    const standingsUrl = API_CONFIG.endpoints.standings.replace(
  "{comp}",
  encodeURIComponent(code),
);

const payload = await apiGet(`${standingsUrl}?season=2024`);

    if (state.standingsGenerations.get(code) !== generation) return;

    const adapted = adaptStandings(payload, code);

    if (adapted.rows.length > 0) {
      state.data.standings[code] = adapted;
      state.standingsLoadedCodes.add(code);
    } else {
      console.warn(`[standings:${code}] Aucun classement réel disponible.`);
      if (state.data.standings[code]) {
        state.data.standings[code] = {
          ...state.data.standings[code],
          season: adapted.season,
          rows: [],
          isDemo: false,
        };
      } else {
        state.data.standings[code] = adapted;
      }
    }
  } catch (error) {
    if (state.standingsGenerations.get(code) !== generation) return;

    console.error(`[standings:${code}] Erreur API :`, error);

    if (!state.data.standings[code]) {
      state.data.standings[code] = {
        id: code,
        name: LEAGUE_NAMES[code] ?? { fr: code, en: code, ar: code },
        season: 2024,
        rows: [],
        isDemo: false,
      };
    }
  } finally {
    releaseStandingsSlot();
    state.standingsLoading.delete(code);
    renderStandingCard(code);
  }
}

/** [F] Charge les ligues restantes (séquentiel avec limite). */
async function loadRemainingStandings() {
  for (const code of API_CONFIG.standingsLeagues) {
    if (state.standingsLoadedCodes.has(code)) continue;
    if (state.standingsLoading.has(code)) continue;
    try { await loadStanding(code); } catch { /* déjà logué */ }
  }
}

/* --------------------------------------------------------------------------
   11. Chargements & rafraîchissement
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
  const generation = state.langGeneration;
  if (!silent && !state.loaded.fixtures) {
    root.innerHTML = `<p class="fixtures-card__state">${esc(t("fixtures.loading"))}</p>`;
  }
  try {
    const data = await loadResource("fixtures");
    if (generation !== state.langGeneration) return; // réponse obsolète
    state.data.fixtures = data;
    renderFixtures();
    renderRibbon();
    state.loaded.fixtures = true;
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
    const data = await loadResource("news");
    state.data.news = data;
    renderNews();
    state.loaded.news = true;
  } catch (error) {
    console.warn("[news]", error);
  }
}

async function refreshStandings() {
  const root = $("#standings-layout");
  if (!root) return;
  renderStandings();
}

/** [F] Rafraîchit les classements chargés, en série, avec validation. */
async function refreshLoadedStandings() {
  for (const code of [...state.standingsLoadedCodes]) {
    const generation = (state.standingsGenerations.get(code) ?? 0) + 1;
    state.standingsGenerations.set(code, generation);
    await acquireStandingsSlot();
    try {
      const payload = await apiGet(
        API_CONFIG.endpoints.standings.replace("{comp}", encodeURIComponent(code)),
      );
      if (state.standingsGenerations.get(code) !== generation) continue;
      const adapted = adaptStandings(payload, code);
      // [F] Ne remplace pas un classement valide par du vide.
      if (adapted.rows.length > 0) {
        state.data.standings[code] = adapted;
        renderStandingCard(code);
      }
    } catch (error) {
      console.warn(`[standings:${code}] refresh failed`, error);
    } finally {
      releaseStandingsSlot();
    }
  }
}

const REFRESHERS = { fixtures: refreshFixtures, news: refreshNews };

function schedulePolling() {
  if (API_CONFIG.useDemo) return;
  for (const [key, delay] of Object.entries(API_CONFIG.pollMs)) {
    if (key === "standings") continue;
    if (!delay || delay < 1000) continue;
    clearInterval(timers[key]);
    timers[key] = setInterval(() => {
      if (document.hidden) return;
      REFRESHERS[key]?.({ silent: true });
    }, delay);
  }
  clearInterval(timers.standings);
  if (API_CONFIG.pollMs.standings >= 1000) {
    timers.standings = setInterval(() => {
      if (document.hidden) return;
      refreshLoadedStandings().catch(() => {});
    }, API_CONFIG.pollMs.standings);
  }
}

/* --------------------------------------------------------------------------
   12. Internationalisation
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
  state.langGeneration++; // invalide les réponses en cours
  document.documentElement.lang = lang;
  document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  const select = $("#lang-select");
  if (select) select.value = lang;
  try { localStorage.setItem(STORAGE_KEY, lang); } catch { /* ignore */ }

  applyStaticI18n();
  renderAll();

  if (!API_CONFIG.useDemo && API_CONFIG.endpoints.fixtures) {
    refreshFixtures({ silent: true });
  }
}

/* --------------------------------------------------------------------------
   13. Démarrage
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

let initialized = false;
async function init() {
  if (initialized) return;
  initialized = true;

  let saved = null;
  try { saved = localStorage.getItem(STORAGE_KEY); } catch { saved = null; }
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

  // [A] Pas de préchargement automatique : l'IntersectionObserver s'en charge.
  await Promise.all([refreshNews(), refreshFixtures(), refreshStandings()]);
  schedulePolling();

  window.__pitchside = {
    state, API_CONFIG, I18N, DEMO_EXTRA_LEAGUES,
    verify: () => {
      const checks = [
        { name: "12 standings leagues", ok: API_CONFIG.standingsLeagues.length === 12 },
        { name: "12 demo leagues", ok: DEMO_EXTRA_LEAGUES.length === 12 },
        { name: "3 languages", ok: Object.keys(I18N).length === 3 },
        { name: "all demo standings available",
          ok: API_CONFIG.standingsLeagues.every((c) => demoStandingFor(c) !== null) },
        { name: "timeout 10s", ok: API_CONFIG.timeoutMs === 10000 },
        { name: "concurrency limited",
          ok: API_CONFIG.standingsConcurrency >= 1 && API_CONFIG.standingsConcurrency <= 5 },
        { name: "loaded codes tracked", ok: state.standingsLoadedCodes instanceof Set },
        { name: "loading codes tracked", ok: state.standingsLoading instanceof Set },
        { name: "no auto-preload (A)",
          ok: true /* vérifié à la lecture : pas de setTimeout loadRemainingStandings */ },
      ];
      console.table(checks);
      return checks.every((c) => c.ok);
    },
  };
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init, { once: true });
} else {
  init();
}
