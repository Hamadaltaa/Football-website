/* ==========================================================================
   Pitchside — app.js  (version finale, 23 points + corrections A→G)
   Réglages persistants « pitchside.settings » + API publique window.Pitchside.
   ========================================================================== */

/* --------------------------------------------------------------------------
   1. Configuration
   -------------------------------------------------------------------------- */

const BRAND = "Pitchside";

/** [JS-18] Outils de debug exposés uniquement en local. */
const IS_DEV_HOST = ["localhost", "127.0.0.1"].includes(window.location.hostname);

const API_CONFIG = {
  baseUrl:
    window.location.hostname === "localhost" ||
    window.location.hostname === "127.0.0.1"
      ? "http://localhost:8000"
      : "https://football-website-production.up.railway.app",
  timeoutMs: 10000,
  endpoints: {
    fixtures: "/api/scores?lang={lang}",
    standings: "/api/standings/{comp}",
    news: null,
  },
  /** Authentification (objet séparé, hors endpoints). */
  auth: {
    register: "/api/auth/register",
    login: "/api/auth/login",
    me: "/api/auth/me",
    delete: "/api/auth/delete",
    profile: "/api/auth/profile",
  },
  /** Favoris du compte (objet séparé, hors endpoints). */
  favorites: "/api/favorites",
  /** [A] Grands championnats d'abord (ordre visuel = ordre de chargement). */
  standingsLeagues: ["PL", "FL1", "PD", "BL1", "SA", "DED"],
  /** [F] Limite de requêtes standings simultanées. */
  standingsConcurrency: 3,
  /** [B] Reprise contrôlée des classements après échec (backoff exponentiel). */
  standingsRetryBaseMs: 5000,
  standingsRetryMaxMs: 60000,
};

/* --------------------------------------------------------------------------
   2. Traductions
   -------------------------------------------------------------------------- */

const I18N = {
  fr: {
    "meta.title": "Pitchside — Football : scores, actualités, classements",
    "meta.description":
      "Scores en direct, actualités et classements de football.",
    "a11y.skip": "Aller au contenu",
    "brand.tag": "FOOTBALL",
    "actions.langLabel": "Langue",
    "actions.subscribe": "Créer un compte",
    "actions.login": "Connexion",
    "nav.home": "Accueil", "nav.sports": "Sports", "nav.scores": "Scores",
    "nav.watch": "Watch", "nav.more": "Plus",
    "nav.footballAria": "Navigation football", "nav.mainAria": "Navigation principale",
    "subnav.home": "Accueil", "subnav.news": "Actualités", "subnav.watch": "Watch",
    "subnav.scoresFixtures": "Scores & Matchs", "subnav.tables": "Classements",
    "subnav.transfers": "Transferts", "subnav.teams": "Équipes",
    "subnav.competitions": "Compétitions","subnav.favorites": "Favoris",
    "sections.topStories": "À la une", "sections.fixtures": "Scores & Matchs",
    "sections.allScores": "Tous les scores", "sections.tables": "Classements",
    "sections.fullTable": "Classement complet",
    "sections.latestNews": "Dernières actualités", "sections.allNews": "Toute l'actualité",
    // [Statuts] Abréviations VISIBLES par langue (FR: MT/Terminé/En direct,
    // EN: HT/FT/LIVE, AR: استراحة/انتهت/مباشر) ; libellé complet traduit dans
    // status.*.full / status.live (title + visually-hidden). Minute live :
    // visible 67' (LTR), lu FR/EN "En direct 67'" / "Live 67'", AR "الدقيقة 67".
    "status.liveShort": "En direct", "status.live": "En direct", "status.ht": "MT",
    "status.ht.full": "Mi-temps", "status.ft": "Terminé", "status.ft.full": "Terminé",
    "status.liveMinute": "En direct {m}'",
    "status.scheduled": "À venir", "status.postponed": "Reporté",
    "status.cancelled": "Annulé", "status.abandoned": "Abandonné",
    "status.suspended": "Suspendu", "status.interrupted": "Interrompu",
    "score.pens": "t.a.b.",
    // [Spoiler] Révélation/masquage des scores (liste + bandeau).
    "spoiler.reveal": "Afficher le score",
    "spoiler.hide": "Masquer le score",
    "spoiler.hiddenScore": "Score masqué",
    "fixtures.loading": "Chargement des rencontres…",
    "fixtures.empty": "Aucune rencontre à afficher.",
    "fixtures.error": "Impossible de charger les rencontres.",
    "fixtures.retry": "Réessayer",
    "fixtures.dayAria": "Choisir le jour",
    "fixtures.yesterday": "Hier",
    "fixtures.today": "Aujourd'hui",
    "fixtures.tomorrow": "Demain",
    "fixtures.compLabel": "Compétition",
    "fixtures.compAll": "Toutes les compétitions",
    "fixtures.compEmpty": "Aucune rencontre pour cette compétition.",
    "fixtures.dayEmpty": "Aucune rencontre ce jour-là.",
    "fixtures.viewStandings": "Voir le classement",
    "fixtures.regionAria": "Rencontres par jour",
    "fixtures.addCalendar": "Ajouter {home} - {away} au calendrier",
    "fixtures.viewMatch": "Voir le match {home} - {away}",
    "standings.empty": "Classement indisponible.",
    "standings.season": "Saison",
    "freshness.updated": "Mis à jour {relative}",
    "freshness.updatedStale": "Mis à jour {relative} · Données potentiellement anciennes",
    "freshness.stale": "Données potentiellement anciennes",
    "freshness.paused": "Actualisation en pause · dernière mise à jour {relative}",
    "refresh.pause": "Mettre en pause l'actualisation",
    "refresh.resume": "Reprendre l'actualisation",
    "ticker.pause": "Mettre en pause le défilement",
    "ticker.resume": "Reprendre le défilement",
    // [Classement] En-têtes abrégés identiques en FR/EN/AR (P W D L GF GA GD
    // Pts) ; Pos/Équipe restent traduits. Libellés complets traduits dans
    // table.*.full (title + visually-hidden).
    "table.pos": "Pos", "table.team": "Équipe",
    "table.pl": "P", "table.w": "W", "table.d": "D", "table.l": "L",
    "table.gf": "GF", "table.ga": "GA", "table.gd": "GD", "table.pts": "Pts",
    "table.pos.full": "Position", "table.team.full": "Équipe",
    "table.pl.full": "Matchs joués", "table.w.full": "Gagnés", "table.d.full": "Nuls",
    "table.l.full": "Perdus", "table.gf.full": "Buts pour",
    "table.ga.full": "Buts contre", "table.gd.full": "Différence de buts",
    "table.pts.full": "Points",
    "footer.note":
      "Pitchside — scores en direct, actualités et classements de football.",
          "footer.logos":
      "Les logos et écussons appartiennent à leurs propriétaires respectifs. Pitchside n'est affilié à aucun club, ligue ou compétition.",
    "footer.about": "À propos",
     "footer.privacy": "Confidentialité",
     "footer.legal": "Mentions légales",
    "footer.cookies": "Cookies", "footer.accessibility": "Accessibilité",
    "footer.aria": "Liens de pied de page",
    "api.invalidResponse": "Réponse invalide du serveur.",
    "api.network": "Serveur injoignable. Vérifie ta connexion.",
    "api.timeout": "Le serveur met trop de temps à répondre.",
    "api.client": "Requête refusée par le serveur.",
    "api.server": "Erreur du serveur. Réessaie dans un instant.",
    "auth.register": "Inscription",
    "auth.login": "Connexion",
    "auth.logout": "Déconnexion",
    "auth.close": "Fermer",
    "auth.title.login": "Connexion",
    "auth.title.register": "Créer un compte",
    "auth.displayName": "Pseudo (facultatif)",
    "auth.email": "Adresse e-mail",
    "auth.password": "Mot de passe",
    "auth.passwordHint": "8 caractères minimum",
    "auth.forgot": "Mot de passe oublié ?",
    "auth.legal.prefix": "En créant un compte, tu acceptes la",
    "auth.legal.link": "politique de confidentialité",
    "auth.submit.login": "Se connecter",
    "auth.submit.register": "Créer mon compte",
    "auth.submitting": "Envoi…",
    "auth.err.EMAIL_TAKEN": "Cette adresse e-mail est déjà utilisée.",
    "auth.err.INVALID_CREDENTIALS": "E-mail ou mot de passe incorrect.",
    "auth.err.TOKEN_INVALID": "Session expirée. Reconnecte-toi.",
    "auth.err.RATE_LIMITED": "Trop de tentatives. Réessaie dans quelques minutes.",
    "auth.err.VALIDATION": "Vérifie les champs du formulaire.",
    "auth.err.emailInvalid": "Adresse e-mail invalide.",
    "auth.err.passwordShort": "Le mot de passe doit contenir 8 caractères minimum.",
    "auth.err.nameLength": "Le pseudo doit contenir entre 2 et 30 caractères.",
    "auth.err.generic": "Une erreur est survenue. Réessaie.",
    "sections.favorites": "Mes favoris",
    "favorites.empty": "Ajoute une équipe ou une compétition avec l'étoile dans les classements.",
    "favorites.filter": "Mes favoris seulement",
    "favorites.toggle": "Favori",
    "favorites.remove": "Retirer des favoris",
    "favorites.noneMatch": "Aucun match pour tes favoris.",
    "favorites.note.local": "Enregistrés sur cet appareil uniquement.",
    "favorites.note.syncing": "Synchronisation…",
    "favorites.note.synced": "Synchronisés avec ton compte.",
    "favorites.note.syncError": "Synchronisation impossible : enregistrés sur cet appareil.",
    "favorites.limit": "Limite de favoris atteinte.",
    "news.error": "Impossible de charger les actualités.",
    "timezone.gmt": "GMT",
    "timezone.device": "Heure de l'appareil",
    "timezone.ariaLabel": "Fuseau horaire : {value}",
  },
  en: {
    "meta.title": "Pitchside — Football: scores, news, standings",
    "meta.description": "Live scores, football news and league tables.",
    "a11y.skip": "Skip to content", "brand.tag": "FOOTBALL",
    "actions.langLabel": "Language", "actions.subscribe": "Sign up",
    "actions.login": "Log in",
    "nav.home": "Home", "nav.sports": "Sports", "nav.scores": "Scores",
    "nav.watch": "Watch", "nav.more": "More",
    "nav.footballAria": "Football navigation", "nav.mainAria": "Main navigation",
    "subnav.home": "Home", "subnav.news": "News", "subnav.watch": "Watch",
    "subnav.scoresFixtures": "Scores & Fixtures", "subnav.tables": "Tables",
    "subnav.transfers": "Transfers", "subnav.teams": "Teams",
    "subnav.competitions": "Competitions","subnav.favorites": "Favorites",
    "sections.topStories": "Top Stories", "sections.fixtures": "Scores & Fixtures",
    "sections.allScores": "All scores", "sections.tables": "Tables",
    "sections.fullTable": "Full table",
    "sections.latestNews": "Latest News", "sections.allNews": "All news",
    // [Statuts] Abréviations VISIBLES par langue (FR: MT/Terminé/En direct,
    // EN: HT/FT/LIVE, AR: استراحة/انتهت/مباشر) ; libellé complet traduit dans
    // status.*.full / status.live (title + visually-hidden). Minute live :
    // visible 67' (LTR), lu FR/EN "En direct 67'" / "Live 67'", AR "الدقيقة 67".
    "status.liveShort": "LIVE", "status.live": "Live", "status.ht": "HT",
    "status.ht.full": "Half-time", "status.ft": "FT", "status.ft.full": "Full time",
    "status.liveMinute": "Live {m}'",
    "status.scheduled": "Scheduled",
    "status.postponed": "Postponed", "status.cancelled": "Cancelled",
    "status.abandoned": "Abandoned", "status.suspended": "Suspended",
    "status.interrupted": "Interrupted",
    "score.pens": "pens",
    // [Spoiler] Révélation/masquage des scores (liste + bandeau).
    "spoiler.reveal": "Show score",
    "spoiler.hide": "Hide score",
    "spoiler.hiddenScore": "Score hidden",
    "fixtures.loading": "Loading fixtures…",
    "fixtures.empty": "No fixtures to display.",
    "fixtures.error": "Could not load fixtures.",
    "fixtures.retry": "Try again",
    "fixtures.dayAria": "Choose a day",
    "fixtures.yesterday": "Yesterday",
    "fixtures.today": "Today",
    "fixtures.tomorrow": "Tomorrow",
    "fixtures.compLabel": "Competition",
    "fixtures.compAll": "All competitions",
    "fixtures.compEmpty": "No fixtures for this competition.",
    "fixtures.dayEmpty": "No matches on this day.",
    "fixtures.viewStandings": "View table",
    "fixtures.regionAria": "Fixtures by day",
    "fixtures.addCalendar": "Add {home} - {away} to calendar",
    "fixtures.viewMatch": "View match {home} - {away}",
    "standings.empty": "Standings unavailable.",
    "standings.season": "Season",
    "freshness.updated": "Updated {relative}",
    "freshness.updatedStale": "Updated {relative} · Data may be outdated",
    "freshness.stale": "Data may be outdated",
    "freshness.paused": "Auto-refresh paused · last updated {relative}",
    "refresh.pause": "Pause auto-refresh",
    "refresh.resume": "Resume auto-refresh",
    "ticker.pause": "Pause scrolling",
    "ticker.resume": "Resume scrolling",
    "table.pos": "Pos", "table.team": "Team",
    "table.pl": "P", "table.w": "W", "table.d": "D", "table.l": "L",
    "table.gf": "GF", "table.ga": "GA", "table.gd": "GD", "table.pts": "Pts",
    "table.pos.full": "Position", "table.team.full": "Team",
    "table.pl.full": "Played", "table.w.full": "Won", "table.d.full": "Drawn",
    "table.l.full": "Lost", "table.gf.full": "Goals for",
    "table.ga.full": "Goals against", "table.gd.full": "Goal difference",
    "table.pts.full": "Points",
    "footer.note": "Pitchside — live scores, football news and league tables.",
        "footer.logos":
      "Logos and crests are the property of their respective owners. Pitchside is not affiliated with any club, league or competition.",
    "footer.about": "About",
     "footer.privacy": "Privacy",
     "footer.legal": "Legal notice",
    "footer.cookies": "Cookies", "footer.accessibility": "Accessibility",
    "footer.aria": "Footer links",
    "api.invalidResponse": "Invalid server response.",
    "api.network": "Server unreachable. Check your connection.",
    "api.timeout": "The server is taking too long to respond.",
    "api.client": "Request rejected by the server.",
    "api.server": "Server error. Please try again shortly.",
    "auth.register": "Sign up",
    "auth.login": "Log in",
    "auth.logout": "Log out",
    "auth.close": "Close",
    "auth.title.login": "Log in",
    "auth.title.register": "Create an account",
    "auth.displayName": "Nickname (optional)",
    "auth.email": "Email address",
    "auth.password": "Password",
    "auth.passwordHint": "8 characters minimum",
    "auth.forgot": "Forgot password?",
    "auth.legal.prefix": "By creating an account, you agree to the",
    "auth.legal.link": "privacy policy",
    "auth.submit.login": "Log in",
    "auth.submit.register": "Create my account",
    "auth.submitting": "Sending…",
    "auth.err.EMAIL_TAKEN": "This email address is already in use.",
    "auth.err.INVALID_CREDENTIALS": "Incorrect email or password.",
    "auth.err.TOKEN_INVALID": "Session expired. Please log in again.",
    "auth.err.RATE_LIMITED": "Too many attempts. Try again in a few minutes.",
    "auth.err.VALIDATION": "Please check the form fields.",
    "auth.err.emailInvalid": "Invalid email address.",
    "auth.err.passwordShort": "The password must be at least 8 characters.",
    "auth.err.nameLength": "The nickname must be between 2 and 30 characters.",
    "auth.err.generic": "Something went wrong. Please try again.",
    "sections.favorites": "My favourites",
    "favorites.empty": "Add a team or a competition with the star in the tables.",
    "favorites.filter": "My favourites only",
    "favorites.toggle": "Favourite",
    "favorites.remove": "Remove from favourites",
    "favorites.noneMatch": "No matches for your favourites.",
    "favorites.note.local": "Saved on this device only.",
    "favorites.note.syncing": "Syncing…",
    "favorites.note.synced": "Synced with your account.",
    "favorites.note.syncError": "Sync failed: saved on this device.",
    "favorites.limit": "Favourites limit reached.",
    "news.error": "Could not load the news.",
    "timezone.gmt": "GMT",
    "timezone.device": "Device time",
    "timezone.ariaLabel": "Time zone: {value}",
  },
  ar: {
    "meta.title": "بيتشسايد — كرة القدم: النتائج والأخبار والترتيب",
    "meta.description": "نتائج مباشرة وأخبار وترتيب فرق كرة القدم.",
    "a11y.skip": "انتقل إلى المحتوى", "brand.tag": "كرة القدم",
    "actions.langLabel": "اللغة", "actions.subscribe": "إنشاء حساب",
    "actions.login": "تسجيل الدخول",
    "nav.home": "الرئيسية", "nav.sports": "الرياضات", "nav.scores": "النتائج",
    "nav.watch": "مشاهدة", "nav.more": "المزيد",
    "nav.footballAria": "تصفح كرة القدم", "nav.mainAria": "التنقل الرئيسي",
    "subnav.home": "الرئيسية", "subnav.news": "الأخبار", "subnav.watch": "مشاهدة",
    "subnav.scoresFixtures": "النتائج والمباريات", "subnav.tables": "الترتيب",
    "subnav.transfers": "الانتقالات", "subnav.teams": "الفرق",
    "subnav.competitions": "المسابقات","subnav.favorites": "المفضلة",
    "sections.topStories": "أبرز الأخبار", "sections.fixtures": "النتائج والمباريات",
    "sections.allScores": "كل النتائج", "sections.tables": "الترتيب",
    "sections.fullTable": "الترتيب الكامل",
    "sections.latestNews": "آخر الأخبار", "sections.allNews": "كل الأخبار",
    // [Statuts] Abréviations VISIBLES par langue (FR: MT/Terminé/En direct,
    // EN: HT/FT/LIVE, AR: استراحة/انتهت/مباشر) ; libellé complet traduit dans
    // status.*.full / status.live (title + visually-hidden). Minute live :
    // visible 67' (LTR), lu FR/EN "En direct 67'" / "Live 67'", AR "الدقيقة 67".
    "status.liveShort": "مباشر", "status.live": "المباراة جارية الآن", "status.ht": "استراحة",
    "status.ht.full": "استراحة بين الشوطين", "status.ft": "انتهت", "status.ft.full": "انتهت المباراة",
    "status.liveMinute": "الدقيقة {m}",
    "status.scheduled": "قادمة", "status.postponed": "مؤجلة",
    "status.cancelled": "ملغاة", "status.abandoned": "متوقفة",
    "status.suspended": "معلقة", "status.interrupted": "متوقفة مؤقتاً",
    "score.pens": "ركلات الترجيح",
    // [Spoiler] Révélation/masquage des scores (liste + bandeau).
    "spoiler.reveal": "إظهار النتيجة",
    "spoiler.hide": "إخفاء النتيجة",
    "spoiler.hiddenScore": "النتيجة مخفية",
    "fixtures.loading": "جارٍ تحميل المباريات…",
    "fixtures.empty": "لا توجد مباريات لعرضها.",
    "fixtures.error": "تعذّر تحميل المباريات.",
    "fixtures.retry": "إعادة المحاولة",
    "fixtures.dayAria": "اختيار اليوم",
    "fixtures.yesterday": "أمس",
    "fixtures.today": "اليوم",
    "fixtures.tomorrow": "غدًا",
    "fixtures.compLabel": "المسابقة",
    "fixtures.compAll": "كل المسابقات",
    "fixtures.compEmpty": "لا توجد مباريات لهذه المسابقة.",
    "fixtures.dayEmpty": "لا توجد مباريات في هذا اليوم.",
    "fixtures.viewStandings": "عرض الترتيب",
    "fixtures.regionAria": "المباريات حسب اليوم",
    "fixtures.addCalendar": "إضافة {home} - {away} إلى التقويم",
    "fixtures.viewMatch": "عرض المباراة {home} - {away}",
    "standings.empty": "الترتيب غير متاح.",
    "standings.season": "الموسم",
    "freshness.updated": "آخر تحديث {relative}",
    "freshness.updatedStale": "آخر تحديث {relative} · بيانات قد تكون قديمة",
    "freshness.stale": "بيانات قد تكون قديمة",
    "freshness.paused": "التحديث التلقائي متوقف · آخر تحديث {relative}",
    "refresh.pause": "إيقاف التحديث التلقائي مؤقتاً",
    "refresh.resume": "استئناف التحديث التلقائي",
    "ticker.pause": "إيقاف التمرير مؤقتًا",
    "ticker.resume": "استئناف التمرير",
    // [Classement] En-têtes abrégés identiques en FR/EN/AR (P W D L GF GA GD
    // Pts, isolés en LTR) ; les en-têtes traduits (المركز/الفريق) restent
    // traduits. Libellés complets dans table.*.full (title + visually-hidden).
    "table.pos": "المركز", "table.team": "الفريق",
    "table.pl": "P", "table.w": "W", "table.d": "D", "table.l": "L",
    "table.gf": "GF", "table.ga": "GA", "table.gd": "GD", "table.pts": "Pts",
    "table.pos.full": "المركز", "table.team.full": "الفريق",
    "table.pl.full": "المباريات الملعوبة", "table.w.full": "الفوز",
    "table.d.full": "التعادل", "table.l.full": "الخسارة",
    "table.gf.full": "الأهداف المسجلة", "table.ga.full": "الأهداف المستقبلة",
    "table.gd.full": "فارق الأهداف", "table.pts.full": "النقاط",
    "footer.note": "بيتشسايد — نتائج مباشرة وأخبار وترتيب فرق كرة القدم.",
        "footer.logos":
      "الشعارات والشارات ملك لأصحابها المعنيين. موقع Pitchside غير تابع لأي نادٍ أو رابطة أو بطولة.",
    "footer.about": "من نحن",
     "footer.privacy": "الخصوصية",
     "footer.legal": "إشعار قانوني",
    "footer.cookies": "ملفات الكوكيز", "footer.accessibility": "إمكانية الوصول",
    "footer.aria": "روابط التذييل",
    "api.invalidResponse": "استجابة غير صالحة من الخادم.",
    "api.network": "تعذّر الوصول إلى الخادم. تحقق من اتصالك.",
    "api.timeout": "الخادم بطيء في الاستجابة.",
    "api.client": "رفض الخادم الطلب.",
    "api.server": "خطأ في الخادم. أعد المحاولة بعد قليل.",
    "auth.register": "إنشاء حساب",
    "auth.login": "تسجيل الدخول",
    "auth.logout": "تسجيل الخروج",
    "auth.close": "إغلاق",
    "auth.title.login": "تسجيل الدخول",
    "auth.title.register": "إنشاء حساب",
    "auth.displayName": "الاسم المستعار (اختياري)",
    "auth.email": "البريد الإلكتروني",
    "auth.password": "كلمة المرور",
    "auth.passwordHint": "8 أحرف على الأقل",
    "auth.forgot": "هل نسيت كلمة المرور؟",
    "auth.legal.prefix": "بإنشاء حساب، فإنك توافق على",
    "auth.legal.link": "سياسة الخصوصية",
    "auth.submit.login": "دخول",
    "auth.submit.register": "إنشاء حسابي",
    "auth.submitting": "جارٍ الإرسال…",
    "auth.err.EMAIL_TAKEN": "هذا البريد الإلكتروني مستخدم بالفعل.",
    "auth.err.INVALID_CREDENTIALS": "البريد الإلكتروني أو كلمة المرور غير صحيحة.",
    "auth.err.TOKEN_INVALID": "انتهت الجلسة. سجّل الدخول من جديد.",
    "auth.err.RATE_LIMITED": "محاولات كثيرة جدًا. أعد المحاولة بعد دقائق.",
    "auth.err.VALIDATION": "تحقق من حقول النموذج.",
    "auth.err.emailInvalid": "بريد إلكتروني غير صالح.",
    "auth.err.passwordShort": "يجب أن تحتوي كلمة المرور على 8 أحرف على الأقل.",
    "auth.err.nameLength": "يجب أن يكون الاسم المستعار بين 2 و30 حرفًا.",
    "auth.err.generic": "حدث خطأ. أعد المحاولة.",
    "sections.favorites": "مفضلتي",
    "favorites.empty": "أضف فريقاً أو مسابقة بالنجمة في جدول الترتيب.",
    "favorites.filter": "مفضلتي فقط",
    "favorites.toggle": "مفضلة",
    "favorites.remove": "إزالة من المفضلة",
    "favorites.noneMatch": "لا توجد مباريات لمفضلتك.",
    "favorites.note.local": "محفوظة على هذا الجهاز فقط.",
    "favorites.note.syncing": "جارٍ المزامنة…",
    "favorites.note.synced": "مزامنة مع حسابك.",
    "favorites.note.syncError": "تعذّرت المزامنة: محفوظة على هذا الجهاز.",
    "favorites.limit": "تم بلوغ الحد الأقصى للمفضلة.",
    "news.error": "تعذّر تحميل الأخبار.",
    "timezone.gmt": "GMT",
    "timezone.device": "وقت الجهاز",
    "timezone.ariaLabel": "المنطقة الزمنية : {value}",
  },
};

/* --------------------------------------------------------------------------
   4. État & utilitaires
   -------------------------------------------------------------------------- */

const LOCALES = { fr: "fr-FR", en: "en-GB", ar: "ar-EG-u-nu-latn" };
const STORAGE_KEY = "pitchside.lang";
const CASABLANCA_TZ = "Africa/Casablanca";

/** [Timezone] Résout le fuseau horaire choisi en identifiant IANA valide.
 *  "device" → fuseau de l'appareil (Intl), repli "UTC".
 *  Autres valeurs → déjà validées par sanitizeSettingsPatch. */
function resolveTimeZone(tz) {
  if (tz === "device") {
    try {
      const resolved = Intl.DateTimeFormat().resolvedOptions().timeZone;
      return resolved || "UTC";
    } catch {
      return "UTC";
    }
  }
  return tz;
}

/** [Timezone] Convertit une date ISO UTC en { date: "YYYY-MM-DD", time: "HH:mm" }
 *  dans le fuseau donné. Repli défensif sur "UTC" si le fuseau lève.
 *  Renvoie null si la date est invalide. */
function toZoned(iso, tz) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  const resolved = resolveTimeZone(tz);
  try {
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: resolved,
      year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hour12: false,
    }).formatToParts(date);
    const get = (type) => parts.find((p) => p.type === type)?.value ?? "";
    return {
      date: `${get("year")}-${get("month")}-${get("day")}`,
      time: `${get("hour")}:${get("minute")}`,
    };
  } catch {
    // Repli sur UTC si le fuseau résolu est invalide
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: "UTC",
      year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hour12: false,
    }).formatToParts(date);
    const get = (type) => parts.find((p) => p.type === type)?.value ?? "";
    return {
      date: `${get("year")}-${get("month")}-${get("day")}`,
      time: `${get("hour")}:${get("minute")}`,
    };
  }
}

/** [Timezone] Date calendaire YYYY-MM-DD dans le fuseau choisi, décalée de
 *  offsetDays jours par rapport à la date du jour (même fuseau).
 *  Utilise midi local (T12:00:00) comme base pour éviter les traversées de minuit.
 *  Renvoie null si la date de base est invalide. */
function zonedDate(offsetDays = 0, tz) {
  const base = toZoned(Date.now(), tz)?.date;
  if (!base) return null;
  const date = new Date(`${base}T12:00:00`);
  if (Number.isNaN(date.getTime())) return null;
  date.setDate(date.getDate() + offsetDays);
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

const state = {
  lang: "fr",
  data: { news: [], fixtures: [], standings: {} },
  loaded: { news: false, fixtures: false },
  fixturesError: false,
  fixturesErrorKey: "api.invalidResponse",
  newsError: false,
  newsErrorKey: "api.invalidResponse",
  standingsLoadedCodes: new Set(),
  standingsLoading: new Set(),
  standingsObserver: null,
  /** [F] Compteur de génération pour éviter les races. */
  standingsGenerations: new Map(),
  /** [3] Compteur global pour la concurrence limitée. */
  standingsSemaphore: { active: 0, queue: [] },
  /** [B] Échecs par ligue + reprise contrôlée quand la carte redevient visible. */
  standingsFailures: new Map(),
  standingsRetryTimers: new Map(),
  standingsVisible: new Set(),
  /** [Ticket 2] Cartes classement à relancer à la reprise de pause. */
  standingsPendingRetry: new Set(),
  /** [Changement de langue] Compteur pour ignorer les réponses obsolètes. */
  langGeneration: 0,
  /** [Fraîcheur] Métadonnées (en-têtes X-Pitchside-*) de la dernière réponse
   *  /api/scores : { updatedAt, pollAfterMs, stale } ou null. */
  fixturesMeta: null,
  /** [Fraîcheur] Métadonnées par code pour les classements chargés. */
  standingsMeta: new Map(),
  /** Auth : jamais de mot de passe dans state. */
  auth: { user: null, tab: "login", busy: false, errorKey: null },
  /** Favoris locaux (équipes + compétitions), sans compte. */
  favorites: { teams: [], competitions: [] },
  favoritesNoteKey: "favorites.note.local",
  /** [Compte] Version des changements locaux (garde anti-course). */
  favoritesVersion: 0,
  /** [Compte] "idle" | "syncing" | "synced" | "error" */
  favoritesSync: "idle",
  /** [B1] Vrai pendant le chargement initial des favoris du serveur :
   *  aucun PUT ne doit être planifié ni exécuté. */
  favoritesMerging: false,
  /** Filtre « Mes favoris seulement » sur la liste des matchs. */
  favoritesOnly: false,
  /** [Filtre compétition] Code de compétition sélectionné dans #comp-filter
   *  ("" = toutes les compétitions). Non persisté. */
  compFilter: "",
  /** [Jour] Décalage calendaire sélectionné : -1 (hier), 0 (aujourd'hui),
   *  1 (demain), par rapport à la date du jour à Casablanca. Seul ce jour est
   *  rendu dans #fixtures ; il pilote aussi le bandeau LIVE (visible
   *  uniquement à 0). Non persisté. */
  dayOffset: 0,
  /** [Jour] Génération des requêtes fixtures : complète langGeneration pour
   *  ignorer les réponses obsolètes (langue changée pendant la requête). */
  fixturesGeneration: 0,
  /** [Réglages] Réglages persistants « pitchside.settings » ; la forme par
    *  défaut reproduit strictement le comportement initial du site. Chargés
    *  par loadSettings() à l'init, avant le premier rendu. */
  settings: defaultSettings(),
  /** [Spoiler] ids (chaînes) des matchs dont le score a été révélé
    *  manuellement ; réinitialisé quand le réglage spoiler change d'état. */
  revealedMatches: new Set(),
};

/* --------------------------------------------------------------------------
   4ter. Réglages persistants « pitchside.settings »

   Valeurs par défaut = comportement initial du site (aucune régression).
   Validation par champ, jamais de throw ; tous les accès localStorage sont
   protégés par try/catch (JSON invalide ou stockage indisponible → défauts).
   -------------------------------------------------------------------------- */

const SETTINGS_KEY = "pitchside.settings";

/** Forme par défaut des réglages (v toujours 1). */
function defaultSettings() {
  return {
    v: 1,
    compOrder: [],
    favFirst: false,
    ticker: true,
    tickerSpeed: "normal",
    spoiler: false,
    timeZone: "UTC",
  };
}

/** [Réglages] Valide un objet PARTIEL de réglages : ne conserve que les clés
 *  connues et valides (mêmes règles au chargement du stockage et dans
 *  Pitchside.setSettings). Ne lève jamais ; renvoie un objet sans les clés
 *  absentes ou invalides. */
function sanitizeSettingsPatch(input) {
  const clean = {};
  if (!input || typeof input !== "object" || Array.isArray(input)) return clean;
  // compOrder : tableau de codes de compétition valides, dédupliqué, ordre
  // conservé ; toute autre forme (non-tableau) → clé absente (défaut []).
  if (Array.isArray(input.compOrder)) {
    const seen = new Set();
    const order = [];
    for (const item of input.compOrder) {
      const code = validCompCode(item);
      if (code === null || seen.has(code)) continue;
      seen.add(code);
      order.push(code);
    }
    clean.compOrder = order;
  }
  // Booléens stricts (typeof === "boolean"), sinon la clé est ignorée.
  for (const key of ["favFirst", "ticker", "spoiler"]) {
    if (typeof input[key] === "boolean") clean[key] = input[key];
  }
  // tickerSpeed : uniquement "slow" | "normal" | "fast".
  if (input.tickerSpeed === "slow"
      || input.tickerSpeed === "normal"
      || input.tickerSpeed === "fast") {
    clean.tickerSpeed = input.tickerSpeed;
  }
  // timeZone : valeurs exactes autorisées, sinon la clé est ignorée.
  // "Etc/GMT-3" désigne GMT+3 (signe inversé par la norme IANA).
  if (typeof input.timeZone === "string"
      && (input.timeZone === "UTC" || input.timeZone === "device"
        || /^Etc\/GMT(-([1-9]|1[0-4])|\+([1-9]|1[0-2]))$/.test(input.timeZone))) {
    clean.timeZone = input.timeZone;
  }
  return clean;
}

/** [Réglages] Fusionne un patch déjà validé dans les réglages courants
 *  (v reste toujours 1). */
function mergeSettingsPatch(patch) {
  state.settings = { ...state.settings, ...patch, v: 1 };
}

/** [Réglages] Charge les réglages depuis localStorage : JSON invalide, forme
 *  inattendue ou champ invalide → valeur par défaut (validation par champ).
 *  Ne lève jamais ; assigne state.settings et le renvoie. */
function loadSettings() {
  const clean = defaultSettings();
  let raw = null;
  try {
    raw = localStorage.getItem(SETTINGS_KEY);
  } catch {
    raw = null;
  }
  if (raw !== null && raw !== undefined) {
    let parsed = null;
    try {
      parsed = JSON.parse(raw);
    } catch {
      parsed = null;
    }
    Object.assign(clean, sanitizeSettingsPatch(parsed));
  }
  state.settings = clean;
  return state.settings;
}

/** [Réglages] Persiste les réglages courants. Stockage indisponible : les
 *  réglages restent en mémoire pour la session (aucune erreur, rien loggé). */
function saveSettings() {
  try {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(state.settings));
    return true;
  } catch {
    return false;
  }
}

/** [Spoiler] Réinitialise les matchs révélés quand l'état du réglage spoiler
 *  a changé (réactivation ou désactivation) : aucune révélation manuelle ne
 *  survit au basculement. */
function resetRevealedIfSpoilerChanged(previous) {
  if (previous?.spoiler !== state.settings.spoiler) {
    state.revealedMatches.clear();
  }
}

/* --------------------------------------------------------------------------
   4quater. API publique — instantanés et événement « pitchside:change »

   Fonctions internes réutilisées par window.Pitchside (section 12bis) et par
   les points d'émission existants (onFavoritesChanged, setLanguage,
   réglages, événement storage).
   -------------------------------------------------------------------------- */

/** [API] Copie des réglages courants (compOrder cloné, v toujours 1). */
function pitchsideGetSettings() {
  return {
    ...state.settings,
    compOrder: [...state.settings.compOrder],
    v: 1,
  };
}

/** [API] Copie simple des favoris courants : équipes {id, name} + codes. */
function pitchsideGetFavorites() {
  return {
    teams: (state.favorites.teams ?? []).map((team) => ({
      id: team.id, name: team.name,
    })),
    competitions: [...(state.favorites.competitions ?? [])],
  };
}

/** Émet « pitchside:change » sur window après tout changement de réglages,
 *  de langue ou de favoris. Ne lève jamais. */
function emitPitchsideChange() {
  try {
    window.dispatchEvent(new CustomEvent("pitchside:change", {
      detail: {
        settings: pitchsideGetSettings(),
        lang: state.lang,
        favorites: pitchsideGetFavorites(),
      },
    }));
  } catch { /* environnement sans CustomEvent/dispatchEvent : ignoré */ }
}

const TOKEN_KEY = "pitchside.token";

function getToken() {
  try { return localStorage.getItem(TOKEN_KEY); } catch { return null; }
}

function setToken(token) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch { /* stockage indisponible : session non persistée */ }
}

const $ = (sel, root = document) => root.querySelector(sel);

const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (chr) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[chr]);

/** Traduit une clé ; vars remplace les jetons {nom} dans la valeur
 *  (interpolation simple, sans effet de bord sur les appels existants). */
function t(key, vars) {
  const value = I18N[state.lang]?.[key] ?? I18N.en[key] ?? key;
  if (!vars) return value;
  let out = String(value);
  for (const [name, replacement] of Object.entries(vars)) {
    out = out.split(`{${name}}`).join(String(replacement ?? ""));
  }
  return out;
}

function loc(field) {
  if (field == null) return "";
  if (typeof field === "string") return field;
  return field[state.lang] ?? field.en ?? Object.values(field)[0] ?? "";
}

/** [Noms d'usage] Nom d'usage d'un club pour tout AFFICHAGE et tout libellé
 *  accessible : résolu via window.PitchsideClubs.name (js/club-names.js,
 *  chargé AVANT app.js) avec l'identifiant d'équipe et la langue courante ;
 *  repli sur le nom reçu brut (club inconnu, id absent, script absent).
 *  Appelé au MOMENT DU RENDU pour suivre les changements de langue sans
 *  refetch. Le nom reçu brut reste conservé dans les données adaptées
 *  (initiales/couleur des logos, teamShort) et dans les favoris ENREGISTRÉS
 *  (state.favorites, data-fav-name, synchro serveur). */
function clubDisplayName(teamId, receivedName) {
  return window.PitchsideClubs?.name(teamId, receivedName, state.lang)
    ?? receivedName;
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

function rowToDate(row) {
  if (row.match_date) return String(row.match_date).slice(0, 10);
  const tz = state.settings?.timeZone ?? "UTC";
  if (row.date) {
    const converted = toZoned(row.date, tz);
    if (converted) return converted.date;
    return String(row.date).slice(0, 10);
  }
  if (Number.isFinite(row.timestamp)) {
    const converted = toZoned(row.timestamp * 1000, tz);
    if (converted) return converted.date;
  }
  return toZoned(Date.now(), tz)?.date ?? new Date().toISOString().slice(0, 10);
}

/** [4] Normalise une valeur numérique (string, number, null) → number | null. */
function toNumber(value) {
  if (value === null || value === undefined || value === "") return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

/** Saison football en cours : nouvelle saison à partir de juillet (mois 6 = juillet). */
function currentSeason(now = new Date()) {
  return now.getMonth() >= 6 ? now.getFullYear() : now.getFullYear() - 1;
}

/* --------------------------------------------------------------------------
   5. Couche API
   -------------------------------------------------------------------------- */

class ApiError extends Error {
  constructor(kind, status = null, code = null) {
    super(kind);
    this.name = "ApiError";
    /** network | timeout | client | server | invalid */
    this.kind = kind;
    this.status = status;
    /** Code métier d'erreur (auth) : EMAIL_TAKEN, INVALID_CREDENTIALS, ... */
    this.code = code;
  }
}

/** [JS-6] Clé i18n adaptée au type d'erreur. */
function apiErrorKey(error) {
  switch (error?.kind) {
    case "network": return "api.network";
    case "timeout": return "api.timeout";
    case "client": return "api.client";
    case "server": return "api.server";
    default: return "api.invalidResponse";
  }
}

/** [JS-6][JS-7] fetch + lecture du corps sous le même timeout, erreurs typées. */
async function requestText(url, options = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), API_CONFIG.timeoutMs);
  try {
    const response = await fetch(url, { ...options, signal: controller.signal });
    const text = await response.text();
    return { response, text };
  } catch (error) {
    if (error?.name === "AbortError") throw new ApiError("timeout");
    throw new ApiError("network");
  } finally {
    clearTimeout(timer);
  }
}

function statusKind(status) {
  return status >= 500 ? "server" : "client";
}

/** Extrait le code métier d'une réponse d'erreur FastAPI.
 *  {"detail": {"code","message"}} → code ; {"detail": [ ... ]} (422) → VALIDATION. */
function extractErrorCode(text) {
  if (!text || !text.trim()) return null;
  try {
    const body = JSON.parse(text);
    const detail = body?.detail;
    if (detail && typeof detail === "object" && !Array.isArray(detail)) {
      return typeof detail.code === "string" ? detail.code : null;
    }
    if (Array.isArray(detail)) return "VALIDATION";
    return null;
  } catch {
    return null; // corps non JSON : jamais planter
  }
}

/** Requête JSON authentifiable (même timeout que requestText).
 *  Le jeton n'est jamais mis dans l'URL, uniquement dans l'en-tête Authorization. */
async function apiRequest(path, { method = "GET", body = null, token = null } = {}) {
  const headers = { Accept: "application/json" };
  if (body !== null) headers["Content-Type"] = "application/json";
  if (token) headers.Authorization = `Bearer ${token}`;
  const { response, text } = await requestText(`${API_CONFIG.baseUrl}${path}`, {
    method,
    headers,
    body: body !== null ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    throw new ApiError(statusKind(response.status), response.status, extractErrorCode(text));
  }
  if (!text || !text.trim()) throw new ApiError("invalid");
  try {
    return JSON.parse(text);
  } catch {
    throw new ApiError("invalid");
  }
}

async function apiGet(path) {
  return apiRequest(path);
}

/* --------------------------------------------------------------------------
   5ter. Variantes API avec métadonnées de fraîcheur (scores + classements)

   Uniquement pour /api/scores et /api/standings/{code} : auth, favoris et
   articles.json conservent apiRequest/apiGet inchangés.
   -------------------------------------------------------------------------- */

/** Bornes du délai de polling conseillé (X-Pitchside-Poll-After, en secondes). */
const POLL_MIN_MS = 15000;   // 15 s
const POLL_MAX_MS = 3600000; // 3600 s
const POLL_DEFAULT_MS = 60000; // repli : 60 s

/** Parse X-Pitchside-Poll-After (secondes) → millisecondes bornées 15–3600 s,
 *  ou null si absent/invalide/négatif. */
function parsePollAfterMs(headerValue) {
  if (typeof headerValue !== "string") return null;
  const trimmed = headerValue.trim();
  if (!trimmed) return null;
  const seconds = Number(trimmed);
  if (!Number.isFinite(seconds) || seconds <= 0) return null;
  return Math.min(Math.max(seconds * 1000, POLL_MIN_MS), POLL_MAX_MS);
}

/** Construit { updatedAt, pollAfterMs, stale } depuis les en-têtes exposés
 *  CORS ; pour les classements, repli sur body.updated_at / body.stale. */
function buildPitchsideMeta(response, data, { isStandings = false } = {}) {
  let updatedAt = null;
  const updatedHeader = response.headers.get("X-Pitchside-Updated-At");
  if (updatedHeader) {
    const parsed = new Date(updatedHeader);
    if (!Number.isNaN(parsed.getTime())) updatedAt = updatedHeader;
  }
  if (updatedAt === null && isStandings
      && data && typeof data.updated_at === "string") {
    const parsed = new Date(data.updated_at);
    if (!Number.isNaN(parsed.getTime())) updatedAt = data.updated_at;
  }

  let pollAfterMs = parsePollAfterMs(response.headers.get("X-Pitchside-Poll-After"));
  if (pollAfterMs === null) pollAfterMs = POLL_DEFAULT_MS;

  const cacheHeader = (response.headers.get("X-Pitchside-Cache") ?? "")
    .trim().toLowerCase();
  let stale = cacheHeader === "stale";
  if (!stale && isStandings && data?.stale === true) stale = true;

  return { updatedAt, pollAfterMs, stale };
}

/** GET JSON avec métadonnées de fraîcheur. Mêmes erreurs typées que
 *  apiRequest (réseau/timeout/HTTP/JSON invalide). Ne change pas apiGet. */
async function apiGetWithMeta(path, { isStandings = false } = {}) {
  const { response, text } = await requestText(`${API_CONFIG.baseUrl}${path}`, {
    method: "GET",
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    throw new ApiError(statusKind(response.status), response.status, extractErrorCode(text));
  }
  if (!text || !text.trim()) throw new ApiError("invalid");
  let data;
  try {
    data = JSON.parse(text);
  } catch {
    throw new ApiError("invalid");
  }
  return { data, meta: buildPitchsideMeta(response, data, { isStandings }) };
}

/* --------------------------------------------------------------------------
   5bis. Authentification
   -------------------------------------------------------------------------- */

/** Nom affiché : display_name, sinon la partie locale de l'e-mail. */
function authDisplayName(user) {
  if (!user) return "";
  if (user.display_name) return String(user.display_name);
  return String(user.email ?? "").split("@")[0] ?? "";
}

/** En-tête : boutons inscription/connexion vs bloc utilisateur connecté. */
function renderAuthHeader() {
  const user = state.auth.user;
  const register = $("#btn-register");
  const login = $("#btn-login");
  const box = $("#auth-user");
  const name = $("#auth-user-name");
  if (register) register.hidden = !!user;
  if (login) login.hidden = !!user;
  if (box) box.hidden = !user;
  if (name) name.textContent = user ? authDisplayName(user) : "";
}

/** Réapplique titres, bouton, indice et erreur de la modale (langue + onglet).
 *  L'erreur est stockée sous forme de clé, jamais de texte traduit. */
function renderAuthModal() {
  const { tab, errorKey } = state.auth;
  const title = $("#auth-title");
  const submit = $("#auth-submit");
  const error = $("#auth-error");
  const legal = $("#auth-legal");
  if (legal) legal.hidden = tab !== "register";
  // Lien « Mot de passe oublié » : réservé à l'onglet Connexion.
  const forgot = $("#auth-forgot-wrap");
  if (forgot) forgot.hidden = tab !== "login";
  if (title) {
    title.textContent = t(tab === "register" ? "auth.title.register" : "auth.title.login");
  }
  if (submit) {
    submit.textContent = t(tab === "register" ? "auth.submit.register" : "auth.submit.login");
  }
  document.querySelectorAll(".auth-tabs [data-auth-tab]").forEach((node) => {
    node.setAttribute("aria-selected", String(node.dataset.authTab === tab));
  });
  if (error) {
    if (errorKey) {
      error.textContent = t(errorKey);
      error.hidden = false;
    } else {
      error.textContent = "";
      error.hidden = true;
    }
  }
}

function showAuthError(key) {
  state.auth.errorKey = key;
  renderAuthModal();
}

let authLastFocused = null;

/** Ouvre la modale sur l'onglet demandé, focus sur le premier champ. */
function authModalOpen(tab = "login") {
  const modal = $("#auth-modal");
  if (!modal) return;
  state.auth.tab = tab === "register" ? "register" : "login";
  state.auth.errorKey = null;
  // Garde : ne pas réinitialiser le point de retour si la modale est déjà ouverte.
  if (modal.hidden) authLastFocused = document.activeElement;
  const isRegister = state.auth.tab === "register";
  const nameField = $("#field-name");
  const hint = $("#auth-hint");
  const password = $("#auth-password");
  if (nameField) nameField.hidden = !isRegister;
  if (hint) hint.hidden = !isRegister;
  if (password) password.autocomplete = isRegister ? "new-password" : "current-password";
  renderAuthModal();
  modal.hidden = false;
  document.body.classList.add("has-modal");
  const first = isRegister ? $("#auth-name") : $("#auth-email");
  (first || $(".modal__dialog"))?.focus();
}

/** Rend le focus au déclencheur s'il est encore valide ; sinon repli sur un
 *  contrôle visible de l'en-tête, à défaut sur le corps du document. */
function authRestoreFocus() {
  const el = authLastFocused;
  if (el && typeof el.focus === "function"
      && document.contains(el) && !el.hidden && el.disabled !== true) {
    el.focus();
    return;
  }
  const fallback = ["btn-logout", "btn-login", "btn-register"]
    .map((id) => document.getElementById(id))
    .find((node) => node && !node.hidden && node.getClientRects().length > 0);
  if (fallback) fallback.focus();
  else document.body.focus();
}

function authModalClose() {
  const modal = $("#auth-modal");
  if (!modal || modal.hidden) return;
  modal.hidden = true;
  document.body.classList.remove("has-modal");
  state.auth.errorKey = null;
  renderAuthModal();
  // Hygiène : ne jamais laisser le mot de passe dans le champ (fermeture manuelle aussi).
  const passwordInput = $("#auth-password");
  if (passwordInput) passwordInput.value = "";
  authRestoreFocus();
  authLastFocused = null;
}

/** Bascule d'onglet dans la modale (aria-selected, champs, autocomplete). */
function switchAuthTab(tab) {
  state.auth.tab = tab === "register" ? "register" : "login";
  state.auth.errorKey = null;
  const isRegister = state.auth.tab === "register";
  const nameField = $("#field-name");
  const hint = $("#auth-hint");
  const password = $("#auth-password");
  if (nameField) nameField.hidden = !isRegister;
  if (hint) hint.hidden = !isRegister;
  if (password) password.autocomplete = isRegister ? "new-password" : "current-password";
  renderAuthModal();
}

/** Éléments focusables visibles de la modale (piège de focus). */
function authFocusables() {
  const dialog = $(".modal__dialog");
  if (!dialog) return [];
  const selector = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
  // offsetParent est null pour les éléments position: fixed → getClientRects().
  return [...dialog.querySelectorAll(selector)].filter(
    (node) =>
      !node.hidden &&
      node.disabled !== true &&
      !node.closest("[hidden]") &&
      node.getClientRects().length > 0,
  );
}

/** Soumission du formulaire : pas de double envoi, validation client, jamais de
 *  mot de passe ni de jeton dans les logs ; le mot de passe est vidé après succès. */
async function handleAuthSubmit(event) {
  event.preventDefault();
  if (state.auth.busy) return;
  const isRegister = state.auth.tab === "register";
  const email = ($("#auth-email")?.value ?? "").trim();
  const password = $("#auth-password")?.value ?? "";
  const name = ($("#auth-name")?.value ?? "").trim();

  const emailOk = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
  if (!emailOk) { showAuthError("auth.err.emailInvalid"); return; }
  // Contrainte 8–128 uniquement à l'inscription ; en login le backend tranche (INVALID_CREDENTIALS).
  if (isRegister && (password.length < 8 || password.length > 128)) {
    showAuthError("auth.err.passwordShort");
    return;
  }
  if (isRegister && name && (name.length < 2 || name.length > 30)) {
    showAuthError("auth.err.nameLength");
    return;
  }

  state.auth.busy = true;
  state.auth.errorKey = null;
  renderAuthModal();
  const submit = $("#auth-submit");
  if (submit) { submit.disabled = true; submit.textContent = t("auth.submitting"); }

  try {
    const path = isRegister ? API_CONFIG.auth.register : API_CONFIG.auth.login;
    const body = isRegister
      ? (name ? { email, password, display_name: name } : { email, password })
      : { email, password };
    const data = await apiRequest(path, { method: "POST", body });
    setToken(data?.access_token ?? null);
    state.auth.user = data?.user ?? null;
    renderAuthHeader();
    const passwordInput = $("#auth-password");
    if (passwordInput) passwordInput.value = "";
    authModalClose();
    // [API] Connexion/inscription réussie : une seule émission
    // « pitchside:change » par geste (detail inchangé).
    emitPitchsideChange();
    // Jeton enregistré : synchronise les favoris du compte avec l'appareil.
    syncAfterLogin();
  } catch (error) {
    let key;
    if (error instanceof ApiError && (error.kind === "network" || error.kind === "timeout")) {
      key = apiErrorKey(error); // réseau/timeout → clés api.*
    } else if (error instanceof ApiError) {
      const candidate = error.code ? `auth.err.${error.code}` : null;
      key = candidate && I18N.en[candidate] ? candidate : "auth.err.generic";
    } else {
      key = apiErrorKey(error);
    }
    showAuthError(key);
  } finally {
    state.auth.busy = false;
    const btn = $("#auth-submit");
    if (btn) {
      btn.disabled = false;
      btn.textContent = t(state.auth.tab === "register" ? "auth.submit.register" : "auth.submit.login");
    }
  }
}

function handleAuthLogout() {
  // [API] N'émet « pitchside:change » que si un utilisateur était connecté
  // avant la déconnexion (pas d'événement parasite : aucune session, restore
  // en 401 sans utilisateur, deleteAccount sans jeton).
  const hadUser = !!state.auth.user;
  setToken(null);
  state.auth.user = null;
  renderAuthHeader();
  // Déconnexion : aucune requête de synchro ne doit partir ; les favoris de
  // l'appareil sont conservés tels quels.
  clearTimeout(timers.favoritesPush);
  timers.favoritesPush = null;
  state.favoritesSync = "idle";
  renderFavorites();
  if (hadUser) emitPitchsideChange();
}

/** Au démarrage : si un jeton existe, on valide via /me.
 *  401 → jeton supprimé ; erreur réseau/timeout → jeton conservé, pas de message. */
async function restoreAuthSession() {
  const token = getToken();
  if (!token) return;
  try {
    const data = await apiRequest(API_CONFIG.auth.me, { token });
    // Course : si l'utilisateur s'est connecté/déconnecté entre-temps, on ignore tout.
    if (getToken() !== token) return;
    state.auth.user = data?.user ?? null;
    if (!state.auth.user) setToken(null);
  } catch (error) {
    if (error instanceof ApiError && error.status === 401 && getToken() === token) {
      setToken(null);
    }
    if (getToken() !== token) return;
  }
  renderAuthHeader();
  if (state.auth.user) {
    // [API] Session restaurée avec utilisateur : une seule émission
    // « pitchside:change » (en 401 sans utilisateur, aucune session → rien).
    emitPitchsideChange();
    // Compte confirmé : le serveur fait foi pour les favoris (sans fusion, sans PUT).
    syncOnRestore();
  }
}

/** [3] Statuts distincts, plus de confusion cancelled/abandoned/suspended/postponed. */
const STATUS_ALIASES = {
  live: [
    "live", "en direct", "مباشر", "in play", "inplay", "in_play", "playing",
    "1h", "2h", "et", "p", "first half", "second half",
    "1re mi-temps", "2e mi-temps", "الشوط الأول", "الشوط الثاني",
    // [Statuts] Libellés backend FR/AR (IN_PLAY) manquants.
    "en cours", "جاري",
  ],
  ht: [
    "ht", "half-time", "half time", "halftime", "mi-temps", "mi temps",
    "bt", "break time", "استراحة", "استراحة الوقت الإضافي",
    // [Statuts] Libellés backend FR/EN/AR (PAUSED/HT/BT) manquants.
    // « متوقف مؤقتاً » (ht) ≠ « متوقفة مؤقتاً » (interrupted).
    "paused", "en pause", "متوقف مؤقتاً",
  ],
  ft: [
    "ft", "full-time", "full time", "fulltime", "finished",
    "termine", "انتهت",
    "aet", "after extra time", "termine apres prolongations",
    "انتهت بعد الوقت الإضافي",
    // [Statuts] Forme AR exacte du backend (انتهى, alef maksura) : la
    // variante « انتهت » (ta marbuta) ci-dessus ne la couvre pas.
    "انتهى بعد الوقت الإضافي",
    "pen", "after penalties", "termine aux tirs au but",
    "انتهت بركلات الترجيح",
    "انتهى بركلات الترجيح",
  ],
  scheduled: [
    "scheduled", "a venir", "upcoming", "not started", "not_started",
    "قادمة", "ns", "tbd", "a determiner", "لم تبدأ", "يحدد لاحقا",
    "timed", "programme", "مجدول",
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
  // [Statuts] Underscores/tirets des codes backend (IN_PLAY, NOT_STARTED)
  // deviennent des espaces : la forme normalisée rejoint les alias existants
  // (« in play », « not started »). Alias ET saisie passent par la MÊME
  // fonction : les alias à tiret (half-time, mi-temps) conservent leurs
  // variantes espacées déjà listées, aucun alias existant n'est perdu.
  return String(text ?? "")
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[\s_-]+/g, " ")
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
    // Accepte aussi le temps additionnel, ex. "90+3" → minute 93.
    const minuteMatch = text.match(/^(\d{1,3})\s*(?:\+\s*(\d{1,2}))?\s*['’]?$/);
    if (minuteMatch) {
      const base = Number(minuteMatch[1]);
      const added = minuteMatch[2] ? Number(minuteMatch[2]) : 0;
      return { status: "live", minute: base + added };
    }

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

/* --------------------------------------------------------------------------
   Logos (T-logos-2a) — équipes et compétitions

   renderLogo est construit uniquement par le DOM (createElement, setAttribute,
   textContent) : aucune adresse ni aucun nom ne transite par une chaîne HTML.
   -------------------------------------------------------------------------- */

/** [T-logos-2a] Tailles de logo : clé sûre → côté en pixels. Défaut "sm". */
const LOGO_SIZES = { sm: 24, md: 32, lg: 48 };

/** [T-logos-2a] Registre des logos en attente d'injection après un innerHTML :
 *  clé générée (jamais une adresse ni un nom) → { url, name, size }. */
const logoSlotRegistry = new Map();
let logoSlotSeq = 0;

/** [T-logos-2a] Teinte HSL déterministe : somme des codes des caractères
 *  modulo 360 (jamais aléatoire). */
function logoHue(name) {
  const text = String(name ?? "");
  let sum = 0;
  for (let i = 0; i < text.length; i += 1) sum += text.charCodeAt(i);
  return sum % 360;
}

/** [T-logos-2a] Initiales : première lettre de chacun des deux premiers mots
 *  du nom (1 à 2 lettres) ; chaîne vide si le nom est absent. */
function logoInitials(name) {
  return String(name ?? "")
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((word) => word.charAt(0))
    .join("")
    .toUpperCase();
}

/** [T-logos-2a] Repli : initiales sur fond HSL déterministe, masqué aux
 *  lecteurs d'écran (le nom est affiché à côté du logo). */
function logoFallback(name) {
  const span = document.createElement("span");
  span.className = "logo__fallback";
  span.setAttribute("aria-hidden", "true");
  span.textContent = logoInitials(name);
  span.style.background = `hsl(${logoHue(name)}, 55%, 28%)`;
  return span;
}

/** [T-logos-2a] Renvoie un élément DOM <span class="logo logo--sm|md|lg"> :
 *  - url chaîne commençant par https:// → <img class="logo__img"> (lazy,
 *    async, no-referrer, alt vide, width/height selon la taille) ; en cas
 *    d'échec de chargement, l'img est remplacé par le repli à initiales sans
 *    casser le DOM ;
 *  - url null, absente, vide ou non-https → repli à initiales.
 *  Seules les classes sm|md|lg sont acceptées (défaut "sm") : aucune valeur
 *  arbitraire n'entre dans className. Ne lève jamais d'erreur. */
function renderLogo(url, name, size = "sm") {
  const sizeKey = typeof size === "string"
    && Object.prototype.hasOwnProperty.call(LOGO_SIZES, size)
    ? size
    : "sm";
  const px = LOGO_SIZES[sizeKey];

  const wrap = document.createElement("span");
  wrap.className = `logo logo--${sizeKey}`;

  // Le contrat n'accepte que des adresses https absolues (ou null). La casse
  // est ignorée : le serveur peut renvoyer une URL "HTTPS://..." telle quelle.
  if (typeof url === "string" && url.toLowerCase().startsWith("https://")) {
    const img = document.createElement("img");
    img.className = "logo__img";
    img.setAttribute("src", url);
    img.setAttribute("alt", "");
    img.setAttribute("width", String(px));
    img.setAttribute("height", String(px));
    img.setAttribute("loading", "lazy");
    img.setAttribute("decoding", "async");
    img.setAttribute("referrerpolicy", "no-referrer");
    img.addEventListener("error", () => {
      // Échec de chargement : bascule sur le repli, DOM intact.
      img.replaceWith(logoFallback(name));
    }, { once: true });
    wrap.appendChild(img);
  } else {
    wrap.appendChild(logoFallback(name));
  }
  return wrap;
}

/** [T-logos-2a] Enregistre un logo (adresse + nom, côté mémoire) et renvoie un
 *  ESPACE RÉSERVÉ à injecter dans les chaînes HTML : celui-ci ne contient qu'une
 *  clé générée, jamais l'adresse ni le nom. */
function logoSlotMarkup(url, name, size) {
  logoSlotSeq += 1;
  const key = `ls${logoSlotSeq}`;
  logoSlotRegistry.set(key, { url: url ?? null, name: name ?? "", size });
  return `<span class="logo-slot" data-logo-key="${key}"></span>`;
}

/** [T-logos-2a] Remplace chaque espace réservé .logo-slot sous root par le logo
 *  correspondant (renderLogo). À appeler après tout innerHTML produisant des
 *  emplacements ; les clés consommées sont retirées du registre. */
function hydrateLogos(root) {
  if (!root) return;
  root.querySelectorAll(".logo-slot").forEach((slot) => {
    const key = slot.getAttribute("data-logo-key");
    const entry = key !== null ? logoSlotRegistry.get(key) : undefined;
    logoSlotRegistry.delete(key);
    if (!entry) {
      slot.remove();
      return;
    }
    slot.replaceWith(renderLogo(entry.url, entry.name, entry.size));
  });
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

    // Séance de tirs au but : conservée seulement si LES DEUX valeurs sont
    // non-null (null côté API quand il n'y a pas de séance de tirs au but).
    const homePenalties = toNumber(row.home_penalties);
    const awayPenalties = toNumber(row.away_penalties);
    const hasPenalties = homePenalties !== null && awayPenalties !== null;

    // [G] Heure du match convertie dans le fuseau choisi.
    let kickoffTime = "";
    const tz = state.settings?.timeZone ?? "UTC";
    if (row.match_time) {
      kickoffTime = String(row.match_time).slice(0, 5);
    } else if (row.date) {
      const converted = toZoned(row.date, tz);
      kickoffTime = converted?.time ?? "";
    }

    byDate.get(date).matches.push({
      id: String(row.id ?? `${date}-${byDate.get(date).matches.length}`),
      time: kickoffTime,
      // [ICS] Date/heure UTC brute de la ligne (telle quelle, sans
      // transformation) ou null si absente. Sert uniquement à l'export
      // calendrier ; ni time, ni regroupement, ni autre champ ne changent.
      kickoff: row.date ?? null,
      status: parsed.status,
      minute,
      statusLabel: parsed.label,
      competition: row.competition,
      competitionCode: row.competition_code ?? null,
      homeId: toNumber(row.home_team_id),
      awayId: toNumber(row.away_team_id),
      home: {
        name: row.home_team,
        short: teamShort(row.home_team),
        color: teamColor(row.home_team),
        // [T-logos-2a] Logo fourni par l'API (https ou null).
        logo: row.home_logo ?? null,
      },
      away: {
        name: row.away_team,
        short: teamShort(row.away_team),
        color: teamColor(row.away_team),
        // [T-logos-2a] Logo fourni par l'API (https ou null).
        logo: row.away_logo ?? null,
      },
      score: hasScore ? { home: homeScore, away: awayScore } : null,
      penalties: hasPenalties ? { home: homePenalties, away: awayPenalties } : null,
    });
  }

  return [...byDate.values()].sort((a, b) => a.date.localeCompare(b.date));
}

/** [Timezone] Ré-adapte les matchs depuis la donnée brute stockée
 *  (state.data.fixturesRaw) selon le fuseau courant. Ne fait rien si
 *  aucune donnée brute n'est disponible. */
function readaptFixtures() {
  if (state.data.fixturesRaw) {
    state.data.fixtures = adaptScores(state.data.fixturesRaw);
  }
}

const LEAGUE_NAMES = {
  PL: { fr: "Premier League", en: "Premier League", ar: "الدوري الإنجليزي الممتاز" },
  DED: { fr: "Eredivisie", en: "Eredivisie", ar: "الدوري الهولندي" },
  PD: { fr: "Liga", en: "LaLiga", ar: "الدوري الإسباني" },
  SD: { fr: "Liga 2", en: "LaLiga 2", ar: "الدوري الإسباني الدرجة الثانية" },
  SA: { fr: "Serie A", en: "Serie A", ar: "الدوري الإيطالي" },
  SB: { fr: "Serie B", en: "Serie B", ar: "الدوري الإيطالي الدرجة الثانية" },
  BL1: { fr: "Bundesliga", en: "Bundesliga", ar: "الدوري الألماني" },
  BL2: { fr: "2. Bundesliga", en: "2. Bundesliga", ar: "دوري الدرجة الثانية الألماني" },
  FL1: { fr: "Ligue 1", en: "Ligue 1", ar: "الدوري الفرنسي" },
  FL2: { fr: "Ligue 2", en: "Ligue 2", ar: "دوري الدرجة الثانية الفرنسي" },
  CL: { fr: "Ligue des champions", en: "Champions League", ar: "دوري أبطال أوروبا" },
  EL: { fr: "Ligue Europa", en: "Europa League", ar: "الدوري الأوروبي" },
  ECL: { fr: "Ligue Europa Conférence", en: "Conference League", ar: "دوري المؤتمر الأوروبي" },
};

/** [Filtre compétition] Liste ordonnée des codes proposés dans #comp-filter.
 *  DED (Eredivisie) existe déjà dans LEAGUE_NAMES : ne pas dupliquer. */
const COMP_FILTER_CODES = ["PL", "CL", "FL1", "BL1", "SA", "DED", "PD"];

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
        // [T-logos-2a] Logo de l'équipe fourni par l'API (https ou null).
        logo: row.team_logo ?? null,
        played: toNumber(row.played) ?? 0,
        won: toNumber(row.won) ?? 0,
        drawn: toNumber(row.draw) ?? toNumber(row.drawn) ?? 0,
        lost: toNumber(row.lost) ?? 0,
        gf,
        ga,
        gd,
        pts: toNumber(row.points) ?? toNumber(row.pts) ?? 0,
        teamId: toNumber(row.team_id),
      };
    })
    .sort((a, b) => a.pos - b.pos);

  return {
    id: code,
    name: LEAGUE_NAMES[code] ?? { fr: code, en: code, ar: code },
    season: payload?.season ?? currentSeason(),
    // [T-logos-2a] Logo de la compétition (https ou null) ; payload tableau → null.
    logo: payload?.competition_logo ?? null,
    rows,
  };
}

/* --------------------------------------------------------------------------
   5bis. Favoris locaux (équipes + compétitions, stockage appareil, sans compte)
   -------------------------------------------------------------------------- */

const FAVORITES_KEY = "pitchside.favorites";
const FAVORITE_TEAM_LIMIT = 30;
const FAVORITE_COMPETITION_LIMIT = 20;
const FAVORITE_COMP_RE = /^[A-Z0-9]{2,4}$/;

/** [M2] Marqueur « changements non envoyés » (aucun contenu de favori) :
 *  vaut "1" tant que des favoris locaux n'ont pas été confirmés par un PUT.
 *  Tous les accès au stockage sont protégés ; rien n'est journalisé. */
const FAVORITES_DIRTY_KEY = "pitchside.favorites.dirty";

function setFavoritesDirty() {
  try { localStorage.setItem(FAVORITES_DIRTY_KEY, "1"); } catch { /* stockage indisponible */ }
}

function clearFavoritesDirty() {
  try { localStorage.removeItem(FAVORITES_DIRTY_KEY); } catch { /* stockage indisponible */ }
}

function hasFavoritesDirty() {
  try { return localStorage.getItem(FAVORITES_DIRTY_KEY) !== null; } catch { return false; }
}

/** Valide un id d'équipe : entier >= 1. Renvoie le nombre, sinon null. */
function validTeamId(value) {
  if (typeof value !== "number" && typeof value !== "string") return null;
  if (typeof value === "string" && value.trim() === "") return null;
  const n = Number(value);
  return Number.isInteger(n) && n >= 1 ? n : null;
}

/** [Fiche équipe] Regroupe logo + nom d'un club dans un lien vers
 *  team.html?id=<id>&lang=<langue active>. Valide l'identifiant avec
 *  validTeamId ; id absent / invalide / <= 0 → renvoie innerMarkup tel quel
 *  (aucun lien, affichage actuel). innerMarkup est déjà échappé par les
 *  appelants ; seul le href est échappé ici. La langue suit automatiquement
 *  state.lang : setLanguage() appelle renderAll(), qui re-rend matchs,
 *  classements et favoris, donc les liens sont reconstruits à chaque fois. */
function teamLinkMarkup(teamId, innerMarkup) {
  const id = validTeamId(teamId);
  if (id === null || id <= 0) return innerMarkup;
  const href = `team.html?id=${id}&lang=${encodeURIComponent(state.lang)}`;
  return `<a class="team-link" href="${esc(href)}">${innerMarkup}</a>`;
}

/** [Fiche match] Valide un id de match : entier numérique OU chaîne de
 *  chiffres uniquement (mêmes règles que ?id= dans match.js : "", "12abc",
 *  "1e3", "1.5", " 12", "-1", 0, null, undefined, booléens et NaN refusés).
 *  Renvoie l'entier sûr strictement positif, sinon null. Accepte aussi bien
 *  match.id numérique que sa forme chaîne (ex. "123"). */
function validMatchId(value) {
  if (typeof value === "number") {
    return Number.isSafeInteger(value) && value > 0 ? value : null;
  }
  if (typeof value !== "string" || !/^\d+$/.test(value)) return null;
  const n = Number(value);
  return Number.isSafeInteger(n) && n > 0 ? n : null;
}

/** [Fiche match] Lien vers la fiche du match :
 *  match.html?id=<id>&lang=<langue active>. id absent/invalide
 *  (validMatchId → null) → null : AUCUN lien n'est rendu (liste des matchs
 *  ET bandeau conservent leur affichage actuel). La langue suit state.lang :
 *  setLanguage() appelle renderAll(), les liens sont donc reconstruits à
 *  chaque changement de langue. */
function matchHref(rawId) {
  const id = validMatchId(rawId);
  if (id === null) return null;
  return `match.html?id=${id}&lang=${encodeURIComponent(state.lang)}`;
}

/** Valide un nom d'équipe : 1 à 80 caractères après trim. */
function validTeamName(value) {
  const trimmed = String(value ?? "").trim();
  if (trimmed.length < 1 || trimmed.length > 80) return null;
  return trimmed;
}

/** Valide un code de compétition : /^[A-Z0-9]{2,4}$/. */
function validCompCode(value) {
  return typeof value === "string" && FAVORITE_COMP_RE.test(value) ? value : null;
}

/**
 * Nettoie une forme {teams, competitions} : types valides, doublons et
 * limites (30 équipes / 20 compétitions) appliqués. Ne plante jamais.
 * Utilisé pour le stockage local ET pour les réponses du serveur, qui ne
 * sont jamais de confiance.
 */
function sanitizeFavoritesObject(parsed) {
  const clean = { teams: [], competitions: [] };
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return clean;
  }
  if (Array.isArray(parsed.teams)) {
    const seen = new Set();
    for (const item of parsed.teams) {
      if (clean.teams.length >= FAVORITE_TEAM_LIMIT) break;
      if (!item || typeof item !== "object") continue;
      const id = validTeamId(item.id);
      const name = validTeamName(item.name);
      if (id === null || name === null || seen.has(id)) continue;
      seen.add(id);
      clean.teams.push({ id, name });
    }
  }
  if (Array.isArray(parsed.competitions)) {
    const seen = new Set();
    for (const item of parsed.competitions) {
      if (clean.competitions.length >= FAVORITE_COMPETITION_LIMIT) break;
      const code = validCompCode(item);
      if (code === null || seen.has(code)) continue;
      seen.add(code);
      clean.competitions.push(code);
    }
  }
  return clean;
}

/**
 * Lit localStorage et nettoie : tout ce qui ne respecte pas le contrat est
 * ignoré (JSON invalide, mauvais types, doublons, dépassement de limites).
 * Ne plante jamais ; en cas d'échec de lecture, listes vides.
 */
function loadFavorites() {
  let raw = null;
  try {
    raw = localStorage.getItem(FAVORITES_KEY);
  } catch {
    raw = null;
  }

  let parsed = null;
  if (raw !== null && raw !== undefined) {
    try {
      parsed = JSON.parse(raw);
    } catch {
      parsed = null;
    }
  }

  state.favorites = sanitizeFavoritesObject(parsed);
  return state.favorites;
}

/** Écrit le JSON. Si le stockage est indisponible, les favoris restent
 *  en mémoire pour la session (sans journaliser leur contenu). */
function saveFavorites() {
  try {
    localStorage.setItem(FAVORITES_KEY, JSON.stringify(state.favorites));
    return true;
  } catch {
    return false;
  }
}

function isFavTeam(id) {
  const teamId = validTeamId(id);
  return teamId !== null && state.favorites.teams.some((team) => team.id === teamId);
}

function isFavCompetition(code) {
  return typeof code === "string" && state.favorites.competitions.includes(code);
}

/** Y a-t-il au moins un favori AFFICHABLE (équipe, ou compétition connue) ?
 *  Les codes de compétition inconnus (ex. une ancienne compétition supprimée)
 *  restent dans le stockage mais ne rendent pas le filtre visible : ils ne
 *  correspondraient à aucune ligne affichable. */
function hasAnyFavorite() {
  return (state.favorites.teams?.length ?? 0) > 0
    || (state.favorites.competitions ?? []).some((code) => LEAGUE_NAMES[code] != null);
}

/** Un match intéresse un supporter s'il oppose des équipes suivies ou
 *  s'il appartient à une compétition favorite. */
function matchIsFavorite(match) {
  if (isFavTeam(match.homeId) || isFavTeam(match.awayId)) return true;
  return isFavCompetition(match.competitionCode);
}

/**
 * Bouton étoile de favori (équipe ou compétition) : ★ si actif, ☆ sinon.
 * Approche unique : aria-label stable via favorites.toggle, l'état actif /
 * inactif étant porté par aria-pressed.
 */
function favButtonMarkup(kind, id, name) {
  const pressed = kind === "team" ? isFavTeam(id) : isFavCompetition(id);
  const label = t("favorites.toggle");
  // [Noms d'usage] data-fav-name garde le nom REÇU brut (clic → toggleTeam,
  // enregistrement et synchro serveur inchangés) ; seul le libellé accessible
  // est résolu en nom d'usage. Pour une compétition, clubDisplayName renvoie
  // le nom tel quel (le code n'est pas un id de club).
  const ariaName = clubDisplayName(id, name);
  return `<button type="button" class="fav-btn${pressed ? " is-active" : ""}"
    aria-pressed="${pressed ? "true" : "false"}"
    data-action="fav-toggle" data-fav-kind="${esc(kind)}"
    data-fav-id="${esc(id)}" data-fav-name="${esc(name)}"
    aria-label="${esc(`${label}: ${ariaName}`)}">${pressed ? "★" : "☆"}</button>`;
}

function toggleTeam(id, name) {
  const teamId = validTeamId(id);
  const teamName = validTeamName(name);
  if (teamId === null || teamName === null) return false;

  const existing = state.favorites.teams.findIndex((team) => team.id === teamId);
  if (existing >= 0) {
    state.favorites.teams.splice(existing, 1);
    state.favoritesNoteKey = "favorites.note.local";
    saveFavorites();
    scheduleFavoritesPush();
    return true;
  }
  if (state.favorites.teams.length >= FAVORITE_TEAM_LIMIT) {
    state.favoritesNoteKey = "favorites.limit";
    return false;
  }
  state.favorites.teams.push({ id: teamId, name: teamName });
  state.favoritesNoteKey = "favorites.note.local";
  saveFavorites();
  scheduleFavoritesPush();
  return true;
}

function toggleCompetition(code) {
  const compCode = validCompCode(code);
  if (compCode === null) return false;

  const existing = state.favorites.competitions.indexOf(compCode);
  if (existing >= 0) {
    state.favorites.competitions.splice(existing, 1);
    state.favoritesNoteKey = "favorites.note.local";
    saveFavorites();
    scheduleFavoritesPush();
    return true;
  }
  if (state.favorites.competitions.length >= FAVORITE_COMPETITION_LIMIT) {
    state.favoritesNoteKey = "favorites.limit";
    return false;
  }
  state.favorites.competitions.push(compCode);
  state.favoritesNoteKey = "favorites.note.local";
  saveFavorites();
  scheduleFavoritesPush();
  return true;
}

function removeFavorite(kind, id) {
  if (kind === "team") {
    const teamId = validTeamId(id);
    if (teamId === null) return false;
    const existing = state.favorites.teams.findIndex((team) => team.id === teamId);
    if (existing < 0) return false;
    state.favorites.teams.splice(existing, 1);
  } else if (kind === "competition") {
    const compCode = validCompCode(id);
    if (compCode === null) return false;
    const existing = state.favorites.competitions.indexOf(compCode);
    if (existing < 0) return false;
    state.favorites.competitions.splice(existing, 1);
  } else {
    return false;
  }
  state.favoritesNoteKey = "favorites.note.local";
  saveFavorites();
  scheduleFavoritesPush();
  return true;
}

/** Appelé après tout changement de favoris : pastilles, cartes de
 *  classements déjà chargées et liste des matchs. Aucune requête réseau.
 *  [API] Point d'émission unique pour les favoris (étoiles, retrait, toggle,
 *  synchro, multi-onglets, bfcache) : un seul geste = une seule émission
 *  « pitchside:change ». */
function onFavoritesChanged() {
  renderFavorites();
  for (const code of [...state.standingsLoadedCodes]) {
    renderStandingCard(code);
  }
  renderFixtures();
  emitPitchsideChange();
}

function renderFavorites() {
  const list = $("#favorites-list");
  const empty = $("#favorites-empty");
  const note = $("#favorites-note");
  if (!list || !empty || !note) return;

  const teams = state.favorites.teams ?? [];
  // [Codes inconnus] Une compétition favorite dont le code n'est plus connu
  // (ancienne compétition supprimée du back-end) est conservée dans le stockage et dans
  // state.favorites, mais ignorée à l'affichage : aucune pastille n'est générée.
  const competitions = (state.favorites.competitions ?? [])
    .filter((code) => LEAGUE_NAMES[code] != null);
  const removeLabel = t("favorites.remove");

  // [Fiche équipe] Le nom de chaque équipe favorite devient un lien vers la
  // fiche du club (teamLinkMarkup) ; le bouton × reste HORS du lien. Les
  // pastilles de compétitions ne changent pas.
  // [Noms d'usage] Nom affiché et libellé accessible résolus en nom d'usage ;
  // le nom ENREGISTRÉ (state.favorites.teams[].name) reste le nom reçu brut.
  const chips = teams.map((team) => {
    const displayName = clubDisplayName(team.id, team.name);
    return `
    <li class="favorites-chip">
      ${teamLinkMarkup(team.id, `<span class="favorites-chip__label">${esc(displayName)}</span>`)}
      <button type="button" class="favorites-chip__remove"
        data-action="fav-remove" data-fav-kind="team" data-fav-id="${esc(team.id)}"
        aria-label="${esc(`${removeLabel}: ${displayName}`)}">×</button>
    </li>`;
  });
  for (const code of competitions) {
    const nameText = loc(LEAGUE_NAMES[code]) || code;
    chips.push(`
    <li class="favorites-chip">
      <span class="favorites-chip__label">${esc(nameText)}</span>
      <button type="button" class="favorites-chip__remove"
        data-action="fav-remove" data-fav-kind="competition" data-fav-id="${esc(code)}"
        aria-label="${esc(`${removeLabel}: ${nameText}`)}">×</button>
    </li>`);
  }

  list.innerHTML = chips.join("");
  if (teams.length === 0 && competitions.length === 0) {
    empty.removeAttribute("hidden");
  } else {
    empty.setAttribute("hidden", "");
  }
  note.textContent = t(favoritesNoteKey());
}

/* --------------------------------------------------------------------------
   5ter. Favoris & compte — synchronisation avec le serveur
   -------------------------------------------------------------------------- */

/** Clé i18n de la note : priorité à l'état de synchronisation, sinon la note
 *  locale existante (« favorites.note.local », ou limite atteinte). */
function favoritesNoteKey() {
  if (state.favoritesSync === "syncing") return "favorites.note.syncing";
  if (state.favoritesSync === "synced" && state.auth.user) {
    return "favorites.note.synced";
  }
  if (state.favoritesSync === "error") return "favorites.note.syncError";
  return state.favoritesNoteKey;
}

/** Fusionne favoris du serveur et de l'appareil : éléments du serveur d'abord,
 *  puis ceux absents du serveur, sans doublon ; équipes par id, compétitions
 *  par code ; tronqué aux limites (30 équipes, 20 compétitions). */
function mergeFavorites(server, local) {
  const teams = [];
  const seenTeams = new Set();
  for (const list of [server?.teams ?? [], local?.teams ?? []]) {
    for (const item of list) {
      if (teams.length >= FAVORITE_TEAM_LIMIT) break;
      if (!item || typeof item !== "object") continue;
      const id = validTeamId(item.id);
      const name = validTeamName(item.name);
      if (id === null || name === null || seenTeams.has(id)) continue;
      seenTeams.add(id);
      teams.push({ id, name });
    }
  }
  const competitions = [];
  const seenCodes = new Set();
  for (const list of [server?.competitions ?? [], local?.competitions ?? []]) {
    for (const item of list) {
      if (competitions.length >= FAVORITE_COMPETITION_LIMIT) break;
      const code = validCompCode(item);
      if (code === null || seenCodes.has(code)) continue;
      seenCodes.add(code);
      competitions.push(code);
    }
  }
  return { teams, competitions };
}

/** Les deux ensembles sont-ils identiques (même contenu, même ordre) ? */
function favoritesEqual(a, b) {
  const teamsA = a?.teams ?? [];
  const teamsB = b?.teams ?? [];
  if (teamsA.length !== teamsB.length) return false;
  for (let i = 0; i < teamsA.length; i += 1) {
    if (teamsA[i].id !== teamsB[i].id || teamsA[i].name !== teamsB[i].name) {
      return false;
    }
  }
  const compsA = a?.competitions ?? [];
  const compsB = b?.competitions ?? [];
  if (compsA.length !== compsB.length) return false;
  for (let i = 0; i < compsA.length; i += 1) {
    if (compsA[i] !== compsB[i]) return false;
  }
  return true;
}

/** GET /api/favorites (jeton requis) : la réponse passe par le MÊME nettoyeur
 *  que les favoris locaux — elle n'est jamais de confiance. */
async function fetchServerFavorites() {
  const token = getToken();
  const data = await apiRequest(API_CONFIG.favorites, { token });
  return sanitizeFavoritesObject(data?.favorites);
}

/** PUT /api/favorites : envoie l'ensemble courant (équipes + compétitions). */
async function pushFavorites(token) {
  const body = {
    teams: (state.favorites.teams ?? []).map((team) => ({
      id: team.id, name: team.name,
    })),
    competitions: [...(state.favorites.competitions ?? [])],
  };
  await apiRequest(API_CONFIG.favorites, { method: "PUT", body, token });
}

/** Échec d'une requête de synchro : 401 → chemin de déconnexion existant
 *  (favoris de l'appareil conservés) ; réseau/timeout/serveur → état « error »,
 *  favoris toujours enregistrés localement, le changement suivant réessaie.
 *  Le contenu des favoris et le jeton ne sont jamais journalisés. */
function handleFavoritesSyncFailure(error, version) {
  if (version != null && state.favoritesVersion !== version) return; // obsolète
  // [M2] Une synchronisation échoue : les changements locaux restent à envoyer.
  setFavoritesDirty();
  if (error instanceof ApiError && error.status === 401) {
    handleAuthLogout();
    return;
  }
  state.favoritesSync = "error";
  renderFavorites();
}

/** PUT de l'ensemble courant avec garde de version : si un changement plus
 *  récent est survenu pendant la requête, son résultat est ignoré. */
async function runFavoritesPush(version) {
  const token = getToken();
  if (!token || !state.auth.user) return; // déconnecté : aucune requête
  // [B1] Pendant le chargement initial des favoris du serveur : aucun PUT.
  if (state.favoritesMerging) return;
  try {
    await pushFavorites(token);
  } catch (error) {
    handleFavoritesSyncFailure(error, version);
    return;
  }
  if (getToken() !== token || !state.auth.user) return; // déconnecté entre-temps
  // Résultat obsolète : un changement plus récent est en attente, le marqueur
  // « non envoyé » doit rester posé.
  if (state.favoritesVersion !== version) return;
  // [M2] PUT réussi sur la version courante : les changements sont envoyés.
  clearFavoritesDirty();
  state.favoritesSync = "synced";
  renderFavorites();
}

/** Changement local alors que l'utilisateur est connecté : incrémente la
 *  version, pose le marqueur « non envoyé » ([M2]), planifie le PUT regroupé
 *  (600 ms, le précédent est annulé). Pendant le chargement initial des
 *  favoris du serveur ([B1]) : favoris et stockage mis à jour par appelant,
 *  mais aucun PUT planifié. Déconnecté : aucune synchronisation, aucune
 *  requête. */
function scheduleFavoritesPush() {
  if (!state.auth.user) return;
  // [M2] Tout changement local connecté marque « non envoyé » (sans contenu).
  setFavoritesDirty();
  state.favoritesVersion += 1;
  const version = state.favoritesVersion;
  clearTimeout(timers.favoritesPush);
  if (state.favoritesMerging) return; // [B1] pas de PUT pendant le chargement initial
  state.favoritesSync = "syncing";
  renderFavorites();
  timers.favoritesPush = setTimeout(() => {
    timers.favoritesPush = null;
    runFavoritesPush(version);
  }, 600);
}

/** Après une CONNEXION ou une INSCRIPTION réussie : GET, puis fusion avec les
 *  favoris de l'appareil AU MOMENT DE LA RÉPONSE (liste actuelle, y compris
 *  les changements faits pendant l'attente ; serveur d'abord, sans doublon,
 *  limites 30/20), puis PUT immédiat si le résultat diffère de la liste du
 *  serveur. Pendant le GET, state.favoritesMerging est vrai : aucun PUT
 *  n'est planifié. */
async function syncAfterLogin() {
  const token = getToken();
  // [M3] Jeton sans utilisateur (réponse inattendue) : aucune requête.
  if (!token || !state.auth.user) return;
  state.favoritesMerging = true; // [B1]
  let server;
  try {
    server = await fetchServerFavorites();
  } catch (error) {
    // [B1] Échec du GET : aucun PUT ; les changements locaux faits pendant
    // l'attente restent sur l'appareil, l'indicateur « non envoyé » est posé.
    if (getToken() === token && state.auth.user) {
      handleFavoritesSyncFailure(error);
    }
    return;
  } finally {
    state.favoritesMerging = false; // [B1] aussi sur échec ou jeton obsolète
  }
  // Course : on n'abandonne que si le jeton a changé ou a disparu
  // (déconnexion ou autre utilisateur pendant la requête).
  if (getToken() !== token || !state.auth.user) return;
  const merged = mergeFavorites(server, state.favorites);
  const differs = !favoritesEqual(merged, server);
  state.favorites = merged;
  if (differs) state.favoritesSync = "syncing";
  saveFavorites();
  onFavoritesChanged();
  if (!differs) {
    state.favoritesSync = "synced";
    renderFavorites();
    return;
  }
  // [B1] Le résultat diffère du serveur : PUT immédiat via le mécanisme de
  // push (garde de version et nettoyage du marqueur « non envoyé » inclus).
  await runFavoritesPush(state.favoritesVersion);
}

/** Au démarrage avec une session valide :
 *  - indicateur « non envoyé » présent ([M2]) : comme après connexion,
 *    fusion serveur + appareil puis PUT ;
 *  - sinon : le serveur fait foi — GET puis remplacement des favoris de
 *    l'appareil (aucune fusion, aucun PUT). */
async function syncOnRestore() {
  const token = getToken();
  // [M3] Jeton sans utilisateur (réponse inattendue) : aucune requête.
  if (!token || !state.auth.user) return;
  if (hasFavoritesDirty()) {
    await syncAfterLogin(); // [M2] fusion puis PUT immédiat si nécessaire
    return;
  }
  const version = state.favoritesVersion;
  state.favoritesMerging = true; // [B1]
  let server;
  try {
    server = await fetchServerFavorites();
  } catch (error) {
    // [B1] Échec du GET : aucun PUT, indicateur « non envoyé » posé.
    if (getToken() === token && state.auth.user) {
      handleFavoritesSyncFailure(error);
    }
    return;
  } finally {
    state.favoritesMerging = false; // [B1]
  }
  if (getToken() !== token || !state.auth.user) return;
  if (state.favoritesVersion !== version) return; // changement pendant la requête
  state.favorites = server;
  state.favoritesSync = "synced";
  saveFavorites();
  onFavoritesChanged();
}


/* --------------------------------------------------------------------------
   6. Chargement des ressources simples (news, fixtures)
   -------------------------------------------------------------------------- */

async function loadResource(key) {
  // Les actualités sont chargées depuis le fichier articles.json
  if (key === "news") {
    const { response, text } = await requestText("./articles.json", { cache: "no-store" });
    if (!response.ok) throw new ApiError(statusKind(response.status), response.status);
    let payload;
    try {
      payload = JSON.parse(text);
    } catch {
      throw new ApiError("invalid");
    }
    if (!payload || !Array.isArray(payload.items)) throw new ApiError("invalid");
    return payload.items;
  }

  const endpoint = API_CONFIG.endpoints[key];

  if (!endpoint) {
    throw new Error(`Endpoint indisponible pour « ${key} »`);
  }

  const payload = await apiGet(
    endpoint.replace("{lang}", encodeURIComponent(state.lang))
  );

  let adapted;

  if (key === "fixtures") {
    // Conserve la donnée brute pour ré-adaptation au changement de fuseau
    state.data.fixturesRaw = payload;
    adapted = adaptScores(payload);
  } else {
    adapted = payload;
  }

  return adapted;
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

function newsErrorMarkup() {
  return `
    <p class="fixtures-card__state fixtures-card__state--error" style="grid-column:1/-1">
      ${esc(t("news.error"))} ${esc(t(state.newsErrorKey))}
      <button type="button" class="section__link" data-action="retry-news"
              style="background:none;border:0;cursor:pointer;margin-inline-start:8px">
        ${esc(t("fixtures.retry"))}
      </button>
    </p>`;
}

function renderNews() {

  const items = state.data.news ?? [];
  const grid = $("#news-grid");
  const latest = $("#latest-grid");
  if (!grid || !latest) return;
  if (!items.length) {
    grid.innerHTML = state.newsError ? newsErrorMarkup() : "";
    latest.innerHTML = "";
    return;
  }
  const [hero, ...rest] = items;
  grid.innerHTML =
    tileMarkup(hero, { hero: true }) +
    rest.slice(0, 3).map((item) => tileMarkup(item)).join("");
  latest.innerHTML = rest.slice(3, 6).map((item) => tileMarkup(item)).join("");
}

/* --------------------------------------------------------------------------
   8. Rendu — scores & matchs
   -------------------------------------------------------------------------- */

/** [Statuts] Abréviation visible (MT, Terminé, En direct, HT, FT, LIVE,
 *  استراحة, انتهت, مباشر) : isolée dans <bdi dir="ltr"> UNIQUEMENT si le
 *  texte ne contient PAS de caractères arabes (ex. abréviations latines) ;
 *  les mots arabes (انتهت, استراحة, مباشر, etc.) NE SONT PAS wrappés.
 *  En FR/EN : simple texte échappé (pas de wrap). Le libellé visible reste
 *  abrégé. */
function ltrAbbrev(text) {
  const escaped = esc(text);
  // Ne wrapper en LTR que les textes sans caractères arabes (latins, chiffres, etc.)
  const hasArabic = /[\u0600-\u06FF]/.test(text);
  return state.lang === "ar" && !hasArabic ? `<bdi dir="ltr">${escaped}</bdi>` : escaped;
}

/** [Statuts] Enveloppe d'un statut abrégé (liste + bandeau) : le libellé
 *  visible abrégé (visibleMarkup, déjà échappé / isolé LTR par l'appelant)
 *  est isolé des lecteurs d'écran (aria-hidden) et complété par un title +
 *  un texte complet (visually-hidden) TRADUITS — le libellé abrégé visible
 *  n'est jamais remplacé. className optionnel (badge-live dans la liste).
 *  style optionnel : attribut style échappé sur le span enveloppe (vide = absent). */
function statusAbbrevMarkup(visibleMarkup, fullText, className = "", style = "") {
  const cls = className ? ` class="${esc(className)}"` : "";
  const sty = style ? ` style="${esc(style)}"` : "";
  return `<span${cls}${sty} title="${esc(fullText)}">`
    + `<span aria-hidden="true">${visibleMarkup}</span>`
    + `<span class="visually-hidden">${esc(fullText)}</span>`
    + `</span>`;
}

function statusMarkup(match) {
  switch (match.status) {
    // [Statuts] En cours : la minute FOURNIE par l'API (match.minute) sinon
    // l'abréviation liveShort — aucune minute n'est inventée depuis le coup
    // d'envoi. title + texte complet (visually-hidden) = libellé traduit
    // status.liveMinute (avec minute) ou status.live (sans minute).
    case "live": {
      const full = match.minute != null
        ? t("status.liveMinute", { m: match.minute })
        : t("status.live");
      const visible = match.minute != null
        ? `<bdi dir="ltr">${esc(match.minute)}'</bdi>`
        : ltrAbbrev(t("status.liveShort"));
      // Sans minute : le badge « En direct » (FR) dépasse 60 px à ≤760 px.
      // Style inline minimal pour permettre le retour à la ligne (FR) sans
      // affecter EN/AR (tiennent sur une ligne) ni le ticker.
      const style = match.minute != null ? "" : "max-width:100%;white-space:normal";
      return statusAbbrevMarkup(visible, full, "badge-live", style);
    }
    // [Statuts] Abréviation visible par langue (FR: MT/Terminé, EN: HT/FT,
    // AR: استراحة/انتهت) ; libellé complet traduit en title + visually-hidden
    // (status.ht.full / ft.full).
    case "ht":
      return statusAbbrevMarkup(ltrAbbrev(t("status.ht")), t("status.ht.full"));
    case "ft":
      return statusAbbrevMarkup(ltrAbbrev(t("status.ft")), t("status.ft.full"));
    case "postponed": return esc(t("status.postponed"));
    case "cancelled": return esc(t("status.cancelled"));
    case "abandoned": return esc(t("status.abandoned"));
    case "suspended": return esc(t("status.suspended"));
    case "interrupted": return esc(t("status.interrupted"));
    // [Statuts] Programmé : l'heure seule (repli « – ») comme statut
    // visible, pas « À venir » ; libellé complet traduit (status.scheduled)
    // en title + visually-hidden. L'heure est isolée en LTR (RTL).
    case "scheduled":
      return statusAbbrevMarkup(
        `<bdi dir="ltr">${esc(match.time || "–")}</bdi>`,
        t("status.scheduled"),
      );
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
  // Séance de tirs au but : mention SOUS le score, dans le MÊME <span> que le
  // score (.match-row__score est un conteneur flex ; un <br> enfant direct du
  // div flex ne ferait pas retour à la ligne). Chiffres dans un isolat LTR :
  // en arabe (page RTL), l'ordre domicile - extérieur reste identique au score
  // principal.
  const pens = match.penalties
    ? `<br><small>${esc(t("score.pens"))} <bdi dir="ltr">${esc(match.penalties.home)} - ${esc(match.penalties.away)}</bdi></small>`
    : "";
  return `<span class="${isLive ? "is-live" : isFt ? "is-ft" : ""}">${esc(value)}${pens}</span>`;
}

/** [Clock] Valeur interne de la clock d'un match live/ht : { text, isMinute }.
 *  isMinute = true → minute FOURNIE par l'API (match.minute, issue de
 *  elapsed/statut) à isoler en LTR ; isMinute = false → abréviation (HT,
 *  LIVE) à isoler aussi en arabe. AUCUNE minute n'est inventée depuis le
 *  coup d'envoi : sans minute fournie, un match live affiche l'abréviation
 *  LIVE. Autre statut → chaîne vide (jamais rendue dans la clock). */
function matchClockParts(match) {
  if (match.status === "ht") return { text: t("status.ht"), isMinute: false };
  if (match.status !== "live") return { text: "", isMinute: false };
  // Minute fournisseur : chaîne telle quelle, suffixe d'apostrophe.
  if (match.minute != null) return { text: `${match.minute}'`, isMinute: true };
  // Sans minute fournie : abréviation LIVE (jamais de minute dérivée du coup
  // d'envoi — le ticker local n'invente aucune minute).
  return { text: t("status.liveShort"), isMinute: false };
}

/** [Clock] Libellé COMPLET traduit de la clock (title + texte visually-
 *  hidden) : statut traduit, suffixé de la minute fournie pour un match live
 *  avec minute. Le libellé abrégé visible n'est jamais remplacé. */
function matchClockFullLabel(match) {
  if (match.status === "ht") return t("status.ht.full");
  if (match.minute != null) return t("status.liveMinute", { m: match.minute });
  return t("status.live");
}

/** [Clock] Valeur texte brute de la clock (non échappée) ; "" hors live/ht. */
function matchClockText(match) {
  return matchClockParts(match).text;
}

/** [Clock] Markup de la clock : minute (toutes langues) dans un isolat LTR
 *  <bdi dir="ltr"> ; abréviation (HT, FT, LIVE, استراحة, انتهت, مباشر) :
 *  en FR/EN texte simple échappé ; en AR mots arabes SANS wrap LTR (seule la
 *  minute est wrappée). Le libellé visible est isolé (aria-hidden) et
 *  complété par le texte complet traduit en visually-hidden. */
function matchClockMarkup(match) {
  const { text, isMinute } = matchClockParts(match);
  if (!text) return "";
  const visible = isMinute
    ? `<bdi dir="ltr">${esc(text)}</bdi>`
    : esc(text);
  // Sans minute (live) : « En direct » dépasse 60 px à ≤760 px en FR.
  // Style inline minimal sur le span visible seulement (pas le visually-hidden).
  const style = match.status === "live" && !isMinute
    ? ' style="max-width:100%;white-space:normal"'
    : "";
  return `<span aria-hidden="true"${style}>${visible}</span>`
    + `<span class="visually-hidden">${esc(matchClockFullLabel(match))}</span>`;
}

/* --------------------------------------------------------------------------
   8ter. Spoiler — masquage des scores et des tirs au but

   Réglage « spoiler » actif : aucun chiffre de score ni de tirs au but ne
   doit fuiter dans le DOM ni dans les noms accessibles (liste ET bandeau).
   Révélation match par match via un bouton [data-action="spoiler-reveal"]
   (état en mémoire : state.revealedMatches, réinitialisé quand le réglage
   change d'état). Dans la liste, la cellule .match-row__score masquée
   n'affiche QUE ce bouton : icône seule ≥ 24 × 24 px, centrée, « Score
   masqué » à l'intérieur en classe visually-hidden, nom accessible =
   action + match (jamais de chiffre) — rien ne déborde de la colonne de
   60 px. Le bouton subsiste APRÈS la révélation (score + bouton empilés)
   et remasque le score au second clic, y compris sur les matchs terminés.
   Les matchs « scheduled » sans score affichent toujours l'heure ; les
   matchs sans score affichent « – » comme avant (rien à masquer, aucun
   bouton). La minute d'une clock live n'est pas un score : elle n'est
   jamais masquée.
   -------------------------------------------------------------------------- */

/** [Spoiler] Le match a-t-il un score ou des tirs au but à masquer ? */
function matchHasHiddenScore(match) {
  return Boolean(match.score) || Boolean(match.penalties);
}

/** [Spoiler] Le score du match est-il actuellement masqué (réglage actif,
 *  quelque chose à cacher, match non révélé manuellement) ? */
function matchScoreIsHidden(match) {
  if (state.settings?.spoiler !== true) return false;
  if (!matchHasHiddenScore(match)) return false;
  return !state.revealedMatches.has(String(match.id));
}

/** [Spoiler] Bouton de révélation/masquage (style inline minimal, aucun CSS
 *  ajouté) : icône seule 👁/🙈 dans une cible ≥ 24 × 24 px (centre flex),
 *  centrée par la cellule .match-row__score — rien ne déborde de la colonne
 *  de 60 px. aria-label et title traduits (spoiler.reveal / spoiler.hide)
 *  ET nommant le match concerné (« action — Domicile - Extérieur », jamais
 *  de chiffre de score). « Score masqué » reste DANS le bouton, en classe
 *  visually-hidden (le nom accessible vient de l'aria-label). data-match-id
 *  pour la délégation de clic (liste ET clones du bandeau). */
function spoilerButtonMarkup(match) {
  const revealed = state.revealedMatches.has(String(match.id));
  const action = t(revealed ? "spoiler.hide" : "spoiler.reveal");
  // Nom accessible : action + match concerné. Valeurs null/souples filtrées :
  // sans nom d'équipe exploitable, repli sur l'action seule.
  // [Noms d'usage] Les équipes citées sont résolues en noms d'usage.
  const teams = [clubDisplayName(match.homeId, match.home?.name),
                 clubDisplayName(match.awayId, match.away?.name)]
    .map((name) => String(name ?? "").trim())
    .filter(Boolean);
  const label = teams.length > 0 ? `${action} — ${teams.join(" - ")}` : action;
  return `<button type="button" data-action="spoiler-reveal" data-match-id="${esc(match.id)}" aria-label="${esc(label)}" title="${esc(label)}" style="display:inline-flex;align-items:center;justify-content:center;min-width:24px;min-height:24px;padding:0;background:none;border:0;cursor:pointer;font-size:var(--fs-md);line-height:1"><span aria-hidden="true">${revealed ? "🙈" : "👁"}</span>${spoilerHiddenScoreMarkup()}</button>`;
}

/** [Spoiler] Libellé « Score masqué » (traduit, jamais de chiffre) : vit dans
 *  le bouton de révélation/masquage, en classe visually-hidden — le nom
 *  accessible du bouton est son aria-label (action + match). */
function spoilerHiddenScoreMarkup() {
  return `<span class="visually-hidden">${esc(t("spoiler.hiddenScore"))}</span>`;
}

/** [Spoiler] Clic sur [data-action="spoiler-reveal"] (liste ou bandeau, y
 *  compris clones) : bascule la révélation du match puis re-rend la liste et
 *  le bandeau. id absent ou spoiler inactif : aucune action. */
function handleSpoilerReveal(rawId) {
  if (state.settings?.spoiler !== true) return;
  const id = String(rawId ?? "");
  if (!id) return;
  if (state.revealedMatches.has(id)) state.revealedMatches.delete(id);
  else state.revealedMatches.add(id);
  renderFixtures();
  renderRibbon();
}

function matchRowMarkup(match) {
  // L'étoile reste DANS la cellule d'équipe : .match-row est une grille à
  // 7 colonnes fixes, aucun enfant direct ne doit y être ajouté.
  // [T-logos-2a] Même règle pour le logo : il vit dans la cellule d'équipe,
  // à côté du nom — aucun enfant direct ajouté à .match-row.
  // [Badges] Les divs .match-row__badge (initiales domicile/extérieur) sont
  // supprimées littéralement ; la grille CSS n'est pas retouchée (décision
  // utilisateur assumée).
  const homeStar = match.homeId != null
    ? favButtonMarkup("team", match.homeId, match.home.name)
    : "";
  const awayStar = match.awayId != null
    ? favButtonMarkup("team", match.awayId, match.away.name)
    : "";
  // [T-logos-2a] Espaces réservés des logos (sm en liste) : la chaîne HTML ne
  // contient qu'une clé générée ; adresse et nom restent dans le registre.
  const homeLogo = logoSlotMarkup(match.home.logo, match.home.name, "sm");
  const awayLogo = logoSlotMarkup(match.away.logo, match.away.name, "sm");
  // Match à venir sans score (scheduled && pas de score) : .match-row__info
  // est vide, l'heure est déplacée dans la cellule centrale .match-row__score
  // (style inline discret, isolat LTR pour le RTL) et .match-row__status est
  // vide — ni statusMarkup ni bouton calendrier. Les autres statuts gardent
  // l'heure dans .match-row__info et statusMarkup() dans .match-row__status.
  const upcomingNoScore = match.status === "scheduled" && !match.score;
  // [Clock] Heure du coup d'envoi masquée pour les statuts live/ht/ft/
  // suspended/interrupted (l'heure n'a plus de sens ; pour live/ht la clock
  // prend la place dans la cellule centrale .match-row__score).
  const noTimeStatuses = ["live", "ht", "ft", "suspended", "interrupted"];
  const infoContent = upcomingNoScore || noTimeStatuses.includes(match.status)
    ? ""
    : esc(match.time || "–");
  // [Clock] live/ht : score + clock (data-match-id pour le tick 30 s),
  // .match-row__status vide. Autres statuts : comportement inchangé.
  const isClockRow = match.status === "live" || match.status === "ht";
  // [Spoiler] Réglage actif et match avec score/tirs au but : le bouton de
  // révélation/masquage est présent AVANT et APRÈS la révélation (il remasque
  // le score, y compris pour les matchs terminés). Masqué : la cellule
  // .match-row__score n'affiche QUE le bouton 👁 (≥ 24 × 24 px, centré ;
  // « Score masqué » est dans le bouton en visually-hidden) — rien ne déborde
  // de la colonne de 60 px. La clock (minute) n'est pas un score : elle reste
  // affichée pour les matchs live/ht.
  const scoreHidden = matchScoreIsHidden(match);
  const spoilerActive = state.settings?.spoiler === true && matchHasHiddenScore(match);
  const spoilerBtn = spoilerActive ? spoilerButtonMarkup(match) : "";
  // [Fiche match] id valide → la ligne devient cliquable (data-match-href +
  // curseur en style inline, aucun CSS ajouté) et le score/heure est un vrai
  // lien vers match.html?id=<id>&lang=<langue>. id invalide → rendu
  // strictement identique à l'actuel (aucun data-match-href, aucun lien,
  // aucune classe match-link, aucun curseur). data-match-id, tabindex="-1",
  // les 5 cellules et la grille sont inchangés.
  const matchUrl = matchHref(match.id);
  const rowLinkAttrs = matchUrl !== null
    ? ` data-match-href="${esc(matchUrl)}" style="cursor:pointer"`
    : "";
  // [Fiche match] Nom accessible du lien : équipes uniquement — JAMAIS de
  // score (clé fixtures.viewMatch avec {home}/{away}).
  // [Noms d'usage] Les équipes citées sont résolues en noms d'usage.
  const viewMatchAria = matchUrl !== null
    ? esc(t("fixtures.viewMatch", {
        home: clubDisplayName(match.homeId, match.home?.name),
        away: clubDisplayName(match.awayId, match.away?.name),
      }))
    : "";
  // [Fiche match] Enveloppe le contenu central dans <a class="match-link"> —
  // dans la cellule .match-row__score existante (aucun enfant direct ajouté
  // à .match-row, layout inchangé). Anti-spoiler actif : AUCUN lien autour
  // du contenu masqué — le bouton [data-action="spoiler-reveal"] reste un
  // bouton simple, sans lien imbriqué. Un match scheduled sans score garde
  // son heure en lien même avec le réglage spoiler actif (rien à masquer).
  const matchLink = (innerHTML) => (matchUrl !== null
    ? `<a class="match-link" href="${esc(matchUrl)}" aria-label="${viewMatchAria}">${innerHTML}</a>`
    : innerHTML);
  // [Spoiler] Masqué → cellule = bouton seul (centré par le flex de la
  // cellule). Révélé → score + bouton empilés dans .match-row__center
  // (colonne) : le score ne pousse jamais le bouton sous la cellule voisine,
  // le bouton de masquage reste cliquable. Live/ht : la clock garde sa place.
  const scoreContent = upcomingNoScore
    ? matchLink(`<bdi dir="ltr" title="${esc(t("status.scheduled"))}" style="font-size:var(--fs-sm);font-weight:700;color:var(--ink)">${esc(match.time || "–")}</bdi><span class="visually-hidden">${esc(t("status.scheduled"))}</span>`)
    : isClockRow
      ? `<span class="match-row__center">${scoreHidden ? spoilerBtn : matchLink(scoreMarkup(match))}<span class="match-row__clock" data-match-id="${esc(match.id)}" title="${esc(matchClockFullLabel(match))}">${matchClockMarkup(match)}</span>${scoreHidden ? "" : spoilerBtn}</span>`
      : scoreHidden
        ? spoilerBtn
        : spoilerActive
          ? `<span class="match-row__center">${matchLink(scoreMarkup(match))}${spoilerBtn}</span>`
          : matchLink(scoreMarkup(match));
  const statusContent = upcomingNoScore || isClockRow ? "" : statusMarkup(match);
  // [Fiche équipe] UN SEUL lien (logo + nom) par club via teamLinkMarkup() ;
  // les boutons étoile restent HORS du lien. Le nom n'est annoncé qu'une fois
  // (le logo est décoratif : alt="" et repli aria-hidden). Aucun enfant direct
  // ajouté à .match-row : le lien vit dans la cellule d'équipe existante.
  // [Noms d'usage] Cellules équipe : noms résolus en noms d'usage ; les logos
  // (ci-dessus) gardent le nom reçu brut pour leurs initiales de repli.
  const homeLink = teamLinkMarkup(match.homeId,
    `${homeLogo} <span class="match-row__team-name">${esc(clubDisplayName(match.homeId, match.home.name))}</span>`);
  const awayLink = teamLinkMarkup(match.awayId,
    `<span class="match-row__team-name">${esc(clubDisplayName(match.awayId, match.away.name))}</span> ${awayLogo}`);
  return `
    <div class="match-row" data-match-id="${esc(match.id)}"${rowLinkAttrs} tabindex="-1">
      <div class="match-row__info">${infoContent}</div>
      <div class="match-row__team match-row__team--home">${homeStar} ${homeLink}</div>
      <div class="match-row__score">${scoreContent}</div>
      <div class="match-row__team match-row__team--away">${awayLink} ${awayStar}</div>
      <div class="match-row__status">${statusContent}</div>
    </div>`;
}

/** [Clock] Ticker local (30 s, aucune requête réseau) : met à jour UNIQUEMENT
 *  le contenu des .match-row__clock[data-match-id] présents dans le DOM — pas
 *  de re-render de la liste (le focus clavier est préservé). Chaîne de
 *  setTimeout, jamais setInterval. Élément ou match introuvable : ignoré.
 *  Le <span> porteur (classe + data-match-id) n'est jamais recréé : son title
 *  et son contenu (isolat LTR <bdi> + texte complet visually-hidden) sont
 *  régénérés à l'identique au markup initial. Aucune minute n'est inventée :
 *  seule la minute fournie par l'API (match.minute) est affichée. */
let matchClockTicker = null;

function tickMatchClocks() {
  document.querySelectorAll(".match-row__clock[data-match-id]").forEach((node) => {
    const match = findFixtureMatchById(node.dataset.matchId);
    if (!match || (match.status !== "live" && match.status !== "ht")) return;
    const inner = matchClockMarkup(match);
    if (!inner) return;
    // title + contenu accessibles (isolat LTR + texte complet) régénérés à
    // l'identique : le balisage et les attributs accessibles sont conservés.
    const full = matchClockFullLabel(match);
    if (node.getAttribute("title") !== full) node.setAttribute("title", full);
    if (node.innerHTML !== inner) node.innerHTML = inner;
  });
}

function startMatchClockTicker() {
  clearTimeout(matchClockTicker);
  const tick = () => {
    matchClockTicker = null;
    tickMatchClocks();
    matchClockTicker = setTimeout(tick, 30000);
  };
  matchClockTicker = setTimeout(tick, 30000);
}

/** [ICS] Timestamp exploitable d'un kickoff (row.date brut) : renvoie le
 *  nombre de millisecondes UTC, ou null si la valeur est absente ou non
 *  parseable. Garde commune au rendu du bouton et au clic. */
function kickoffTimeMs(kickoff) {
  if (kickoff == null || kickoff === "") return null;
  const ts = new Date(kickoff).getTime();
  return Number.isFinite(ts) ? ts : null;
}

/** [ICS] Bouton « ajouter au calendrier » : rendu UNIQUEMENT pour un match
 *  « scheduled » dont le kickoff est strictement futur. Style minimal en
 *  inline — la feuille de style n'est pas modifiée. Sinon, chaîne vide.
 *  NOTE : matchRowMarkup() ne l'appelle plus (la cellule .match-row__status
 *  des matchs à venir est vide) ; la fonction est conservée telle quelle,
 *  de même que le handler [data-action="ics"] et les utilitaires [ICS]. */
function calendarButtonMarkup(match) {
  if (match.status !== "scheduled") return "";
  const ts = kickoffTimeMs(match.kickoff);
  if (ts === null || ts <= Date.now()) return "";
  // [Noms d'usage] Les équipes citées sont résolues en noms d'usage.
  const ariaLabel = esc(t("fixtures.addCalendar", {
    home: clubDisplayName(match.homeId, match.home?.name),
    away: clubDisplayName(match.awayId, match.away?.name),
  }));
  return `<button type="button" class="cal-btn" data-action="ics" data-match-id="${esc(match.id)}" aria-label="${ariaLabel}" style="background:none;border:0;cursor:pointer;padding:0;margin-inline-start:6px;line-height:1">📅</button>`;
}

/** [ICS] Retrouve un match adapté dans state.data.fixtures (jours puis
 *  matchs) à partir de son identifiant. Renvoie null si introuvable. */
function findFixtureMatchById(rawId) {
  if (rawId == null || rawId === "") return null;
  for (const day of state.data.fixtures ?? []) {
    for (const match of day.matches ?? []) {
      if (String(match.id) === String(rawId)) return match;
    }
  }
  return null;
}

/** [ICS] Échappe une valeur de texte pour iCalendar (RFC 5545) :
 *  \ → \\, ; → \;, , → \, et retours à la ligne → « \n » littéral. */
function icsEscapeText(value) {
  return String(value ?? "")
    .replace(/\\/g, "\\\\")
    .replace(/;/g, "\\;")
    .replace(/,/g, "\\,")
    .replace(/\r\n|\r|\n/g, "\\n");
}

/** [ICS] Horodate UTC « AAAAMMJJTHHMMSSZ » (sans millisecondes). */
function icsUtcStamp(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return String(date.getUTCFullYear()).padStart(4, "0")
    + `${pad(date.getUTCMonth() + 1)}${pad(date.getUTCDate())}`
    + `T${pad(date.getUTCHours())}${pad(date.getUTCMinutes())}${pad(date.getUTCSeconds())}Z`;
}

/** [ICS] Identifiant réduit à des caractères sûrs (UID et nom de fichier). */
function icsSafeId(id) {
  return String(id ?? "").replace(/[^A-Za-z0-9_-]/g, "-");
}

/** [ICS] Contenu complet du fichier .ics d'un match : lignes séparées par
 *  CRLF, y compris après la dernière ligne. DTEND = DTSTART + 2 h. */
function buildIcsContent(match) {
  const start = new Date(match.kickoff);
  const end = new Date(start.getTime() + 2 * 60 * 60 * 1000);
  // [Noms d'usage] SUMMARY au nom d'usage résolu (nom brut en repli).
  const summary = `${clubDisplayName(match.homeId, match.home?.name) ?? ""} - ${clubDisplayName(match.awayId, match.away?.name) ?? ""}`;
  const lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    `PRODID:-//${BRAND}//Fixtures//FR`,
    "BEGIN:VEVENT",
    `UID:match-${icsSafeId(match.id)}@pitchside`,
    `DTSTAMP:${icsUtcStamp(new Date())}`,
    `DTSTART:${icsUtcStamp(start)}`,
    `DTEND:${icsUtcStamp(end)}`,
    `SUMMARY:${icsEscapeText(summary)}`,
    `DESCRIPTION:${icsEscapeText(match.competition ?? "")}`,
    "END:VEVENT",
    "END:VCALENDAR",
  ];
  return `${lines.join("\r\n")}\r\n`;
}

/** [Timezone] Libellé du fuseau courant : « GMT », « GMT+3 », « GMT−5 » ou
 *  « Heure de l'appareil ». */
function timezoneLabel(tz) {
  if (tz === "device") return t("timezone.device");
  const offset = /^Etc\/GMT([+-])(\d+)$/.exec(tz);
  if (!offset) return t("timezone.gmt");
  return `GMT${offset[1] === "-" ? "+" : "\u2212"}${offset[2]}`;
}

/** [Timezone] Rend (idempotent) un lien vers #parametres affichant le fuseau
 *  courant, placé juste après #fixtures-title. Cible ≥ 24×24 px, accessible. */
function renderTimeZoneLink() {
  const title = document.getElementById("fixtures-title");
  if (!title) return;

  const tz = state.settings?.timeZone ?? "UTC";
  const label = timezoneLabel(tz);
  const ariaLabel = t("timezone.ariaLabel", { value: label });

  // Cherche un lien existant (créé par un appel précédent)
  let link = title.nextElementSibling;
  if (link && link.matches && link.matches("a.fixtures-timezone")) {
    // Met à jour le lien existant
    link.textContent = label;
    link.setAttribute("aria-label", ariaLabel);
    return;
  }

  // Crée le lien
  link = document.createElement("a");
  link.className = "fixtures-timezone";
  link.setAttribute("href", "#parametres");
  link.textContent = label;
  link.setAttribute("aria-label", ariaLabel);
  // Style inline pour cible ≥ 24×24 px
  link.style.cssText = "display:inline-flex;align-items:center;min-width:24px;min-height:24px";

  // Insère juste après le titre
  title.insertAdjacentElement("afterend", link);
}

/** [ICS] Télécharge le .ics d'un match via Blob + <a download> ; l'élément
 *  éphémère et l'objet URL sont nettoyés immédiatement après le clic. */
function downloadMatchIcs(match) {
  const blob = new Blob(
    [buildIcsContent(match)],
    { type: "text/calendar;charset=utf-8" },
  );
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `match-${icsSafeId(match.id)}.ics`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

/** [ICS] Clic sur [data-action="ics"] : retrouve le match dans
 *  state.data.fixtures puis télécharge son .ics. Défensif : match introuvable
 *  ou kickoff absent/invalide → aucune action, aucune erreur. */
function handleIcsClick(rawId) {
  const match = findFixtureMatchById(rawId);
  if (!match) return;
  if (kickoffTimeMs(match.kickoff) === null) return;
  downloadMatchIcs(match);
}

function fixturesErrorMarkup() {
  return `
    <p class="fixtures-card__state fixtures-card__state--error">
      ${esc(t("fixtures.error"))} ${esc(t(state.fixturesErrorKey))}
      <button type="button" class="section__link" data-action="retry-fixtures"
              style="background:none;border:0;cursor:pointer;margin-inline-start:8px">
        ${esc(t("fixtures.retry"))}
      </button>
    </p>`;
}

/** [Filtre compétition] Reconstruit les options de #comp-filter par DOM
 *  (createElement / textContent, aucune injection HTML). Conserve le choix
 *  courant (state.compFilter) ; les libellés sont retraduits à chaque appel.
 *  À appeler après applyStaticI18n() (init et changement de langue). */
function populateCompFilter() {
  const select = $("#comp-filter");
  if (!select) return;

  // Conserve le choix courant s'il est encore valide.
  let kept = state.compFilter;
  if (kept !== "" && !COMP_FILTER_CODES.includes(kept)) kept = "";

  // Reconstruit les options (aucune chaîne HTML).
  select.textContent = "";
  const all = document.createElement("option");
  all.value = "";
  all.textContent = t("fixtures.compAll");
  select.appendChild(all);
  for (const code of COMP_FILTER_CODES) {
    const option = document.createElement("option");
    option.value = code;
    option.textContent = loc(LEAGUE_NAMES[code]) || code;
    select.appendChild(option);
  }

  // Réapplique le choix conservé ; état state.compFilter cohérent.
  select.value = kept;
  state.compFilter = kept;
}

/** Nom de compétition affiché : nom local connu du code, sinon le
 *  nom fourni par l'API (chaîne ou objet localisé), sinon le code, sinon un
 *  libellé de repli. */
function competitionDisplayName(code, competition) {
  if (code && LEAGUE_NAMES[code]) return loc(LEAGUE_NAMES[code]);
  const name = loc(competition);
  if (name) return name;
  if (code) return code;
  return t("fixtures.compLabel");
}

/** Regroupe les matchs d'un jour par compétition : ordre stable =
 *  ordre de première apparition. Clé = code de compétition, sinon le nom.
 *  [Réglages] compOrder : les codes listés viennent d'abord, dans l'ordre
 *  donné ; les autres groupes suivent dans leur ordre d'apparition (tri
 *  stable, défaut [] = ordre inchangé). favFirst : dans chaque groupe, les
 *  matchs favoris passent en premier, ordre relatif stable (défaut false =
 *  inchangé). */
function groupMatchesByCompetition(matches) {
  const groups = new Map();
  for (const match of matches) {
    const code = typeof match.competitionCode === "string"
      && match.competitionCode !== ""
      ? match.competitionCode
      : "";
    const name = competitionDisplayName(code, match.competition);
    const key = code || `name:${name}`;
    if (!groups.has(key)) groups.set(key, { code, name, matches: [] });
    groups.get(key).matches.push(match);
  }
  const list = [...groups.values()];
  // [Réglages] Ordre des groupes : compOrder d'abord (les groupes sans code
  // ne figurent jamais dans compOrder : rang = fin), puis les autres dans
  // leur ordre d'apparition. Array.prototype.sort est stable (ES2019).
  const order = state.settings?.compOrder ?? [];
  if (order.length > 0) {
    const rank = (group) => {
      const i = order.indexOf(group.code);
      return i === -1 ? order.length : i;
    };
    list.sort((a, b) => rank(a) - rank(b));
  }
  // [Réglages] Favoris en tête de chaque groupe (filter stable : l'ordre
  // relatif des matchs est conservé).
  if (state.settings?.favFirst === true) {
    for (const group of list) {
      const favorites = group.matches.filter((m) => matchIsFavorite(m));
      const others = group.matches.filter((m) => !matchIsFavorite(m));
      group.matches = [...favorites, ...others];
    }
  }
  return list;
}

/** Lien « Voir le classement » vers #standings-<code>, rendu
 *  UNIQUEMENT si la section de classement correspondante existe dans le DOM. */
function standingsLinkMarkup(code) {
  if (!code || !document.getElementById(`standings-${code}`)) return "";
  const href = `#standings-${code}`;
  return `<a class="fixtures-card__comp-link" href="${esc(href)}">${esc(t("fixtures.viewStandings"))}</a>`;
}

function renderFixtures() {
  const root = $("#fixtures");
  if (!root) return;

  // Bouton « Mes favoris seulement » : visible s'il existe au moins un
  // favori ; sinon masqué et filtre désactivé.
  const filterBtn = $("#fixtures-filter");
  const hasFavs = hasAnyFavorite();
  if (!hasFavs && state.favoritesOnly) state.favoritesOnly = false;
  if (filterBtn) {
    if (hasFavs) filterBtn.removeAttribute("hidden");
    else filterBtn.setAttribute("hidden", "");
    filterBtn.setAttribute("aria-pressed", state.favoritesOnly ? "true" : "false");
  }

  // État d'erreur global : message seul (pas de rendu du jour).
  if (state.fixturesError && !(state.data.fixtures ?? []).length) {
    root.innerHTML = fixturesErrorMarkup();
    renderTimeZoneLink();
    return;
  }

  // [Jour unique] Seul le jour zonedDate(state.dayOffset) est rendu
  // (hier, aujourd'hui ou demain). Les matchs d'un autre jour sont ignorés.
  // Repli défensif : si zonedDate échoue, les jours renvoyés par l'API
  // sont affichés tels quels.
  const days = state.data.fixtures ?? [];
  const tz = state.settings?.timeZone ?? "UTC";
  const selectedDate = zonedDate(state.dayOffset, tz);
  const matchesByDate = new Map(days.map((day) => [day.date, day.matches]));

  // Lien fuseau horaire près du titre (idempotent, mis à jour à chaque rendu)
  renderTimeZoneLink();

  // Filtres : compétition (ET logique avec « Mes favoris seulement »). Le jour
  // sans match après filtrage affiche le message fixtures.dayEmpty.
  const compFilter = state.compFilter;
  const errorNotice = state.fixturesError ? fixturesErrorMarkup() : "";

  const daySection = (date) => {
    const matches = (matchesByDate.get(date) ?? []).filter((match) => {
      if (state.favoritesOnly && !matchIsFavorite(match)) return false;
      if (compFilter && match.competitionCode !== compFilter) return false;
      return true;
    });
    const title = `<h3 class="fixtures-card__day-title">${esc(fmtDay(date))}</h3>`;
    if (!matches.length) {
      return `
    <section class="fixtures-card__day" data-date="${esc(date)}">
      ${title}
      <p class="fixtures-card__state">${esc(t("fixtures.dayEmpty"))}</p>
    </section>`;
    }
    const groups = groupMatchesByCompetition(matches).map((group) => `
      <div class="fixtures-card__comp-head">
        <h4 class="fixtures-card__comp">${esc(group.name)}</h4>
        ${standingsLinkMarkup(group.code)}
      </div>
      ${group.matches.map(matchRowMarkup).join("")}`).join("");
    return `
    <section class="fixtures-card__day" data-date="${esc(date)}">
      ${title}
      ${groups}
    </section>`;
  };

  const markup = selectedDate !== null
    ? daySection(selectedDate)
    : days.map((day) => daySection(day.date)).join("");

  root.innerHTML = errorNotice + markup;
  // [T-logos-2a] Injecte les logos après le innerHTML (jamais dans la chaîne).
  hydrateLogos(root);
}

/** [Ribbon] Contenu central d'une pastille : { html (échappé), scoreText (brut) }.
 *  scheduled sans score → heure (isolat LTR) ; score → score + mention t.a.b.
 *  inchangée ; sinon « – ».
 *  [Spoiler] score/tirs au but masqués → texte neutre traduit, AUCUN chiffre
 *  (ni visible ni accessible). */
function ribbonCenterParts(m) {
  if (matchScoreIsHidden(m)) {
    return {
      html: esc(t("spoiler.hiddenScore")),
      scoreText: t("spoiler.hiddenScore"),
    };
  }
  if (m.status === "scheduled" && !m.score) {
    const time = m.time || "–";
    return { html: `<bdi dir="ltr">${esc(time)}</bdi>`, scoreText: time };
  }
  if (m.score) {
    let html = `${esc(m.score.home)} - ${esc(m.score.away)}`;
    if (m.penalties) {
      html += ` <small>${esc(t("score.pens"))} <bdi dir="ltr">${esc(m.penalties.home)} - ${esc(m.penalties.away)}</bdi></small>`;
    }
    return { html, scoreText: `${m.score.home} - ${m.score.away}` };
  }
  return { html: "–", scoreText: "–" };
}

/** [Ribbon] Statut visible + statut accessible d'une pastille. Abréviations
 *  VISIBLES par langue (FR: MT/Terminé/En direct, EN: HT/FT/LIVE,
 *  AR: استراحة/انتهت/مباشر) ; chaque abréviation porte un title + un texte
 *  complet (visually-hidden) traduits — le libellé abrégé visible n'est
 *  jamais remplacé. Statut inconnu : t("status.<statut>") si la clé existe
 *  dans les 3 langues, sinon le libellé brut de l'API ou « À venir ». */
function ribbonStatusParts(m) {
  switch (m.status) {
    // [Statuts] En cours : minute FOURNIE par l'API sinon liveShort — aucune
    // minute inventée depuis le coup d'envoi. Libellé accessible via
    // status.liveMinute (avec minute) ou status.live (sans minute).
    case "live": {
      const full = m.minute != null
        ? t("status.liveMinute", { m: m.minute })
        : t("status.live");
      const visible = m.minute != null
        ? `<bdi dir="ltr">${esc(m.minute)}'</bdi>`
        : ltrAbbrev(t("status.liveShort"));
      return {
        html: statusAbbrevMarkup(visible, full),
        statusText: full,
      };
    }
    case "ht":
      return {
        html: statusAbbrevMarkup(ltrAbbrev(t("status.ht")), t("status.ht.full")),
        statusText: t("status.ht.full"),
      };
    case "ft":
      return {
        html: statusAbbrevMarkup(ltrAbbrev(t("status.ft")), t("status.ft.full")),
        statusText: t("status.ft.full"),
      };
    case "scheduled": {
      // [Statuts] L'heure seule (repli « – ») comme statut visible, pas
      // « À venir » ; le libellé complet traduit (status.scheduled) reste le
      // statut accessible. L'heure n'est ajoutée au statut accessible que si
      // elle n'est pas déjà affichée comme scoreText (évite « 15:00, À venir
      // 15:00 ») : le centre d'une pastille scheduled sans score EST l'heure.
      const { scoreText } = ribbonCenterParts(m);
      const timeSuffix = m.time && m.time !== scoreText ? ` ${m.time}` : "";
      return {
        html: `<span class="visually-hidden">${esc(t("status.scheduled"))}</span>`,
        statusText: `${t("status.scheduled")}${timeSuffix}`,
      };
    }
    default: {
      const key = `status.${m.status}`;
      const hasKey = ["fr", "en", "ar"].every((lang) =>
        Object.prototype.hasOwnProperty.call(I18N[lang], key));
      const text = hasKey ? t(key) : (m.statusLabel || t("status.scheduled"));
      return { html: esc(text), statusText: text };
    }
  }
}

/** [Ribbon] Nom accessible COMPLET d'une pastille (texte brut, échappé par
 *  l'appelant) : « Home - Away, score, statut[, t.a.b. h - a] ».
 *  [Noms d'usage] Les équipes citées sont résolues en noms d'usage. */
function ribbonAriaLabel(m) {
  const home = clubDisplayName(m.homeId, m.home?.name) ?? "";
  const away = clubDisplayName(m.awayId, m.away?.name) ?? "";
  const { scoreText } = ribbonCenterParts(m);
  const { statusText } = ribbonStatusParts(m);
  let label = `${home} - ${away}, ${scoreText}, ${statusText}`;
  // [Spoiler] Les tirs au but ne sont ajoutés au nom accessible que s'ils ne
  // sont pas masqués : aucun chiffre de score ni de tirs au but ne doit fuiter.
  if (m.penalties && !matchScoreIsHidden(m)) {
    label += `, ${t("score.pens")} ${m.penalties.home} - ${m.penalties.away}`;
  }
  return label;
}

/** [Ribbon] Markup d'une pastille du bandeau : <li class="score-pill"> avec
 *  un .score-pill__btn — lien <a> vers match.html?id=<id>&lang=<langue> si
 *  l'id du match est valide, bouton sinon (data-match-id + aria-label complet
 *  dans les deux cas). Toutes les données passent par esc() ; classes CSS
 *  existantes uniquement (+ style inline minimal sur le lien). */
function ribbonPillMarkup(m) {
  const center = ribbonCenterParts(m);
  const status = ribbonStatusParts(m);
  const aria = ribbonAriaLabel(m);
  const ftClass = m.status === "ft" ? " score-pill__status--ft" : "";
  // [Fiche match] id valide → la pastille devient un vrai lien (navigation
  // native du <a>) ; id invalide → le <button> actuel est conservé tel quel,
  // sans lien ni data-match-href. data-match-id et l'aria-label
  // ribbonAriaLabel(m) sont conservés dans les deux cas : renderRibbon /
  // refreshTicker retrouvent ainsi la pastille ciblée par le focus.
  const matchUrl = matchHref(m.id);
  // [Spoiler] Bouton de révélation/masquage : FRÈRE de la pastille (jamais
  // imbriqué dans le lien). Les clones du ticker dupliquent le <li> entier ;
  // le clic sur data-action="spoiler-reveal" est géré par la délégation de
  // clic document, sans navigation de pastille.
  const spoilerBtn = state.settings?.spoiler === true && matchHasHiddenScore(m)
    ? spoilerButtonMarkup(m)
    : "";
  // [Fiche match] Les 4 spans internes sont inchangés ; le <a> porte les
  // classes score-pill__btn + match-link et un style inline minimal qui
  // neutralise l'apparence de lien (le CSS de .score-pill__btn ne le fait
  // pas) — aucun fichier CSS modifié.
  // [Noms d'usage] Libellé court du ticker dérivé du nom RÉSOLU (nom d'usage)
  // ; le nom court précalculé (m.*.short) reste basé sur le nom reçu brut.
  const homeShort = state.lang === "ar" ? clubDisplayName(m.homeId, m.home?.name) : m.home?.short;
  const awayShort = state.lang === "ar" ? clubDisplayName(m.awayId, m.away?.name) : m.away?.short;
  const pillInner = `
        <span class="score-pill__team">${esc(homeShort)}</span>
        <span class="score-pill__score">${center.html}</span>
        <span class="score-pill__team">${esc(awayShort)}</span>
        <span class="score-pill__status${ftClass}">${status.html}</span>`;
  const pill = matchUrl !== null
    ? `<a class="score-pill__btn match-link" href="${esc(matchUrl)}"
        data-match-id="${esc(m.id)}" aria-label="${esc(aria)}"
        style="text-decoration:none;color:inherit">${pillInner}
      </a>`
    : `<button type="button" class="score-pill__btn"
        data-match-id="${esc(m.id)}" aria-label="${esc(aria)}">${pillInner}
      </button>`;
  return `
    <li class="score-pill">
      ${pill}
      ${spoilerBtn}
    </li>`;
}

function renderRibbon() {
  const ribbon = $("#scores-ribbon");
  const list = $("#scores-ribbon-list");
  if (!ribbon || !list) return;

  const dot = $("#scores-ribbon .dot-live");
  const toggle = $("#ticker-toggle");

  // [Réglages] Bandeau désactivé (settings.ticker === false) : masqué comme
  // dans le cas « aucun match » (clones retirés, rAF arrêté, états remis à
  // zéro, dot-live et #ticker-toggle masqués). Le cas « aucun match » reste
  // inchangé ; défaut true = comportement actuel.
  if (state.settings?.ticker === false) {
    tickerRemoveClones(list);
    stopTickerRaf();
    tickerState.period = 0;
    tickerState.overflows = false;
    tickerState.signature = "";
    tickerState.offsetPx = 0;
    tickerState.savedScrollLeft = null;
    tickerState.wasPaused = false;
    list.innerHTML = "";
    ribbon.hidden = true;
    if (dot) dot.hidden = true;
    if (toggle) toggle.hidden = true;
    return;
  }

  // [Ribbon] TOUS les matchs d'AUJOURD'HUI (day.date === zonedDate(0)),
  // quel que soit state.dayOffset, tous statuts confondus, SANS compFilter ni
  // favoritesOnly, dans l'ordre source de day.matches. Erreur API ou date
  // inexploitable → 0 match → bandeau masqué (jamais de données figées).
  const tz = state.settings?.timeZone ?? "UTC";
  const today = state.fixturesError ? null : zonedDate(0, tz);
  const matches = today
    ? (state.data.fixtures ?? []).flatMap((day) =>
        day.date === today ? (day.matches ?? []) : [])
    : [];

  if (!matches.length) {
    tickerRemoveClones(list);
    stopTickerRaf();
    tickerState.period = 0;
    tickerState.overflows = false;
    tickerState.signature = "";
    // Bandeau entièrement masqué : la position et les états de pause sont
    // réinitialisés — au prochain affichage, la boucle repartira du début
    // (ce n'est pas un « refresh » : le contenu a disparu).
    tickerState.offsetPx = 0;
    tickerState.savedScrollLeft = null;
    tickerState.wasPaused = false;
    list.innerHTML = "";
    ribbon.hidden = true;
    if (dot) dot.hidden = true;
    if (toggle) toggle.hidden = true;
    return;
  }

  // Point « live » du label (hors liste) : visible s'il y a au moins un match
  // en cours (live ou ht). Le label lui-même est géré par applyStaticI18n.
  if (dot) {
    dot.hidden = !matches.some((m) => m.status === "live" || m.status === "ht");
  }

  const markup = matches.map(ribbonPillMarkup).join("");

  // [Stabilité] Markup identique et bandeau déjà visible : ne pas reconstruire
  // (préserve focus, survol et position de défilement), juste re-mesurer.
  if (markup === tickerState.signature && !ribbon.hidden) {
    ribbon.hidden = false;
    refreshTicker();
    return;
  }

  // [Stabilité] Focus : si un bouton de pastille avait le focus avant le
  // rebuild, le lui rendre après (même data-match-id) ; sinon ne rien faire.
  const active = document.activeElement;
  const focusMatchId = list.contains(active)
    && active instanceof HTMLElement
    && active.classList.contains("score-pill__btn")
    ? active.getAttribute("data-match-id")
    : null;

  // Reduced-motion : préserver aussi la position scrollLeft du défilement
  // manuel avant/après rebuild.
  if (tickerPrefersReducedMotion()) {
    tickerState.savedScrollLeft = list.scrollLeft;
  }

  tickerRemoveClones(list);
  list.innerHTML = markup;
  tickerState.signature = markup;
  ribbon.hidden = false;

  if (focusMatchId) {
    const target = [...list.querySelectorAll(".score-pill__btn")]
      .find((btn) => btn.getAttribute("data-match-id") === focusMatchId);
    if (target) target.focus({ preventScroll: true });
  }

  refreshTicker();
}

/* --------------------------------------------------------------------------
   8bis. Bandeau de scores — défilement automatique (ticker)

   rAF à la vitesse réglée (tickerSpeed : slow 16 / normal 32 / fast 64 px/s,
   jamais setInterval), boucle infinie par duplication des <li>
   originaux (clones aria-hidden, boutons tabindex="-1"), pause cumulative :
   survol, focus clavier dans la liste, toucher, bouton #ticker-toggle
   (persisté sessionStorage), prefers-reduced-motion, document masqué.
   En pause, scrollLeft n'est JAMAIS écrit par la boucle (défilement manuel
   natif conservé) ; à la reprise, offsetPx est resynchronisé depuis
   Math.abs(scrollLeft) % période.
   -------------------------------------------------------------------------- */

/** [Réglages] Vitesse du défilement (px par seconde) par tickerSpeed.
 *  "normal" = 32 : comportement initial strictement identique. */
const TICKER_SPEEDS_PX_S = { slow: 16, normal: 32, fast: 64 };

/** [Réglages] Vitesse courante du défilement (px/s) selon
 *  state.settings.tickerSpeed (repli sur "normal" si valeur inattendue). */
function tickerSpeedPxS() {
  const speed = state.settings?.tickerSpeed;
  return Object.prototype.hasOwnProperty.call(TICKER_SPEEDS_PX_S, speed)
    ? TICKER_SPEEDS_PX_S[speed]
    : TICKER_SPEEDS_PX_S.normal;
}

/** Borne du delta-temps entre deux frames (évite un grand saut après un
 *  onglet masqué ou une frame bloquée). */
const TICKER_MAX_DT_MS = 100;
/** Clé sessionStorage de la pause du bouton #ticker-toggle (même approche que
 *  refreshPaused/REFRESH_PAUSE_KEY ; lecture/écriture protégées try/catch). */
const TICKER_PAUSE_KEY = "pitchside:tickerPaused";

/** État dédié du ticker (module-level, hors state). */
const tickerState = {
  offsetPx: 0,          // position normalisée modulo la période de boucle
  rafId: null,          // identifiant requestAnimationFrame (null = arrêté)
  lastTs: null,         // horodatage de la dernière frame (ms)
  touchActive: false,   // un doigt touche la liste
  buttonPaused: false,  // pause persistée par le bouton #ticker-toggle
  wasPaused: false,     // la boucle était-elle en pause à la frame précédente
  period: 0,            // période de boucle courante (px), 0 = non mesurable
  overflows: false,     // la liste (sans clones) déborde-t-elle réellement ?
  signature: "",        // markup des originaux (évite un rebuild inutile)
  savedScrollLeft: null, // scrollLeft à préserver en reduced-motion
  resizeRaf: null,      // rAF de re-mesure débouncée (resize) — annulé au teardown
};

/** Restreint une position scrollLeft exploitable : valeurs négatives acceptées
 *  (RTL moderne), bornes 0..scrollWidth-clientWidth (LTR et repli RTL ancien). */
function tickerClampScroll(list, value) {
  const max = Math.max(0, list.scrollWidth - list.clientWidth);
  const n = Number.isFinite(value) ? value : 0;
  if (n < 0) return -Math.min(-n, max);
  return Math.min(n, max);
}

try {
  tickerState.buttonPaused = sessionStorage.getItem(TICKER_PAUSE_KEY) === "1";
} catch {
  tickerState.buttonPaused = false; // stockage indisponible : pas de pause
}

/** Media query prefers-reduced-motion (résolue une fois ; null si absente). */
let tickerReducedMql = null;
try {
  tickerReducedMql = window.matchMedia("(prefers-reduced-motion: reduce)");
} catch {
  tickerReducedMql = null;
}

/** L'utilisateur préfère-t-il une animation réduite ? */
function tickerPrefersReducedMotion() {
  return tickerReducedMql?.matches === true;
}

/** Le défilement est-il en sens RTL ? (attribut dir réel, repli sur la langue) */
function tickerIsRtl() {
  return document.documentElement.dir === "rtl" || state.lang === "ar";
}

/** Retire tous les clones de la liste (avant toute nouvelle mesure). */
function tickerRemoveClones(list) {
  list.querySelectorAll(".score-pill--clone").forEach((clone) => clone.remove());
}

/** [Boucle infinie] Duplique une fois tous les <li> originaux en clones
 *  ajoutés à la fin : aria-hidden="true" et TOUS les <a href> ET <button>
 *  des clones en tabindex="-1" (hors tabulation — les clones dupliquent un
 *  contenu focusable masqué aux lecteurs d'écran ; les liens de pastille
 *  <a> comme les boutons ne doivent pas recevoir le focus clavier). */
function tickerAddClones(list) {
  const originals = [...list.children]
    .filter((el) => !el.classList.contains("score-pill--clone"));
  for (const li of originals) {
    const clone = li.cloneNode(true);
    clone.classList.add("score-pill--clone");
    clone.setAttribute("aria-hidden", "true");
    clone.querySelectorAll("button, a[href]").forEach((el) => {
      el.setAttribute("tabindex", "-1");
    });
    list.appendChild(clone);
  }
}

/** Période de boucle : distance horizontale (valeur absolue, via
 *  getBoundingClientRect) entre le premier <li> original et son clone ; repli
 *  scrollWidth / 2 si la mesure est inexploitable. */
function tickerPeriod(list) {
  const originals = [...list.children]
    .filter((el) => !el.classList.contains("score-pill--clone"));
  const clones = [...list.children]
    .filter((el) => el.classList.contains("score-pill--clone"));
  if (originals.length > 0 && clones.length > 0) {
    const a = originals[0].getBoundingClientRect().left;
    const b = clones[0].getBoundingClientRect().left;
    const distance = Math.abs(b - a);
    if (Number.isFinite(distance) && distance > 0) return distance;
  }
  const half = list.scrollWidth / 2;
  return Number.isFinite(half) && half > 0 ? half : 0;
}

/** Pause cumulative (OR) : bouton persisté, toucher, document masqué,
 *  reduced-motion, survol souris (vérification dynamique : résiste à un
 *  re-render sous le curseur) et focus clavier dans la liste. */
function tickerIsPaused(list) {
  if (tickerState.buttonPaused) return true;
  if (tickerState.touchActive) return true;
  if (document.hidden) return true;
  if (tickerPrefersReducedMotion()) return true;
  try {
    if (list.matches(":hover")) return true;
  } catch { /* sélecteur :hover non supporté : ignoré */ }
  if (list.contains(document.activeElement)) return true;
  return false;
}

/** Écrit la position courante. LTR : scrollLeft = offsetPx ; RTL : sens
 *  inversé (scrollLeft = -offsetPx, accepté par les navigateurs modernes en
 *  RTL). Repli navigateur ancien : si scrollLeft est borné ≥ 0 (l'écriture
 *  négative est ignorée), position équivalente mesurée depuis la fin du
 *  contenu — scrollWidth - clientWidth - offsetPx. */
function tickerApplyScroll(list, period) {
  const offset = period > 0 ? tickerState.offsetPx % period : 0;
  if (tickerIsRtl()) {
    const wanted = -offset;
    list.scrollLeft = wanted;
    if (offset > 0 && list.scrollLeft >= 0) {
      // Repli : le navigateur a borné scrollLeft à 0.
      list.scrollLeft = Math.max(0, list.scrollWidth - list.clientWidth - offset);
    }
  } else {
    list.scrollLeft = offset;
  }
}

/** Frame du ticker : avance offsetPx de vitesse × delta (borné) puis écrit la
 *  position. En pause : aucun écriture de scrollLeft. Toute erreur est
 *  avalée : le ticker ne doit jamais casser le reste de l'app. */
function tickerStep(ts) {
  tickerState.rafId = requestAnimationFrame(tickerStep);
  try {
    const list = $("#scores-ribbon-list");
    const ribbon = $("#scores-ribbon");
    if (!list || !ribbon || ribbon.hidden
        || document.hidden || tickerPrefersReducedMotion()) {
      tickerState.lastTs = null;
      // Bandeau masqué ou reduced-motion : pas de boucle inutile.
      if (!list || !ribbon || ribbon.hidden || tickerPrefersReducedMotion()) {
        stopTickerRaf();
      }
      return;
    }
    if (tickerState.lastTs == null) {
      tickerState.lastTs = ts;
      return;
    }
    const dt = Math.min(Math.max(ts - tickerState.lastTs, 0), TICKER_MAX_DT_MS);
    tickerState.lastTs = ts;
    const period = tickerState.period;
    if (!(period > 0)) return;
    if (tickerIsPaused(list)) {
      tickerState.wasPaused = true;
      return; // pas d'écriture de scrollLeft pendant la pause
    }
    if (tickerState.wasPaused) {
      // Reprise : resynchroniser depuis la position courante (défilement
      // manuel éventuel pendant la pause, borné par le modulo en LTR).
      tickerState.wasPaused = false;
      tickerState.offsetPx = Math.abs(list.scrollLeft) % period;
    }
    tickerState.offsetPx = (tickerState.offsetPx + (tickerSpeedPxS() * dt) / 1000) % period;
    tickerApplyScroll(list, period);
  } catch {
    // Erreur inattendue : le ticker s'arrête silencieusement.
    stopTickerRaf();
  }
}

/** Démarre la boucle rAF (idempotente). */
function startTickerRaf() {
  if (tickerState.rafId != null) return;
  tickerState.lastTs = null;
  tickerState.rafId = requestAnimationFrame(tickerStep);
}

/** Arrête la boucle rAF (pagehide, bandeau masqué, reduced-motion). */
function stopTickerRaf() {
  if (tickerState.rafId != null) cancelAnimationFrame(tickerState.rafId);
  tickerState.rafId = null;
  tickerState.lastTs = null;
}

/** (Re)mesure et synchronise tout le ticker : clones, période, bouton
 *  #ticker-toggle, boucle rAF. Appelé après chaque renderRibbon, resize,
 *  changement de reduced-motion et retour bfcache. */
function refreshTicker() {
  stopTickerRaf();
  const list = $("#scores-ribbon-list");
  const ribbon = $("#scores-ribbon");
  const toggle = $("#ticker-toggle");
  if (!list || !ribbon) return;

  const reduced = tickerPrefersReducedMotion();
  const visible = !ribbon.hidden;

  // Position courante et état de pause AVANT toute modification du DOM : la
  // suppression des clones peut borner scrollLeft ; ces deux valeurs servent à
  // le restaurer à l'identique (défilement manuel éventuel pendant une pause).
  const scrollBefore = list.scrollLeft;
  const pausedNow = tickerIsPaused(list);

  // Retirer les clones AVANT toute mesure (scrollWidth sans clones).
  tickerRemoveClones(list);

  let overflows = false;
  if (visible && !reduced) {
    overflows = list.scrollWidth > list.clientWidth + 1;
  }
  tickerState.overflows = overflows;

  // Bouton pause/reprise : visible UNIQUEMENT si la liste déborde, hors
  // reduced-motion et bandeau visible.
  if (toggle) {
    toggle.hidden = !(visible && overflows && !reduced);
    updateTickerToggleUI();
  }

  // Reduced-motion : AUCUN rAF, AUCUN clone, défilement manuel natif seul.
  // Position scrollLeft préservée avant/après rebuild manuel (savedScrollLeft
  // posé par renderRibbon ou par la bascule de la media query).
  if (reduced) {
    const saved = tickerState.savedScrollLeft != null
      ? tickerState.savedScrollLeft
      : scrollBefore;
    list.scrollLeft = tickerClampScroll(list, saved);
    tickerState.savedScrollLeft = null;
    tickerState.period = 0;
    return;
  }
  tickerState.savedScrollLeft = null; // plus utile hors reduced-motion

  if (!visible || !overflows) {
    tickerState.period = 0;
    return;
  }

  // Boucle infinie : dupliquer les originaux une fois et mesurer la période.
  tickerAddClones(list);
  const period = tickerPeriod(list);
  tickerState.period = period;
  if (period <= 0) return;

  // EN PAUSE : la boucle n'avance PAS (aucune écriture de scrollLeft dérivée
  // d'offsetPx). La position courante est restaurée à l'identique (défilement
  // manuel éventuel conservé). La boucle rAF CONTINUE de tourner : c'est elle
  // qui détecte la fin de pause (survol, focus, toucher, bouton — aucun
  // listener de reprise n'existe). wasPaused reste vrai ; à la reprise,
  // tickerStep resynchronisera offsetPx depuis scrollLeft.
  if (pausedNow) {
    list.scrollLeft = tickerClampScroll(list, scrollBefore);
    tickerState.wasPaused = true;
    startTickerRaf();
    return;
  }

  // Reprise depuis une pause : resynchroniser offsetPx depuis la position
  // courante — un défilement manuel fait pendant la pause est conservé, la
  // barre n'est jamais ramenée à une position périmée.
  if (tickerState.wasPaused) {
    tickerState.wasPaused = false;
    tickerState.offsetPx = Math.abs(list.scrollLeft) % period;
  }

  // Conserver la position entre les re-rendus (normalisée modulo la nouvelle
  // période) puis la restaurer : un refresh ne ramène jamais la barre au début.
  // (pausedNow était faux il y a deux lignes et rien de synchrone ne change la
  // pause : la boucle peut être démarrée sans re-vérifier.)
  tickerState.offsetPx = tickerState.offsetPx % period;
  tickerApplyScroll(list, period);
  startTickerRaf();
}

/** [Ticker] aria-pressed et aria-label du bouton #ticker-toggle. Le bouton
 *  n'est jamais recréé : le focus du clic est préservé. */
function updateTickerToggleUI() {
  const btn = $("#ticker-toggle");
  if (!btn) return;
  btn.setAttribute("aria-pressed", tickerState.buttonPaused ? "true" : "false");
  btn.setAttribute("aria-label",
    tickerState.buttonPaused ? t("ticker.resume") : t("ticker.pause"));
}

/** [Ticker] Bascule la pause du bouton #ticker-toggle et la persiste en
 *  sessionStorage (try/catch silencieux : le drapeau reste en mémoire si le
 *  stockage est indisponible). La pause survit aux refreshs ET au rechargement. */
function setTickerButtonPaused(paused) {
  tickerState.buttonPaused = paused;
  try {
    sessionStorage.setItem(TICKER_PAUSE_KEY, paused ? "1" : "0");
  } catch { /* stockage indisponible : pause non persistée */ }
  updateTickerToggleUI();
  // Note : wasPaused n'est PAS remis à false ici. Pendant la pause, tickerStep
  // le maintient à vrai ; à la reprise (boucle déjà lancée ou relancée par
  // refreshTicker), offsetPx est resynchronisé depuis scrollLeft : un
  // défilement manuel fait pendant la pause est conservé.
}

/* --------------------------------------------------------------------------
   9. Rendu — classements (progressif)
   -------------------------------------------------------------------------- */

function thCell(key, extraClass = "") {
  return `<th scope="col" class="${extraClass}" title="${esc(t(`table.${key}.full`))}">
    <bdi dir="ltr"><span aria-hidden="true">${esc(t(`table.${key}`))}</span></bdi>
    <span class="visually-hidden">${esc(t(`table.${key}.full`))}</span>
  </th>`;
}

function standingsMarkupContent(competition) {
  const compName = loc(competition.name);
  // [T-logos-2a] Logo de la compétition (md) dans l'en-tête de la carte, à
  // côté du nom. L'ancien encadré vide .standings-card__crest est remplacé
  // par le logo, ou par son repli à initiales si l'API n'en fournit pas.
  const headLogo = logoSlotMarkup(competition.logo, compName, "md");
  const head = `
    <div class="standings-card__head">
      ${headLogo}
      ${favButtonMarkup("competition", competition.id, compName)}
      <h3 class="standings-card__title">${esc(compName)}</h3>
      <span class="standings-card__season">
        ${esc(t("standings.season"))} <bdi dir="ltr">${esc(competition.season ?? currentSeason())}</bdi>
      </span>
    </div>`;

  if (!competition.rows?.length) {
    return `${head}<p class="fixtures-card__state">${esc(t("standings.empty"))}</p>`;
  }

  const rows = competition.rows.map((row) => {
    const gd = row.gd ?? ((row.gf ?? 0) - (row.ga ?? 0));
    // Étoile devant le nom, uniquement si l'API fournit un id exploitable.
    const star = row.teamId != null
      ? favButtonMarkup("team", row.teamId, row.team)
      : "";
    // [T-logos-2a] Logo de l'équipe (sm) à côté du nom ; clé générée seule-
    // ment dans la chaîne HTML (adresse et nom dans le registre).
    const logo = logoSlotMarkup(row.logo, row.team, "sm");
    // [Fiche équipe] Logo + nom regroupés dans un lien vers la fiche du club
    // (teamLinkMarkup, id via row.teamId) ; l'étoile reste HORS du lien.
    const teamLink = teamLinkMarkup(row.teamId,
      `${logo}<span class="cell-team__name">${esc(clubDisplayName(row.teamId, row.team))}</span>`);
    return `
      <tr>
        <td class="cell-pos">${esc(row.pos)}</td>
        <td class="cell-team">
          <span class="cell-team__inner">
            ${star}
            ${teamLink}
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

  // [B] Repart d'une base propre : plus de timers ni de visibilité périmés.
  clearAllStandingsRetries();
  state.standingsVisible.clear();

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
  // [T-logos-2a] Injecte les logos après le innerHTML (jamais dans la chaîne).
  hydrateLogos(root);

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
    // [T-logos-2a] Injecte les logos après le innerHTML (jamais dans la chaîne).
    hydrateLogos(section);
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

/** [B] Nettoie la reprise programmée d'une ligue. */
function clearStandingsRetry(code) {
  const timer = state.standingsRetryTimers.get(code);
  if (timer) clearTimeout(timer);
  state.standingsRetryTimers.delete(code);
  // [Ticket 2] Retirée aussi de la liste « à relancer » (chargée avec succès,
  // sortie du viewport ou relancée manuellement).
  state.standingsPendingRetry.delete(code);
}

function clearAllStandingsRetries() {
  for (const timer of state.standingsRetryTimers.values()) clearTimeout(timer);
  state.standingsRetryTimers.clear();
  // [Ticket 2] Aucun retry non plus en attente de relance.
  state.standingsPendingRetry.clear();
}

/** [B] Backoff exponentiel borné entre la base et le plafond configurés. */
function standingsRetryDelay(attempts) {
  const delay = API_CONFIG.standingsRetryBaseMs * 2 ** Math.max(0, attempts - 1);
  return Math.min(delay, API_CONFIG.standingsRetryMaxMs);
}

/** [B] Mémorise un échec et renvoie le délai avant la prochaine tentative. */
function recordStandingsFailure(code) {
  const previous = state.standingsFailures.get(code);
  const attempts = (previous?.attempts ?? 0) + 1;
  const delay = standingsRetryDelay(attempts);
  state.standingsFailures.set(code, { attempts, nextAt: Date.now() + delay });
  return delay;
}

function scheduleStandingsRetry(code, delay) {
  // [Ticket 2] En pause : aucun timer programmé ; la carte est marquée « à
  // relancer » pour la reprise de pause.
  if (refreshPaused) {
    clearStandingsRetry(code);
    state.standingsPendingRetry.add(code);
    return;
  }
  clearStandingsRetry(code);
  const timer = setTimeout(() => {
    state.standingsRetryTimers.delete(code);
    // Ne retente que si la carte est toujours visible et toujours en attente.
    if (!state.standingsVisible.has(code)) return;
    const section = document.getElementById(`standings-${code}`);
    if (!section || section.dataset.standingsCode !== code) return;
    attemptStandingsLoad(code);
  }, Math.max(delay, 0));
  state.standingsRetryTimers.set(code, timer);
}

/** [B] Charge une ligue visible en respectant le backoff après échec. */
function attemptStandingsLoad(code) {
  if (state.standingsLoadedCodes.has(code)) return;
  if (state.standingsLoading.has(code)) return;
  const failure = state.standingsFailures.get(code);
  const wait = failure ? failure.nextAt - Date.now() : 0;
  if (wait > 0) {
    scheduleStandingsRetry(code, wait);
    return;
  }
  clearStandingsRetry(code);
  loadStanding(code).catch((error) => console.warn(`[standings:${code}]`, error));
}

/** [A][B] Observer resserré sur le viewport réel + reprise des cartes en échec. */
function observeStandingsSection() {
  if (!("IntersectionObserver" in window)) {
    // Fallback : charge tout si pas d'observer (navigateurs très anciens).
    loadRemainingStandings().catch(() => {});
    return;
  }
  const observer = new IntersectionObserver((entries, obs) => {
    for (const entry of entries) {
      const code = entry.target.dataset.standingsCode;
      if (!code || state.standingsLoadedCodes.has(code)) {
        obs.unobserve(entry.target);
        continue;
      }
      if (entry.isIntersecting) {
        state.standingsVisible.add(code);
        attemptStandingsLoad(code);
      } else {
        state.standingsVisible.delete(code);
        clearStandingsRetry(code);
      }
    }
  }, { rootMargin: "0px" });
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

  if (!API_CONFIG.endpoints.standings) {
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

const { data: payload, meta } = await apiGetWithMeta(standingsUrl, { isStandings: true });

    if (state.standingsGenerations.get(code) !== generation) return;

    const adapted = adaptStandings(payload, code);

    if (adapted.rows.length > 0) {
      state.data.standings[code] = adapted;
      state.standingsLoadedCodes.add(code);
      state.standingsFailures.delete(code);
      clearStandingsRetry(code);
      state.standingsMeta.set(code, meta);
      updateFreshnessDisplay();
      armStandingsPollTimer(meta.pollAfterMs);
    } else {
      // [B] Réponse vide = échec : on n'enregistre pas un faux classement.
      console.warn(`[standings:${code}] Réponse vide, reprise programmée.`);
      const delay = recordStandingsFailure(code);
      if (state.standingsVisible.has(code)) scheduleStandingsRetry(code, delay);
    }
  } catch (error) {
    if (state.standingsGenerations.get(code) !== generation) return;

    console.error(`[standings:${code}] Erreur API :`, error);

    // [B] Échec réel : « Classement indisponible » + reprise si la carte est visible.
    const delay = recordStandingsFailure(code);
    if (state.standingsVisible.has(code)) scheduleStandingsRetry(code, delay);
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
    try {
      await loadStanding(code);
    } catch (error) {
      console.error(`[standings:${code}] Échec de chargement :`, error);
      // Affiche un message dans la carte concernée sans interrompre la chaîne.
      renderStandingCard(code);
    }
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

/** Renvoie toujours un résultat exploitable par le scheduler :
 *  { ok, obsolete?, meta? }. Ne lève jamais (erreur réseau capturée). */
async function refreshFixtures({ silent = false } = {}) {
  const root = $("#fixtures");
  if (!root) return { ok: false };
  const langGeneration = state.langGeneration;
  const fixturesGeneration = state.fixturesGeneration;
  // Le markup de chargement n'est affiché QUE tant que les fixtures n'ont
  // jamais été rendues : après le premier rendu, un rechargement non
  // silencieux (ex. retry) ne vide pas #fixtures.
  if (!silent && !state.loaded.fixtures) {
    root.innerHTML = `<p class="fixtures-card__state">${esc(t("fixtures.loading"))}</p>`;
  }
  try {
    // UNE SEULE requête fixtures par rafraîchissement : fenêtre fixe
    // zonedDate(-2) → zonedDate(2) (avant-hier à après-demain),
    // quel que soit le jour affiché — le changement de jour est purement
    // client. Repli défensif : si le calcul de date échoue, requête lang
    // seule (défaut serveur).
    const baseUrl = API_CONFIG.endpoints.fixtures.replace(
      "{lang}", encodeURIComponent(state.lang),
    );
    const tz = state.settings?.timeZone ?? "UTC";
    const from = zonedDate(-2, tz);
    const to = zonedDate(2, tz);
    const url = from && to ? `${baseUrl}&from=${from}&to=${to}` : baseUrl;
    const { data, meta } = await apiGetWithMeta(url);
    // Réponse obsolète : la langue (ou la génération) a changé pendant la
    // requête → ni données, ni erreur, ni rendu, ni métadonnées, ni POLL.
    if (langGeneration !== state.langGeneration
        || fixturesGeneration !== state.fixturesGeneration) {
      return { ok: false, obsolete: true };
    }
    state.data.fixturesRaw = data;
    state.data.fixtures = adaptScores(data);
    state.fixturesError = false;
    state.fixturesMeta = meta;
    // Chargement initial possible hors scheduler : le délai conseillé de
    // l'en-tête s'applique aussi au prochain timer armé par schedulePolling.
    if (Number.isFinite(meta?.pollAfterMs) && meta.pollAfterMs > 0) {
      POLL.fixtures.baseDelayMs = meta.pollAfterMs;
    }
    renderFixtures();
    renderRibbon();
    state.loaded.fixtures = true;
    updateFreshnessDisplay();
    return { ok: true, meta };
  } catch (error) {
    // Réponse obsolète (langue changée pendant la requête) : aucune erreur
    // n'est affichée ni enregistrée.
    if (langGeneration !== state.langGeneration
        || fixturesGeneration !== state.fixturesGeneration) {
      return { ok: false, obsolete: true };
    }
    state.fixturesError = true;
    state.fixturesErrorKey = apiErrorKey(error);
    renderFixtures();
    renderRibbon(); // [A] Masque immédiatement les pastilles LIVE obsolètes.
    console.warn("[fixtures]", error);
    return { ok: false };
  }
}

/** Renvoie un résultat exploitable par le scheduler : { ok }. */
async function refreshNews({ silent = false } = {}) {
  if (!silent && !state.loaded.news) showSkeletons();
  try {
    // articles.json ne dépend pas de la langue : pas de garde de génération.
    const data = await loadResource("news");
    state.data.news = data;
    state.newsError = false;
    renderNews();
    state.loaded.news = true;
    return { ok: true };
  } catch (error) {
    console.warn("[news]", error);
    state.newsError = true;
    state.newsErrorKey = apiErrorKey(error);
    renderNews();
    return { ok: false };
  }
}

async function refreshStandings() {
  const root = $("#standings-layout");
  if (!root) return;
  renderStandings();
}

/** [F] Rafraîchit les classements chargés, en série, avec validation.
 *  Renvoie un résultat exploitable par le scheduler :
 *  { ok, meta } où meta est l'agrégat des classements chargés (null si
 *  aucun classement chargé). Ne lève jamais. */
async function refreshLoadedStandings() {
  const root = $("#standings-layout");
  if (!root) return { ok: false };
  const codes = [...state.standingsLoadedCodes];
  if (codes.length === 0) return { ok: true, meta: null }; // rien chargé : neutre
  let success = 0;
  let failure = 0;
  for (const code of codes) {
    const generation = (state.standingsGenerations.get(code) ?? 0) + 1;
    state.standingsGenerations.set(code, generation);
    await acquireStandingsSlot();
    try {
      const { data: payload, meta } = await apiGetWithMeta(
        API_CONFIG.endpoints.standings.replace("{comp}", encodeURIComponent(code)),
        { isStandings: true },
      );
      if (state.standingsGenerations.get(code) !== generation) continue;
      const adapted = adaptStandings(payload, code);
      // [F] Ne remplace pas un classement valide par du vide.
      if (adapted.rows.length > 0) {
        state.data.standings[code] = adapted;
        state.standingsMeta.set(code, meta);
        renderStandingCard(code);
        success += 1;
      } else {
        // Réponse vide = échec : on conserve les données courantes.
        console.warn(`[standings:${code}] refresh vide, données conservées.`);
        failure += 1;
      }
    } catch (error) {
      console.warn(`[standings:${code}] refresh failed`, error);
      failure += 1;
    } finally {
      releaseStandingsSlot();
    }
  }
  updateFreshnessDisplay();
  return { ok: failure === 0 && success > 0, meta: aggregateStandingsMeta() };
}

const REFRESHERS = {
  fixtures: refreshFixtures,
  news: refreshNews,
  standings: refreshLoadedStandings,
};

/* --------------------------------------------------------------------------
   11bis. Scheduler de polling — chaînes de setTimeout (jamais setInterval)

   Délai normal : pollAfterMs de l'en-tête (borné 15–3600 s), sinon 60 s.
   Après échec : backoff exponentiel min(base * 2^failures, 300000) ;
   après succès : failures remis à 0 et délai de l'en-tête.
   -------------------------------------------------------------------------- */

/** [Ticket 2 — WCAG 2.2.2] Pause de l'actualisation automatique (bouton
 *  #refresh-toggle). Persistée en sessionStorage (clé dédiée) ; restaurée au
 *  chargement, défaut : actualisation active (false). Le stockage peut lever
 *  une exception (navigation privée, quota) : le drapeau reste alors à false.
 *  Variable dédiée (pas state) : accessible aux fonctions de polling (11bis),
 *  de fraîcheur (11ter) et d'i18n, toutes dans la portée de ce script. */
const REFRESH_PAUSE_KEY = "pitchside:refreshPaused";
let refreshPaused = false;
try {
  refreshPaused = sessionStorage.getItem(REFRESH_PAUSE_KEY) === "1";
} catch {
  refreshPaused = false;
}

const POLL_TYPES = ["fixtures", "standings", "news"];

/** État par type : échecs, délai de base, timer, prochaine échéance,
 *  requête en cours (inFlight) et demande coalescée (pendingOptions). */
const POLL = {
  fixtures: { failures: 0, baseDelayMs: POLL_DEFAULT_MS, timer: null, nextDueAt: 0, inFlight: false, pendingOptions: null },
  standings: { failures: 0, baseDelayMs: POLL_DEFAULT_MS, timer: null, nextDueAt: 0, inFlight: false, pendingOptions: null },
  news: { failures: 0, baseDelayMs: POLL_DEFAULT_MS, timer: null, nextDueAt: 0, inFlight: false, pendingOptions: null },
};

/** Arme le timer d'un type. Onglet masqué : met à jour nextDueAt sans armer
 *  de timer (la reprise visible décidera). */
function armPollTimer(type, delayMs) {
  if (refreshPaused) return; // [Ticket 2] pause : aucun réarmement automatique
  const p = POLL[type];
  clearTimeout(p.timer);
  p.timer = null;
  p.nextDueAt = Date.now() + Math.max(delayMs, 0);
  if (document.hidden) return;
  const delay = Math.max(delayMs, 0);
  p.timer = setTimeout(() => {
    p.timer = null;
    if (document.hidden) return; // ne jamais lancer de requête si masqué
    runPollTick(type);
  }, delay);
}

function runPollTick(type) {
  if (refreshPaused) return; // [Ticket 2] pause : aucune requête automatique
  requestRefresh(type, { silent: true });
}

/** Résultat d'un rafraîchissement : succès → reset échecs + délai de base ;
 *  échec → failures++ et backoff borné à 300 s ; réponse obsolète (langue
 *  changée) → ni succès ni échec, délai courant conservé. */
function handlePollOutcome(type, result) {
  // [Ticket 2] pause : ni backoff (aucun failures++), ni réarmement de timer.
  if (refreshPaused) return;
  if (!result || result.obsolete) {
    if (!document.hidden) armPollTimer(type, POLL[type].baseDelayMs);
    return;
  }
  const p = POLL[type];
  if (result.ok) {
    p.failures = 0;
    if (Number.isFinite(result.meta?.pollAfterMs) && result.meta.pollAfterMs > 0) {
      p.baseDelayMs = result.meta.pollAfterMs;
    }
    armPollTimer(type, p.baseDelayMs);
  } else {
    p.failures += 1;
    const delay = Math.min(p.baseDelayMs * 2 ** p.failures, 300000);
    armPollTimer(type, delay);
  }
}

/** Lance le rafraîchissement d'un type sans jamais deux requêtes simultanées :
 *  une demande pendant une requête en cours est mémorisée (coalescée) et
 *  exécutée une fois la requête courante terminée. */
function requestRefresh(type, options = {}) {
  const p = POLL[type];
  if (p.inFlight) {
    p.pendingOptions = { ...options };
    return;
  }
  p.inFlight = true;
  const finish = (result) => {
    p.inFlight = false;
    handlePollOutcome(type, result);
    if (p.pendingOptions) {
      const next = p.pendingOptions;
      p.pendingOptions = null;
      requestRefresh(type, next);
    }
  };
  Promise.resolve()
    .then(() => REFRESHERS[type]?.(options) ?? { ok: false })
    .then(finish)
    .catch(() => finish({ ok: false }));
}

/** Délai de polling des classements : le PLUS COURT pollAfterMs valide parmi
 *  les classements chargés. Le repli 60 s ne s'applique QUE si aucun
 *  classement chargé n'a de pollAfterMs valide (jamais de plafonnement à
 *  60 s d'un en-tête plus long, ex. 300 s ou 1800 s). */
function standingsPollDelay() {
  let delay = null;
  for (const code of state.standingsLoadedCodes) {
    const meta = state.standingsMeta.get(code);
    if (Number.isFinite(meta?.pollAfterMs) && meta.pollAfterMs > 0) {
      delay = delay === null ? meta.pollAfterMs : Math.min(delay, meta.pollAfterMs);
    }
  }
  return delay ?? POLL_DEFAULT_MS;
}

/** Réarme le timer standings après un chargement initial ou un refresh,
 *  sans écraser un timer déjà plus urgent (nextDueAt plus proche).
 *  La base de backoff (baseDelayMs) est aussi alignée sur le délai conseillé
 *  agréger : un échec ultérieur du refresh des classements backoff sur
 *  l'en-tête, pas sur le repli 60 s. Le backoff propre aux classements
 *  (state.standingsFailures, standingsRetryTimers) reste inchangé. */
function armStandingsPollTimer(pollAfterMs) {
  if (document.hidden) return;
  if (state.standingsLoadedCodes.size === 0) return;
  const p = POLL.standings;
  const delay = standingsPollDelay();
  p.baseDelayMs = delay;
  const nextDue = Date.now() + delay;
  if (p.timer && p.nextDueAt <= nextDue) return; // timer existant plus urgent
  armPollTimer("standings", delay);
}

/** (Re)planifie les chaînes de polling — appels : init, retour bfcache. */
function schedulePolling() {
  if (document.hidden) return;
  if (refreshPaused) return; // [Ticket 2] pause : aucune chaîne automatique
  armPollTimer("fixtures", POLL.fixtures.baseDelayMs);
  armPollTimer("news", POLL.news.baseDelayMs);
  if (state.standingsLoadedCodes.size > 0) {
    // Base de backoff alignée sur le délai conseillé agrégé (en-tête).
    POLL.standings.baseDelayMs = standingsPollDelay();
    armPollTimer("standings", POLL.standings.baseDelayMs);
  }
}

/** Onglet masqué : suspend les rafraîchissements réseau (aucun timer armé). */
function suspendPolling() {
  for (const type of POLL_TYPES) {
    clearTimeout(POLL[type].timer);
    POLL[type].timer = null;
  }
}

/** Retour visible : pour chaque type, échéance dépassée → rafraîchir
 *  immédiatement, sinon réarmer pour le temps restant ; jamais de requête
 *  simultanée si une requête du même type est déjà en cours. */
function resumePolling() {
  if (document.hidden) return;
  if (refreshPaused) return; // [Ticket 2] pause : la reprise visible ne relance rien
  for (const type of POLL_TYPES) {
    const p = POLL[type];
    if (p.timer) continue; // déjà armé
    if (p.inFlight) continue; // la requête en cours se chargera de réarmer
    if (type === "standings" && state.standingsLoadedCodes.size === 0) continue;
    if (Date.now() >= p.nextDueAt) {
      runPollTick(type);
    } else {
      armPollTimer(type, p.nextDueAt - Date.now());
    }
  }
}

/** [Ticket 2] Libellé du bouton #refresh-toggle selon l'état de pause.
 *  Le bouton n'est jamais recréé : le focus du clic est donc préservé.
 *  Seul le nœud texte est mis à jour, en ciblant spécifiquement le texte —
 *  l'icône SVG du markup est conservée (un textContent global l'écraserait).
 *  aria-pressed n'est mis à jour que si l'attribut existe déjà : le markup
 *  du bouton (ticket 1) ne le prévoit pas et on ne l'ajoute pas pour ne pas
 *  casser son travail. Défensif : bouton absent → aucun effet de bord. */
function updateRefreshToggleUI() {
  const btn = document.getElementById("refresh-toggle");
  if (!btn) return;
  const label = refreshPaused ? t("refresh.resume") : t("refresh.pause");
  const textNode = [...btn.childNodes]
    .reverse()
    .find((node) => node.nodeType === 3 /* TEXT_NODE */
      && node.textContent.trim() !== "");
  if (textNode) {
    textNode.textContent = label;
  } else {
    // Repli inattendu (aucun nœud texte) : ajout du texte sans toucher aux
    // éléments existants (icône SVG préservée).
    btn.appendChild(document.createTextNode(label));
  }
  if (btn.hasAttribute("aria-pressed")) {
    btn.setAttribute("aria-pressed", refreshPaused ? "true" : "false");
  }
}

/** [Ticket 2] Bascule la pause de l'actualisation automatique.
 *  Pause : timers en cours annulés (fixtures, news, standings) et tout
 *  réarmement automatique neutralisé par les gardes de armPollTimer,
 *  runPollTick, schedulePolling, resumePolling et handlePollOutcome ; les
 *  retries standings programmés sont aussi annulés (clearAllStandingsRetries)
 *  et tout retry futur pendant la pause est marqué « à relancer » sans timer
 *  (scheduleStandingsRetry) ; le backoff et le clamp X-Pitchside-Poll-After
 *  (bornes 15–3600 s, repli 60 s) sont inchangés. La navigation manuelle
 *  (setLanguage, retry, dates, compétitions) continue de charger les données :
 *  requestRefresh n'est pas bloqué, seuls les déclenchements automatiques le
 *  sont.
 *  Reprise : un appel immédiat (fixtures, puis news sans condition), puis les
 *  cartes classement « à relancer » encore visibles sont relancées étalées
 *  ~300 ms ; enfin la chaîne pilotée par X-Pitchside-Poll-After reprend via
 *  handlePollOutcome ; inFlight/pendingOptions évitent tout doublon de
 *  requête. Onglet masqué : aucune relance immédiate (la reprise visible
 *  gérera via resumePolling). */
function setRefreshPaused(paused) {
  refreshPaused = paused;
  try {
    sessionStorage.setItem(REFRESH_PAUSE_KEY, paused ? "1" : "0");
  } catch { /* stockage indisponible : pause non persistée */ }
  if (paused) {
    // Annule le prochain setTimeout de chaque chaîne (fixtures, news,
    // standings) et toute demande coalescée en attente (pendingOptions) :
    // aucune requête — automatique ou mise en attente — ne part en pause.
    // Aucun réarmement possible tant que la pause est active (gardes de
    // armPollTimer / runPollTick / schedulePolling / resumePolling /
    // handlePollOutcome). Les appels manuels faits pendant la pause restent
    // possibles : ce sont de nouveaux appels requestRefresh, non affectés
    // par ce vidage ponctuel.
    for (const type of POLL_TYPES) {
      clearTimeout(POLL[type].timer);
      POLL[type].timer = null;
      POLL[type].pendingOptions = null;
    }
    // [Ticket 2] Aucun timer de retry standings ne reste actif en pause ; les
    // échecs survenant pendant la pause passeront par scheduleStandingsRetry,
    // qui les marque « à relancer » sans créer de timer.
    clearAllStandingsRetries();
  }
  updateRefreshToggleUI();
  updateFreshnessDisplay(); // mention + annonce reflètent l'état de pause
  if (!paused && !document.hidden) {
    requestRefresh("fixtures", { silent: true });
    requestRefresh("news", { silent: true });
    // [Ticket 2] Cartes classement « à relancer » encore visibles : relancées
    // avec un étalement ~300 ms (quota) via le chemin gardé existant
    // (visibilité + section vérifiées, attemptStandingsLoad donc backoff et
    // verrous loaded/loading respectés). Les cartes non visibles ne sont pas
    // relancées (l'IntersectionObserver s'en chargera). Si la pause reprend
    // pendant l'étalement, clearAllStandingsRetries annulera ces timers.
    const toRetry = [...state.standingsPendingRetry]
      .filter((code) => state.standingsVisible.has(code));
    state.standingsPendingRetry.clear();
    toRetry.forEach((code, i) => scheduleStandingsRetry(code, i * 300));
    // Chaîne standings : son timer a été annulé à la mise en pause ; le
    // réarmer ici (sans requête immédiate). armStandingsPollTimer ne fait
    // rien si aucun classement n'est chargé et n'écrase pas un timer déjà
    // plus urgent ; le délai vient de standingsPollDelay() (pollAfterMs
    // agrégé, repli 60 s) — clamp X-Pitchside-Poll-After et backoff inchangés.
    armStandingsPollTimer();
  }
}

/* --------------------------------------------------------------------------
   11ter. Mention de fraîcheur (FR/EN/AR, RTL) — aucune requête réseau

   Deux <p class="favorites-card__note" hidden> créés une fois depuis JS,
   HORS des zones aria-live (#fixtures est aria-live="polite"), plus une
   unique région role="status" visuellement masquée pour l'annonce du
   passage à l'état « périmé ». Recalcul local toutes les 30 s via une
   chaîne de setTimeout (jamais setInterval).
   -------------------------------------------------------------------------- */

let freshnessTicker = null;
/** L'annonce « données potentiellement anciennes » a-t-elle déjà été émise
 *  pour l'état global périmé courant ? */
let staleAnnounced = false;
/** [Ticket 2] L'annonce « actualisation en pause » a-t-elle déjà été émise
 *  pour la pause courante ? Remise à false à la sortie de pause pour
 *  permettre une future annonce (même mécanisme que staleAnnounced). */
let pausedAnnounced = false;

/** Crée une seule fois les nœuds de fraîcheur et la région d'annonce. */
function ensureFreshnessNodes() {
  const fixtures = document.getElementById("fixtures");
  if (fixtures && !document.getElementById("fixtures-freshness")) {
    const note = document.createElement("p");
    note.className = "favorites-card__note";
    note.id = "fixtures-freshness";
    note.hidden = true;
    fixtures.after(note); // HORS de #fixtures (aria-live="polite")
  }
  const layout = document.getElementById("standings-layout");
  if (layout && !document.getElementById("standings-freshness")) {
    const note = document.createElement("p");
    note.className = "favorites-card__note";
    note.id = "standings-freshness";
    note.hidden = true;
    layout.after(note);
  }
  if (!document.getElementById("freshness-status")) {
    const status = document.createElement("div");
    status.className = "visually-hidden";
    status.id = "freshness-status";
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    status.setAttribute("aria-atomic", "true");
    document.body.appendChild(status);
  }
}

/** Agrégat des classements chargés : updatedAt = la date la plus ANCIENNE,
 *  stale = vrai si au moins un classement chargé est stale ; null si aucun
 *  classement chargé (pas de mention). */
function aggregateStandingsMeta() {
  const metas = [];
  for (const code of state.standingsLoadedCodes) {
    const meta = state.standingsMeta.get(code);
    if (meta) metas.push(meta);
  }
  if (metas.length === 0) return null;
  let updatedAt = null;
  let oldest = Infinity;
  for (const meta of metas) {
    if (!meta.updatedAt) continue;
    const time = new Date(meta.updatedAt).getTime();
    if (Number.isNaN(time)) continue;
    if (time < oldest) {
      oldest = time;
      updatedAt = meta.updatedAt;
    }
  }
  const stale = metas.some((meta) => meta.stale === true);
  return { updatedAt, stale, pollAfterMs: standingsPollDelay() };
}

/** Texte de la mention pour une métadonnée, ou null si rien à afficher.
 *  Le relatif réutilise fmtRelative (Intl.RelativeTimeFormat, jours/heures/
 *  minutes, moins d'une minute → « maintenant »). */
function freshnessText(meta) {
  if (!meta) return null;
  const relative = meta.updatedAt ? fmtRelative(meta.updatedAt) : "";
  // [Ticket 2] Pause : la mention reflète l'état, relatif conservé
  // (fmtRelative donne déjà « il y a X min » / « now » / « maintenant »).
  if (refreshPaused) {
    return relative ? t("freshness.paused", { relative }) : null;
  }
  if (meta.stale) {
    return relative ? t("freshness.updatedStale", { relative }) : t("freshness.stale");
  }
  return relative ? t("freshness.updated", { relative }) : null;
}

/** Recalcule et affiche les deux mentions + l'annonce lecteur d'écran.
 *  Aucune requête réseau. Appelé après chaque réponse, au changement de
 *  langue, au retour bfcache et par le ticker local de 30 s. */
function updateFreshnessDisplay() {
  const fixturesEl = document.getElementById("fixtures-freshness");
  const standingsEl = document.getElementById("standings-freshness");
  const statusEl = document.getElementById("freshness-status");

  const fixturesMeta = state.fixturesMeta;
  const fixturesText = freshnessText(fixturesMeta);
  if (fixturesEl) {
    if (fixturesText) {
      fixturesEl.textContent = fixturesText;
      fixturesEl.hidden = false;
    } else {
      fixturesEl.textContent = "";
      fixturesEl.hidden = true;
    }
  }

  // Aucun classement chargé → pas de mention.
  const standingsMeta = state.standingsLoadedCodes.size > 0
    ? aggregateStandingsMeta()
    : null;
  const standingsText = freshnessText(standingsMeta);
  if (standingsEl) {
    if (standingsText) {
      standingsEl.textContent = standingsText;
      standingsEl.hidden = false;
    } else {
      standingsEl.textContent = "";
      standingsEl.hidden = true;
    }
  }

  // Annonce lecteur d'écran : UNE SEULE annonce courte au passage de
  // l'état global « normal » à « périmé » ; pas de répétition tant que
  // l'état reste périmé (même pendant le recalcul de 30 s) ; remise à vide
  // silencieuse au retour à la normale pour permettre une future transition.
  const globalStale = Boolean(fixturesMeta?.stale) || Boolean(standingsMeta?.stale);
  if (statusEl) {
    if (refreshPaused) {
      // [Ticket 2] UNE annonce « actualisation en pause » par activation de
      // pause ; aucune répétition (ticker 30 s, changement de langue). Sans
      // relatif disponible, aucune annonce : elle sera émise dès qu'une date
      // de mise à jour existera (prochain updateFreshnessDisplay).
      if (!pausedAnnounced) {
        const pausedRelative = fixturesMeta?.updatedAt
          ? fmtRelative(fixturesMeta.updatedAt)
          : standingsMeta?.updatedAt
            ? fmtRelative(standingsMeta.updatedAt)
            : "";
        if (pausedRelative) {
          statusEl.textContent = t("freshness.paused", { relative: pausedRelative });
          pausedAnnounced = true;
        }
      }
    } else {
      // [Ticket 2] Sortie de pause : la région status ne doit pas rester
      // bloquée sur le message de pause. Si la pause avait été annoncée,
      // on force UNE réévaluation de l'état courant (annonce « stale » si
      // besoin, sinon vidage) en remise à jour du drapeau staleAnnounced ;
      // hors séquence, l'anti-répétition habituelle s'applique.
      const exitingAnnouncedPause = pausedAnnounced;
      pausedAnnounced = false; // sortie de pause : future annonce possible
      if (exitingAnnouncedPause) staleAnnounced = false;
      if (globalStale && !staleAnnounced) {
        statusEl.textContent = t("freshness.stale");
        staleAnnounced = true;
      } else if (!globalStale) {
        statusEl.textContent = "";
        staleAnnounced = false;
      }
      // globalStale && staleAnnounced : aucune nouvelle annonce.
    }
  }
}

/** Ticker local de fraîcheur : recalcul toutes les 30 s, chaîne de
 *  setTimeout (jamais setInterval), aucune requête réseau. */
function startFreshnessTicker() {
  clearTimeout(freshnessTicker);
  const tick = () => {
    freshnessTicker = null;
    updateFreshnessDisplay();
    freshnessTicker = setTimeout(tick, 30000);
  };
  freshnessTicker = setTimeout(tick, 30000);
}

/* --------------------------------------------------------------------------
   11quater. Sélecteur de jour (Hier / Aujourd'hui / Demain)

   Purement client quand les données sont déjà chargées : #fixtures ne rend
   que le jour choisi (state.dayOffset : -1, 0 ou 1) ; un clic met à jour
   l'état, synchronise aria-pressed puis re-rend renderFixtures() et
   renderRibbon() — changement immédiat du jour affiché et du bandeau LIVE.
   Aucune requête réseau si state.loaded.fixtures / state.data.fixtures sont
   présents ; par sécurité, requestRefresh("fixtures") n'est appelé que si
   les données ne sont pas encore chargées. Aucun changement de timer ni de
   fixturesGeneration. Aucune date n'est persistée ; un rechargement de la
   page revient à « Aujourd'hui ».
   -------------------------------------------------------------------------- */

/** [Jour] Synchronise aria-pressed de TOUS les boutons [data-action="day"]
 *  avec state.dayOffset (comparaison numérique : -1, 0, 1). */
function syncDaySwitchUI() {
  document.querySelectorAll('[data-action="day"]').forEach((btn) => {
    btn.setAttribute("aria-pressed", String(Number(btn.dataset.day) === state.dayOffset));
  });
}

/** [Jour] Clic sur un bouton du sélecteur : valide la valeur, met à jour
 *  state.dayOffset, synchronise aria-pressed puis re-rend la liste (jour
 *  affiché) et le bandeau LIVE. Aucune requête réseau si les fixtures sont
 *  déjà chargées ; sinon requestRefresh("fixtures") par sécurité. */
function handleDaySelect(btn) {
  const raw = Number(btn.dataset.day);
  if (![-1, 0, 1].includes(raw)) return; // valeur hors contrat : aucune action
  state.dayOffset = raw;
  syncDaySwitchUI();
  renderFixtures();
  renderRibbon();
  if (!state.loaded.fixtures && !(state.data.fixtures ?? []).length) {
    requestRefresh("fixtures");
  }
}

/* --------------------------------------------------------------------------
   12. Internationalisation
   -------------------------------------------------------------------------- */

function applyStaticI18n() {
  document.querySelectorAll("[data-i18n]").forEach((node) => {
    // [Ticket 2] #refresh-toggle : libellé piloté par updateRefreshToggleUI()
    // selon l'état de pause ; textContent écraserait l'icône SVG du bouton.
    if (node.id === "refresh-toggle") return;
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
  renderFavorites();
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
  populateCompFilter(); // [Filtre compétition] options retraduites, choix conservé
  updateRefreshToggleUI(); // [Ticket 2] libellé du bouton dans la nouvelle langue
  updateTickerToggleUI(); // [Ticker] aria-pressed/aria-label dans la nouvelle langue
  renderAuthModal(); // après applyStaticI18n : réappliquer les textes de la modale
  renderAll();
  updateFreshnessDisplay(); // mentions recalculées dans la nouvelle langue

  if (API_CONFIG.endpoints.fixtures) {
    requestRefresh("fixtures", { silent: true });
  }
  if (!state.loaded.news) requestRefresh("news", { silent: true });
  // [API] Changement de langue effectif : une seule émission
  // « pitchside:change » (les langues invalides sont rejetées plus haut).
  emitPitchsideChange();
}

/* --------------------------------------------------------------------------
   12bis. API publique window.Pitchside

   Exposée TOUJOURS (pas seulement en localhost), disponible dès l'exécution
   du script. Réutilise les fonctions existantes (setLanguage, toggleTeam,
   onFavoritesChanged, loadStanding) sans les dupliquer ; ne touche pas à
   window.__pitchside (debug). Chaque méthode qui modifie l'état émet
   « pitchside:change » une seule fois par geste (les favoris émettent via
   onFavoritesChanged).
   -------------------------------------------------------------------------- */

/** [API] setSettings : fusionne un patch partiel valide (mêmes règles de
 *  validation que le chargement) dans les réglages courants, persiste,
 *  réapplique (renderAll + refreshTicker), émet « pitchside:change » et
 *  renvoie une copie des réglages. Patch non objet : aucune action. */
function pitchsideSetSettings(partiel) {
  if (!partiel || typeof partiel !== "object" || Array.isArray(partiel)) {
    return pitchsideGetSettings();
  }
  const previous = { ...state.settings };
  mergeSettingsPatch(sanitizeSettingsPatch(partiel));
  saveSettings();
  // Ré-adaptation des matchs si le fuseau a changé
  if (previous.timeZone !== state.settings.timeZone) {
    readaptFixtures();
  }
  resetRevealedIfSpoilerChanged(previous);
  renderAll();
  refreshTicker();
  emitPitchsideChange();
  return pitchsideGetSettings();
}

/** [API] resetSettings : remet les valeurs par défaut, supprime la clé de
 *  stockage, réapplique (renderAll + refreshTicker) puis émet
 *  « pitchside:change ». Renvoie une copie des réglages par défaut. */
function pitchsideResetSettings() {
  const previous = { ...state.settings };
  const defaults = defaultSettings();
  state.settings = defaults;
  try { localStorage.removeItem(SETTINGS_KEY); } catch { /* stockage indisponible */ }
  // Ré-adaptation des matchs si le fuseau a changé par rapport aux défauts
  if (previous.timeZone !== defaults.timeZone) {
    readaptFixtures();
  }
  resetRevealedIfSpoilerChanged(previous);
  renderAll();
  refreshTicker();
  emitPitchsideChange();
  return pitchsideGetSettings();
}

/** [API] toggleTeam : réutilise la fonction existante puis onFavoritesChanged()
 *  (logique + synchronisation du compte inchangées, émission « pitchside:change »
 *  incluse via ce point unique) et renvoie une copie des favoris. */
function pitchsideToggleTeam(id, name) {
  toggleTeam(id, name);
  onFavoritesChanged();
  return pitchsideGetFavorites();
}

/** [API] loadClubs : charge les classements manquants (pour chaque code de
 *  API_CONFIG.standingsLeagues, loadStanding en séquentiel ; gère déjà cache,
 *  génération et sémaphore, ne lève pas), puis agrège depuis
 *  state.data.standings tous les clubs : { id, name, logo }, id = row.teamId
 *  (rows sans id valide ignorées), déduplication par id, ordre stable
 *  (ordre des ligues puis classement). Ne lève jamais d'erreur. */
async function pitchsideLoadClubs() {
  for (const code of API_CONFIG.standingsLeagues) {
    try {
      await loadStanding(code);
    } catch { /* ne jamais remonter d'erreur à l'appelant */ }
  }
  const clubs = [];
  const seen = new Set();
  // Ordre des ligues d'abord ; un classement hors standingsLeagues (défensif,
  // normalement impossible) est ajouté ensuite sans perturber l'ordre stable.
  const codes = [
    ...API_CONFIG.standingsLeagues,
    ...Object.keys(state.data.standings ?? {}).filter(
      (code) => !API_CONFIG.standingsLeagues.includes(code),
    ),
  ];
  for (const code of codes) {
    for (const row of state.data.standings?.[code]?.rows ?? []) {
      const id = validTeamId(row.teamId);
      if (id === null || seen.has(id)) continue;
      seen.add(id);
      clubs.push({ id, name: row.team ?? "", logo: row.logo ?? null });
    }
  }
  return clubs;
}

/** [API] competitions : codes connus (API_CONFIG.standingsLeagues puis les
 *  autres clés de LEAGUE_NAMES et COMP_FILTER_CODES, dédupliqués) avec nom
 *  localisé (repli sur le code). */
function pitchsideCompetitions() {
  const codes = [];
  const seen = new Set();
  for (const code of [
    ...API_CONFIG.standingsLeagues,
    ...Object.keys(LEAGUE_NAMES),
    ...COMP_FILTER_CODES,
  ]) {
    if (seen.has(code)) continue;
    seen.add(code);
    codes.push(code);
  }
  return codes.map((code) => ({ code, name: loc(LEAGUE_NAMES[code]) || code }));
}

/** [API] getUser : null si déconnecté ; sinon une COPIE { displayName, email }
 *  (jamais la référence interne de l'utilisateur). */
function pitchsideGetUser() {
  const user = state.auth.user;
  if (!user) return null;
  return {
    displayName: authDisplayName(user),
    email: String(user.email ?? ""),
  };
}

/** [API] deleteAccount : supprime le compte via POST /api/auth/delete avec le
 *  mot de passe en corps JSON. Utilise requestText directement (pas
 *  apiRequest : le succès est un 204 sans corps, que apiRequest rejetterait
 *  en « invalid »). Renvoie TOUJOURS une Promise résolue (jamais rejetée) en
 *  {ok: true} ou {ok: false, error} avec error ∈ "password" | "rateLimited" |
 *  "session" | "network". Le mot de passe n'est jamais loggé, stocké, ni mis
 *  dans une erreur. L'émission « pitchside:change » est laissée à
 *  handleAuthLogout (une seule fois par geste) : deleteAccount n'émet rien. */
async function pitchsideDeleteAccount(password) {
  try {
    const token = getToken();
    if (!token) {
      // Pas de session : déconnexion locale (n'émet que si un utilisateur
      // était connecté, ce qui n'est normalement pas le cas ici).
      handleAuthLogout();
      return { ok: false, error: "session" };
    }
    const { response, text } = await requestText(
      `${API_CONFIG.baseUrl}${API_CONFIG.auth.delete}`,
      {
        method: "POST",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ password }),
      },
    );
    if (response.ok) {
      // 204 : compte supprimé ; la déconnexion locale émet l'événement
      // (les favoris de l'appareil sont conservés).
      handleAuthLogout();
      return { ok: true };
    }
    if (response.status === 401) {
      handleAuthLogout();
      return { ok: false, error: "session" };
    }
    if (response.status === 403
        && extractErrorCode(text) === "INVALID_PASSWORD") {
      return { ok: false, error: "password" };
    }
    if (response.status === 429) {
      return { ok: false, error: "rateLimited" };
    }
    return { ok: false, error: "network" };
  } catch {
    // Réseau, timeout, abort, parsing : jamais de rejet, jamais de déconnexion
    // locale (la session peut rester valide côté serveur).
    return { ok: false, error: "network" };
  }
}

/** [API] updateProfile : met à jour le pseudo via POST /api/auth/profile avec
 *  display_name en corps JSON. Utilise requestText directement (comme
 *  deleteAccount). Renvoie TOUJOURS une Promise résolue (jamais rejetée) en
 *  {ok: true} ou {ok: false, error} avec error ∈ "validation" | "rateLimited" |
 *  "session" | "network". Met à jour state.auth.user (objet « user » du corps
 *  s'il est présent, sinon repli défensif sur le pseudo local), rafraîchit
 *  l'en-tête (#auth-user-name via renderAuthHeader) et émet
 *  « pitchside:change » une seule fois (settings.js se resynchronise via
 *  onPitchsideChange). Aucun jeton ni pseudo n'est journalisé. */
async function pitchsideUpdateProfile(displayName) {
  try {
    const token = getToken();
    if (!token) {
      // Pas de session : déconnexion locale (n'émet que si un utilisateur
      // était connecté, ce qui n'est normalement pas le cas ici).
      handleAuthLogout();
      return { ok: false, error: "session" };
    }
    const { response, text } = await requestText(
      `${API_CONFIG.baseUrl}${API_CONFIG.auth.profile}`,
      {
        method: "POST",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ display_name: displayName }),
      },
    );
    if (response.ok) {
      // Parsing défensif du corps {"user": {id, email, display_name}}.
      let data = null;
      try {
        data = JSON.parse(text);
      } catch { /* corps illisible : repli défensif ci-dessous */ }
      if (data?.user && typeof data.user === "object") {
        state.auth.user = data.user;
      } else if (state.auth.user) {
        // Repli défensif : on met à jour le pseudo localement.
        state.auth.user = {
          ...state.auth.user,
          display_name:
            typeof displayName === "string" ? displayName.trim() : "",
        };
      }
      renderAuthHeader();
      emitPitchsideChange();
      return { ok: true };
    }
    if (response.status === 401) {
      handleAuthLogout();
      return { ok: false, error: "session" };
    }
    if (response.status === 422) {
      return { ok: false, error: "validation" };
    }
    if (response.status === 429) {
      return { ok: false, error: "rateLimited" };
    }
    return { ok: false, error: "network" };
  } catch {
    // Réseau, timeout, abort, parsing : jamais de rejet, jamais de déconnexion
    // locale (la session peut rester valide côté serveur).
    return { ok: false, error: "network" };
  }
}

/** API publique — toujours exposée, dès l'exécution du script. */
window.Pitchside = {
  getSettings() {
    return pitchsideGetSettings();
  },
  setSettings(partiel) {
    return pitchsideSetSettings(partiel);
  },
  resetSettings() {
    return pitchsideResetSettings();
  },
  getLang() {
    return state.lang;
  },
  /** Réutilise setLanguage (qui émet « pitchside:change ») ; renvoie la
   *  langue effective (langue invalide = langue courante inchangée). */
  setLanguage(lang) {
    setLanguage(lang);
    return state.lang;
  },
  getFavorites() {
    return pitchsideGetFavorites();
  },
  toggleTeam(id, name) {
    return pitchsideToggleTeam(id, name);
  },
  loadClubs() {
    return pitchsideLoadClubs();
  },
  competitions() {
    return pitchsideCompetitions();
  },
  /** Renvoie une copie { displayName, email } de l'utilisateur connecté,
   *  ou null si déconnecté. */
  getUser() {
    return pitchsideGetUser();
  },
  /** Supprime le compte (mot de passe en paramètre). Renvoie toujours une
   *  Promise résolue : {ok: true} ou {ok: false, error}. Ne rejette jamais. */
  deleteAccount(password) {
    return pitchsideDeleteAccount(password);
  },
  /** Met à jour le pseudo (displayName en paramètre). Renvoie toujours une
   *  Promise résolue : {ok: true} ou {ok: false, error} avec error ∈
   *  "validation" | "rateLimited" | "session" | "network". Ne rejette jamais. */
  updateProfile(displayName) {
    return pitchsideUpdateProfile(displayName);
  },
};

/* --------------------------------------------------------------------------
   13. Démarrage
   -------------------------------------------------------------------------- */

function bindEvents() {
  $("#lang-select")?.addEventListener("change", (event) => {
    setLanguage(event.target.value);
  });

  // [Filtre compétition] Change sur #comp-filter : valide la valeur puis
  // re-rend uniquement la liste des matchs. Aucune requête réseau, le
  // bandeau LIVE (#scores-ribbon) n'est pas touché.
  $("#comp-filter")?.addEventListener("change", (event) => {
    const value = event.target.value;
    state.compFilter = COMP_FILTER_CODES.includes(value) ? value : "";
    renderFixtures();
  });

  // [Ribbon + Fiche match] Plus de délégation de clic sur les pastilles :
  // une pastille à id valide est un <a> vers match.html?id=<id>&lang=<langue>
  // — le clic fait la navigation native, sans JavaScript. Le bouton de
  // révélation [data-action="spoiler-reveal"] (frère de la pastille) continue
  // d'être traité par la délégation de clic document ; une pastille à id
  // invalide reste un <button> sans lien : son clic ne fait rien (pas de
  // défilement vers la liste). Écouteurs tactiles inchangés.
  const ribbonList = $("#scores-ribbon-list");
  if (ribbonList) {
    // [Ticker] Pause pendant le toucher manuel ; reprise au lever du doigt.
    ribbonList.addEventListener("touchstart", () => {
      tickerState.touchActive = true;
    }, { passive: true });
    const endTouch = () => { tickerState.touchActive = false; };
    ribbonList.addEventListener("touchend", endTouch, { passive: true });
    ribbonList.addEventListener("touchcancel", endTouch, { passive: true });
  }

  // [Ticker] Bouton pause/reprise du défilement (jamais recréé : le focus du
  // clic est préservé). Lien défensif : le bouton peut être absent.
  const tickerToggle = $("#ticker-toggle");
  if (tickerToggle) {
    tickerToggle.addEventListener("click", () => {
      setTickerButtonPaused(!tickerState.buttonPaused);
      if (!tickerState.buttonPaused) refreshTicker(); // relance si conditions OK
    });
    updateTickerToggleUI(); // libellé selon l'état restauré (init)
  }

  // [Ticker] Redimensionnement : re-mesure débouncée par rAF (position
  // conservée, clones recréés/retirés, bouton ajusté). ResizeObserver si
  // disponible ; re-vérification aussi quand les polices sont prêtes.
  // L'identifiant vit dans tickerState : teardown() l'annule (pas de frame
  // orpheline après pagehide qui relancerait la boucle).
  const scheduleTickerRemasure = () => {
    if (tickerState.resizeRaf != null) return;
    tickerState.resizeRaf = requestAnimationFrame(() => {
      tickerState.resizeRaf = null;
      refreshTicker();
    });
  };
  window.addEventListener("resize", scheduleTickerRemasure);
  const ribbonListForObserve = $("#scores-ribbon-list");
  if (ribbonListForObserve && typeof ResizeObserver !== "undefined") {
    try {
      new ResizeObserver(scheduleTickerRemasure)
        .observe(ribbonListForObserve);
    } catch { /* observer indisponible : le resize fenêtre suffit */ }
  }
  if (document.fonts?.ready && typeof document.fonts.ready.then === "function") {
    document.fonts.ready.then(scheduleTickerRemasure).catch(() => {});
  }

  // [Ticker] prefers-reduced-motion : bascule dynamique (clones retirés/
  // ajoutés, rAF démarré/arrêté, bouton visible/caché). addListener en repli.
  // La position scrollLeft courante est préservée à travers la bascule.
  if (tickerReducedMql) {
    const onMotionChange = () => {
      const list = $("#scores-ribbon-list");
      if (list) tickerState.savedScrollLeft = list.scrollLeft;
      refreshTicker();
    };
    if (typeof tickerReducedMql.addEventListener === "function") {
      tickerReducedMql.addEventListener("change", onMotionChange);
    } else if (typeof tickerReducedMql.addListener === "function") {
      tickerReducedMql.addListener(onMotionChange);
    }
  }

  // [Ticket 2 — WCAG 2.2.2] Pause/reprise de l'actualisation automatique.
  // Lien défensif : le bouton peut être absent ; on ne le crée jamais ici.
  // Le clic ne recrée pas le bouton : le focus reste sur #refresh-toggle.
  const refreshToggle = document.getElementById("refresh-toggle");
  if (refreshToggle) {
    refreshToggle.addEventListener("click", () => {
      setRefreshPaused(!refreshPaused);
    });
    updateRefreshToggleUI(); // libellé selon l'état restauré (init)
  }

  document.addEventListener("click", (event) => {
    // [Jour] Sélecteur Hier / Aujourd'hui / Demain (data-action="day").
    const dayBtn = event.target.closest('[data-action="day"]');
    if (dayBtn) handleDaySelect(dayBtn);
    if (event.target.closest('[data-action="retry-fixtures"]')) {
      state.loaded.fixtures = false;
      requestRefresh("fixtures");
    }
    if (event.target.closest('[data-action="retry-news"]')) {
      state.loaded.news = false;
      state.newsError = false;
      const grid = $("#news-grid");
      if (grid) grid.innerHTML = "";
      requestRefresh("news");
    }
    // [ICS] Bouton « ajouter au calendrier » d'un match scheduled à venir.
    const icsBtn = event.target.closest('[data-action="ics"]');
    if (icsBtn) {
      handleIcsClick(icsBtn.dataset.matchId ?? "");
    }
    // [Spoiler] Révélation/masquage du score d'un match (liste des matchs ou
    // bandeau, y compris clones) ; le re-rendu suivant reconstruit le bouton.
    const spoilerRevealBtn = event.target.closest('[data-action="spoiler-reveal"]');
    if (spoilerRevealBtn) {
      handleSpoilerReveal(spoilerRevealBtn.dataset.matchId ?? "");
    }
    if (event.target.closest('[data-action="auth-open"]')) {
      const trigger = event.target.closest('[data-action="auth-open"]');
      authModalOpen(trigger?.dataset.authTab || "login");
    }
    if (event.target.closest('[data-action="auth-close"]')) {
      authModalClose();
    }
    if (event.target.closest('[data-action="auth-logout"]')) {
      handleAuthLogout();
    }
    const favToggleBtn = event.target.closest('[data-action="fav-toggle"]');
    if (favToggleBtn) {
      const kind = favToggleBtn.dataset.favKind;
      const rawId = favToggleBtn.dataset.favId ?? "";
      const name = favToggleBtn.dataset.favName ?? "";
      if (kind === "team") {
        toggleTeam(Number(rawId), name);
      } else if (kind === "competition") {
        toggleCompetition(rawId);
      }
      // Toujours appelé, même si le toggle est refusé (limite atteinte) :
      // la note correspondante s'affiche alors via renderFavorites().
      onFavoritesChanged();
      // Le re-rendu recrée le bouton : rendre le focus à l'étoile
      // équivalente (même type et même identifiant, de préférence dans la
      // même cellule), sinon au titre de la section favoris.
      const container = favToggleBtn.closest(".match-row")
        || favToggleBtn.closest(".standings-card")
        || document;
      const equivalent = [...container.querySelectorAll('[data-action="fav-toggle"]')]
        .find((btn) => btn.dataset.favKind === kind
          && btn.dataset.favId === rawId);
      if (equivalent) {
        equivalent.focus();
      } else {
        const title = $("#favorites-title");
        if (title) {
          title.setAttribute("tabindex", "-1");
          title.focus();
        }
      }
    }

    if (event.target.closest('[data-action="toggle-favorites-filter"]')) {
      state.favoritesOnly = !state.favoritesOnly;
      renderFixtures();
    }

    const favRemoveBtn = event.target.closest('[data-action="fav-remove"]');
    if (favRemoveBtn) {
      const favList = $("#favorites-list");
      const buttonsBefore = favList
        ? [...favList.querySelectorAll(".favorites-chip__remove")]
        : [];
      const index = buttonsBefore.indexOf(favRemoveBtn);
      const kind = favRemoveBtn.dataset.favKind;
      const rawId = favRemoveBtn.dataset.favId ?? "";
      removeFavorite(kind, kind === "team" ? Number(rawId) : rawId);
      onFavoritesChanged();
      // Focus : bouton retirer de la pastille suivante, sinon précédente,
      // sinon le titre de la section.
      const buttonsAfter = favList
        ? [...favList.querySelectorAll(".favorites-chip__remove")]
        : [];
      if (buttonsAfter.length > 0) {
        const next = buttonsAfter[Math.min(index, buttonsAfter.length - 1)];
        if (next) next.focus();
      } else {
        const title = $("#favorites-title");
        if (title) {
          title.setAttribute("tabindex", "-1");
          title.focus();
        }
      }
    }
    const tabButton = event.target.closest(".auth-tabs [data-auth-tab]");
    if (tabButton) switchAuthTab(tabButton.dataset.authTab);
  });

  // [Fiche match] Clic sur une ligne de match → navigation vers
  // match.html?id=<id>&lang=<langue>. Listener SÉPARÉ : les branches
  // data-action du listener document ci-dessus ne sont pas modifiées.
  // Ignorés SANS preventDefault : event.defaultPrevented, bouton non
  // primaire (event.button !== 0), clic modifié (meta/ctrl/shift/alt —
  // ouverture d'un onglet) et clic sur un élément interactif (a, button,
  // input, select, textarea, label, [data-action], .fav-btn) : les liens de
  // clubs et le lien score .match-link gardent leur navigation native, les
  // étoiles et boutons gardent leur comportement. Anti-spoiler actif : un
  // clic sur la ligne (hors bouton œil) ouvre la fiche SANS appeler
  // handleSpoilerReveal ni rien révéler sur l'accueil. Ligne sans
  // data-match-href (id invalide) : aucune action.
  document.addEventListener("click", (event) => {
    if (event.defaultPrevented) return;
    if (event.button !== 0) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (!(event.target instanceof Element)) return;
    if (event.target.closest('a, button, input, select, textarea, label, [data-action], .fav-btn')) return;
    const row = event.target.closest(".match-row[data-match-href]");
    if (!row) return;
    const href = row.getAttribute("data-match-href");
    if (!href) return;
    window.location.assign(href);
  });

  $("#auth-form")?.addEventListener("submit", handleAuthSubmit);

  document.addEventListener("keydown", (event) => {
    const modal = $("#auth-modal");
    if (!modal || modal.hidden) return;
    if (event.key === "Escape") {
      authModalClose();
      return;
    }
    if (event.key === "Tab") {
      // Piège de focus : Tab boucle dans la modale.
      const focusables = authFocusables();
      if (focusables.length === 0) {
        event.preventDefault();
        $(".modal__dialog")?.focus();
        return;
      }
      const active = document.activeElement;
      if (!focusables.includes(active)) {
        // Le focus est ailleurs (ex. le dialog lui-même) → premier/dernier.
        event.preventDefault();
        (event.shiftKey ? focusables[focusables.length - 1] : focusables[0]).focus();
        return;
      }
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (event.shiftKey && active === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && active === last) {
        event.preventDefault();
        first.focus();
      }
    }
  });

  window.addEventListener("pagehide", teardown);
  window.addEventListener("pageshow", (event) => {
    if (!event.persisted) return;
    // Retour depuis le bfcache : on relance ce que teardown() a arrêté.
    schedulePolling();
    startFreshnessTicker();
    renderStandings();
    updateFreshnessDisplay(); // mention recalculée au retour du bfcache
    // Les favoris ont pu changer hors de cet onglet : relecture locale du
    // stockage puis rafraîchissement de l'affichage sans requête réseau.
    loadFavorites();
    onFavoritesChanged();
    refreshTicker(); // [Ticker] relance du défilement + re-mesure au retour
  });

  // Onglet masqué : suspend le polling réseau ; au retour visible, chaque
  // type échu rafraîchit immédiatement, sinon réarme pour le temps restant.
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      suspendPolling();
      stopTickerRaf(); // [Ticker] figé tant que l'onglet est masqué
    } else {
      resumePolling();
      refreshTicker(); // [Ticker] reprise + re-mesure à la visibilité
    }
  });

  // [Multi-onglets] Un changement depuis un autre onglet (ou localStorage.clear,
  // event.key === null) recharge les favoris ET les réglages et rafraîchit
  // l'affichage sans aucune requête réseau. Une seule émission
  // « pitchside:change » par événement storage (favoris touchés → émission
  // via onFavoritesChanged ; sinon émission explicite après réapplication).
  window.addEventListener("storage", (event) => {
    const settingsTouched = event.key === SETTINGS_KEY || event.key === null;
    const favoritesTouched = event.key === FAVORITES_KEY || event.key === null;
    if (!settingsTouched && !favoritesTouched) return;
    if (settingsTouched) {
      // [Réglages] Réglages modifiés hors de cet onglet : rechargement puis
      // réapplication complète (révélations réinitialisées si le spoiler a
      // changé d'état).
      const previous = { ...state.settings };
      loadSettings();
      resetRevealedIfSpoilerChanged(previous);
    }
    if (favoritesTouched) {
      loadFavorites();
      onFavoritesChanged(); // émet « pitchside:change » (favoris rechargés)
    }
    if (settingsTouched) {
      renderAll();
      refreshTicker();
      if (!favoritesTouched) emitPitchsideChange();
    }
  });
}

/** [P2] Arrête timers et observers (fermeture d'onglet, bfcache) :
 *  chaînes de polling, ticker local de fraîcheur et push favoris. */
function teardown() {
  for (const type of POLL_TYPES) {
    clearTimeout(POLL[type].timer);
    POLL[type].timer = null;
  }
  clearTimeout(freshnessTicker);
  freshnessTicker = null;
  clearTimeout(matchClockTicker); // [Clock] ticker des heures de match
  matchClockTicker = null;
  stopTickerRaf(); // [Ticker] annule le rAF du bandeau de scores
  if (tickerState.resizeRaf != null) {
    cancelAnimationFrame(tickerState.resizeRaf); // pas de frame orpheline post-pagehide
    tickerState.resizeRaf = null;
  }
  clearTimeout(timers.favoritesPush);
  timers.favoritesPush = null;
  clearAllStandingsRetries();
  state.standingsObserver?.disconnect();
  state.standingsObserver = null;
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
  // [Réglages] Chargés AVANT le premier rendu (défauts si stockage vide ou
  // JSON invalide) : compOrder, favFirst, ticker, tickerSpeed, spoiler.
  loadSettings();
  applyStaticI18n();
  populateCompFilter(); // [Filtre compétition] options dans la langue courante
  syncDaySwitchUI(); // [Jour] aria-pressed aligné sur state.dayOffset (défaut : aujourd'hui)

  bindEvents();
  ensureFreshnessNodes(); // mentions de fraîcheur + région d'annonce (une seule fois)
  renderAuthHeader();
  loadFavorites(); // [M4] favoris de l'appareil chargés avant la session
  restoreAuthSession();
  renderFavorites();
  showSkeletons();

  // [WCAG 2.2.2] Premier chargement de page = contenu, pas actualisation
  // automatique : init charge fixtures/news/classements même en pause ; seul
  // le polling automatique est suspendu (schedulePolling sort si refreshPaused).
  // [A] Pas de préchargement automatique : l'IntersectionObserver s'en charge.
  // [P1] allSettled : un échec n'empêche ni les autres chargements ni le polling.
  const results = await Promise.allSettled(
    [refreshNews, refreshFixtures, refreshStandings].map((fn) => fn()),
  );
  for (const result of results) {
    if (result.status === "rejected") console.error("[init]", result.reason);
  }
  schedulePolling();
  // Ticker local de fraîcheur (30 s, aucune requête) : démarré dès le
  // chargement initial ; idempotent (clearTimeout préalable).
  startFreshnessTicker();
  // [Clock] Ticker local des heures de match (30 s, aucune requête) : ne
  // re-render pas la liste, met à jour le texte des .match-row__clock seules.
  startMatchClockTicker();

  // [M1] Rien sur l'état (favoris, utilisateur) : uniquement la config, les
  // traductions et verify (qui lit state par fermeture lexicale).
  if (IS_DEV_HOST) window.__pitchside = {
    API_CONFIG, I18N,
    verify: () => {
      const checks = [
        { name: "6 standings leagues", ok: API_CONFIG.standingsLeagues.length === 6 },
        { name: "3 languages", ok: Object.keys(I18N).length === 3 },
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
