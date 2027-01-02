/* ==========================================================================
   Pitchside — team.js
   Page « Fiche du club » (team.html?id=<entier>&lang=fr|en|ar).
   Contrat API (backend existant, non modifié) :
     GET /api/teams/{id}                          → détail du club
     GET /api/teams/{id}/matches?lang=fr|en|ar    → matchs du jour à +60 j
     GET /api/teams/{id}/results?lang=fr|en|ar    → derniers résultats (max 4)
   Conventions réutilisées de js/app.js : API_CONFIG (même base/timeout),
   localStorage "pitchside.lang", fuseau utilisateur (UTC | device | IANA),
   classes .logo / .match-row / .fixtures-card / .cal-btn / .team-link, logique ICS déléguée
   à js/ics.js. Anti-spoiler identique à js/match.js (réglage strict
   localStorage "pitchside.settings".spoiler === true, bouton unique
   data-action="toggle-spoiler", scores masqués sans aucun chiffre dans le
   DOM). Sécurité : rendu 100 % DOM (createElement / textContent /
   setAttribute), aucun innerHTML avec des données API.
   ========================================================================== */

(function () {
  "use strict";

  /* --------------------------------------------------------------------------
     1. Configuration (même base et même timeout que js/app.js)
     -------------------------------------------------------------------------- */

  const IS_LOCAL_HOST =
    window.location.hostname === "localhost" ||
    window.location.hostname === "127.0.0.1";

  const API_BASE = IS_LOCAL_HOST
    ? "http://localhost:8000"
    : "https://football-website-production.up.railway.app";

  const TIMEOUT_MS = 10000;
  const STORAGE_KEY = "pitchside.lang";
  const SETTINGS_KEY = "pitchside.settings";
  const LOCALES = { fr: "fr-FR", en: "en-GB", ar: "ar-EG-u-nu-latn" };
  const VALID_LANGS = new Set(["fr", "en", "ar"]);
  /** Décalages fixes admis : "Etc/GMT-3" désigne GMT+3 (signe inversé IANA). */
  const GMT_OFFSET_ZONE = /^Etc\/GMT(-([1-9]|1[0-4])|\+([1-9]|1[0-2]))$/;

  /** Plafond natif setTimeout (~24,85 jours) : au-delà, on rearme en tranches. */
  const MAX_TIMEOUT_MS = 2147483000;

  /** Contrats d'affichage : 4 résultats max, 3 prochains matchs max. Les statuts
   *  « terminés » sont exclus des prochains matchs (même ensemble que
   *  RESULTS_STATUSES du backend). */
  const RESULTS_LIMIT = 4;
  const UPCOMING_LIMIT = 3;
  const FINISHED_STATUSES = new Set(["FINISHED", "AWARDED"]);

  /* --------------------------------------------------------------------------
     2. Traductions (FR / EN / AR complètes)
     -------------------------------------------------------------------------- */

  const I18N = {
    fr: {
      "meta.title": "Pitchside — Fiche du club",
      "meta.description": "Fiche du club : effectif, prochains matchs et derniers résultats.",
      "a11y.skip": "Aller au contenu",
      "brand.tag": "FOOTBALL",
      "actions.langLabel": "Langue",
      "nav.home": "Accueil",
      "nav.back": "Retour à l'accueil",
      "nav.aria": "Navigation principale",
      "team.title": "Fiche du club",
      "team.squadTitle": "Effectif",
      "matches.title": "Prochains matchs",
      "team.loading": "Chargement de la fiche du club…",
      "team.squadLoading": "Chargement de l'effectif…",
      "matches.loading": "Chargement des matchs…",
      "team.invalidId": "Identifiant d'équipe invalide. L'adresse doit contenir un numéro d'équipe valide, par exemple team.html?id=64.",
      "team.notFound": "Équipe introuvable.",
      "team.error": "Impossible de charger la fiche du club.",
      "matches.error": "Impossible de charger les matchs.",
      "team.retry": "Réessayer",
      "team.squadEmpty": "Effectif indisponible pour le moment.",
      "matches.empty": "Aucun match à venir dans les 60 prochains jours.",
      "results.title": "Derniers résultats",
      "results.loading": "Chargement des résultats…",
      "results.error": "Impossible de charger les résultats.",
      "results.empty": "Aucun résultat disponible pour le moment.",
      "team.shortName": "Nom court",
      "team.country": "Pays",
      "team.founded": "Fondation",
      "team.stadium": "Stade",
      "team.colors": "Couleurs",
      "team.coach": "Entraîneur",
      "team.website": "Site officiel",
      "status.scheduled": "À venir",
      "status.liveShort": "En direct",
      "status.live": "En direct",
      "status.liveMinute": "En direct {m}'",
      "status.ht": "MT",
      "status.ht.full": "Mi-temps",
      "status.ft": "Terminé",
      "status.ft.full": "Terminé",
      "status.postponed": "Reporté",
      "status.cancelled": "Annulé",
      "status.abandoned": "Abandonné",
      "status.suspended": "Suspendu",
      "status.interrupted": "Interrompu",
      "score.pens": "t.a.b.",
      "team.addCalendar": "Ajouter {home} - {away} au calendrier",
      "spoiler.show": "Afficher les scores",
      "spoiler.hide": "Masquer les scores",
      "spoiler.hidden": "Score masqué",
      "api.network": "Serveur injoignable. Vérifie ta connexion.",
      "api.timeout": "Le serveur met trop de temps à répondre.",
      "api.client": "Requête refusée par le serveur.",
      "api.server": "Erreur du serveur. Réessaie dans un instant.",
      "api.invalidResponse": "Réponse invalide du serveur.",
      "footer.note": "Pitchside — fiches de clubs, effectifs et prochains matchs.",
      "footer.privacy": "Confidentialité",
      "footer.legal": "Mentions légales",
      "footer.logos": "Les logos et écussons appartiennent à leurs propriétaires respectifs. Pitchside n'est affilié à aucun club, ligue ou compétition.",
      "footer.aria": "Liens de pied de page",
    },
    en: {
      "meta.title": "Pitchside — Club profile",
      "meta.description": "Club profile: squad, upcoming matches and latest results.",
      "a11y.skip": "Skip to content",
      "brand.tag": "FOOTBALL",
      "actions.langLabel": "Language",
      "nav.home": "Home",
      "nav.back": "Back to home",
      "nav.aria": "Main navigation",
      "team.title": "Club profile",
      "team.squadTitle": "Squad",
      "matches.title": "Upcoming matches",
      "team.loading": "Loading club profile…",
      "team.squadLoading": "Loading squad…",
      "matches.loading": "Loading matches…",
      "team.invalidId": "Invalid team ID. The address must contain a valid team number, for example team.html?id=64.",
      "team.notFound": "Team not found.",
      "team.error": "Could not load the club profile.",
      "matches.error": "Could not load the matches.",
      "team.retry": "Retry",
      "team.squadEmpty": "Squad unavailable for now.",
      "matches.empty": "No matches in the next 60 days.",
      "results.title": "Latest results",
      "results.loading": "Loading results…",
      "results.error": "Could not load the results.",
      "results.empty": "No results available for now.",
      "team.shortName": "Short name",
      "team.country": "Country",
      "team.founded": "Founded",
      "team.stadium": "Stadium",
      "team.colors": "Colors",
      "team.coach": "Coach",
      "team.website": "Official website",
      "status.scheduled": "Upcoming",
      "status.liveShort": "LIVE",
      "status.live": "Live",
      "status.liveMinute": "Live {m}'",
      "status.ht": "HT",
      "status.ht.full": "Half-time",
      "status.ft": "FT",
      "status.ft.full": "Full time",
      "status.postponed": "Postponed",
      "status.cancelled": "Cancelled",
      "status.abandoned": "Abandoned",
      "status.suspended": "Suspended",
      "status.interrupted": "Interrupted",
      "score.pens": "pens",
      "team.addCalendar": "Add {home} - {away} to calendar",
      "spoiler.show": "Show scores",
      "spoiler.hide": "Hide scores",
      "spoiler.hidden": "Score hidden",
      "api.network": "Server unreachable. Check your connection.",
      "api.timeout": "The server is taking too long to respond.",
      "api.client": "Request rejected by the server.",
      "api.server": "Server error. Try again in a moment.",
      "api.invalidResponse": "Invalid server response.",
      "footer.note": "Pitchside — club profiles, squads and upcoming matches.",
      "footer.privacy": "Privacy",
      "footer.legal": "Legal notice",
      "footer.logos": "Logos and crests belong to their respective owners. Pitchside is not affiliated with any club, league or competition.",
      "footer.aria": "Footer links",
    },
    ar: {
      "meta.title": "Pitchside — ملف النادي",
      "meta.description": "ملف النادي: التشكيلة والمباريات القادمة وأحدث النتائج.",
      "a11y.skip": "الانتقال إلى المحتوى",
      "brand.tag": "كرة القدم",
      "actions.langLabel": "اللغة",
      "nav.home": "الرئيسية",
      "nav.back": "العودة إلى الرئيسية",
      "nav.aria": "التنقل الرئيسي",
      "team.title": "ملف النادي",
      "team.squadTitle": "التشكيلة",
      "matches.title": "المباريات القادمة",
      "team.loading": "جارٍ تحميل ملف النادي…",
      "team.squadLoading": "جارٍ تحميل التشكيلة…",
      "matches.loading": "جارٍ تحميل المباريات…",
      "team.invalidId": "معرّف الفريق غير صالح. يجب أن يحتوي العنوان على رقم فريق صحيح، مثال: team.html?id=64",
      "team.notFound": "النادي غير موجود.",
      "team.error": "تعذّر تحميل ملف النادي.",
      "matches.error": "تعذّر تحميل المباريات.",
      "team.retry": "إعادة المحاولة",
      "team.squadEmpty": "التشكيلة غير متاحة حاليًا.",
      "matches.empty": "لا توجد مباريات قادمة خلال الستين يومًا القادمة.",
      "results.title": "أحدث النتائج",
      "results.loading": "جارٍ تحميل النتائج…",
      "results.error": "تعذّر تحميل النتائج.",
      "results.empty": "لا توجد نتائج متاحة حاليًا.",
      "team.shortName": "الاسم المختصر",
      "team.country": "الدولة",
      "team.founded": "التأسيس",
      "team.stadium": "الملعب",
      "team.colors": "الألوان",
      "team.coach": "المدرب",
      "team.website": "الموقع الرسمي",
      "status.scheduled": "قادمة",
      "status.liveShort": "مباشر",
      "status.live": "المباراة جارية الآن",
      "status.liveMinute": "الدقيقة {m}",
      "status.ht": "استراحة",
      "status.ht.full": "استراحة بين الشوطين",
      "status.ft": "انتهت",
      "status.ft.full": "انتهت المباراة",
      "status.postponed": "مؤجلة",
      "status.cancelled": "ملغاة",
      "status.abandoned": "متروكة",
      "status.suspended": "معلّقة",
      "status.interrupted": "مقطوعة",
      "score.pens": "ض.ج",
      "team.addCalendar": "أضف {home} - {away} إلى التقويم",
      "spoiler.show": "إظهار النتائج",
      "spoiler.hide": "إخفاء النتائج",
      "spoiler.hidden": "النتيجة مخفية",
      "api.network": "تعذّر الوصول إلى الخادم. تحقق من اتصالك.",
      "api.timeout": "الخادم يستغرق وقتًا طويلاً في الرد.",
      "api.client": "رفض الخادم الطلب.",
      "api.server": "خطأ في الخادم. حاول مجددًا بعد قليل.",
      "api.invalidResponse": "استجابة غير صالحة من الخادم.",
      "footer.note": "Pitchside — ملفات الأندية والتشكيلات والمباريات القادمة.",
      "footer.privacy": "الخصوصية",
      "footer.legal": "الإعلانات القانونية",
      "footer.logos": "الشعارات تعود إلى أصحابها المحترمين. Pitchside غير منتسب إلى أي نادٍ أو دوري أو بطولة.",
      "footer.aria": "روابط تذييل الصفحة",
    },
  };

  /* --------------------------------------------------------------------------
     3. État & utilitaires
     -------------------------------------------------------------------------- */

  const state = {
    lang: "fr",
    teamId: null,          // entier sûr > 0 lu depuis ?id=, sinon null
    generation: 0,         // ignore les réponses obsolètes (changement de langue)
    team: null,            // détail du club (objet) ou null
    matches: null,         // prochains matchs non terminés (max 3) ou null
    results: { status: null, list: [], reasonKey: null },
    // status : "loading" | "ok" | "error" | null ; reasonKey : clé i18n d'erreur
    spoilerActive: false,  // réglage « pitchside.settings ».spoiler === true
    revealed: false,       // révélation en mémoire (non persistée)
    timeZone: "UTC",       // fuseau utilisateur : "UTC" | "device" | nom IANA
  };

  /** Statut API (MAJUSCULES) → clé interne (même sémantique que js/app.js). */
  const STATUS_MAP = {
    SCHEDULED: "scheduled",
    TIMED: "scheduled",
    IN_PLAY: "live",
    PAUSED: "ht",
    FINISHED: "ft",
    POSTPONED: "postponed",
    CANCELLED: "cancelled",
    ABANDONED: "abandoned",
    SUSPENDED: "suspended",
    INTERRUPTED: "interrupted",
  };

  const STATUS_LABEL_KEYS = {
    scheduled: "status.scheduled",
    live: "status.live",
    ht: "status.ht",
    ft: "status.ft",
    postponed: "status.postponed",
    cancelled: "status.cancelled",
    abandoned: "status.abandoned",
    suspended: "status.suspended",
    interrupted: "status.interrupted",
  };

  /** Nom de club résolu via PitchsideClubs.name (mirror de match.js).
   *  Reçoit l'id (peut être null) et le nom reçu du backend.
   *  Renvoie le nom résolu (arabe si lang==="ar", sinon français) ou le fallback. */
  function clubDisplayName(teamId, receivedName) {
    return window.PitchsideClubs?.name(teamId, receivedName, state.lang) ?? receivedName;
  }

  /** Vérifie si un texte contient des caractères arabes.
   *  Utilisé pour décider d'isoler en LTR (bdi dir="ltr") UNIQUEMENT en arabe
   *  et SI le texte ne contient PAS de caractères arabes. */
  function hasArabicChars(text) {
    return /[\u0600-\u06FF]/.test(String(text ?? ""));
  }

  const $ = (sel) => document.querySelector(sel);

  /** Traduit une clé ; vars remplace les jetons {nom} (comme js/app.js). */
  function t(key, vars) {
    const value = I18N[state.lang]?.[key] ?? I18N.en[key] ?? key;
    if (!vars) return value;
    let out = String(value);
    for (const [name, replacement] of Object.entries(vars)) {
      out = out.split(`{${name}}`).join(String(replacement ?? ""));
    }
    return out;
  }

  /** Élément DOM minimal (aucun innerHTML nulle part dans ce fichier). */
  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = String(text);
    return node;
  }

  /** Valeur texte ou tiret de repli (« — ») quand absente. */
  function textOrDash(value) {
    if (value == null) return "—";
    const text = String(value).trim();
    return text === "" ? "—" : text;
  }

  /** [4] Normalise une valeur numérique (string, number, null) → number | null. */
  function toNumber(value) {
    if (value === null || value === undefined || value === "") return null;
    const n = Number(value);
    return Number.isFinite(n) ? n : null;
  }

  /** URL http(s) uniquement (site officiel, logos). */
  function isHttpUrl(value) {
    return typeof value === "string" && /^https?:\/\//i.test(value);
  }

  /** Entier sûr strictement positif (ids d'équipe / de match) sinon null. */
  function safePositiveId(value) {
    const n = toNumber(value);
    if (n === null || !Number.isSafeInteger(n) || n <= 0) return null;
    return n;
  }

  /** Chaîne valide pour ?id= : entiers strictement positifs, entier sûr. */
  function readTeamId() {
    const raw = new URLSearchParams(window.location.search).get("id");
    if (typeof raw !== "string" || !/^\d+$/.test(raw)) return null;
    const n = Number(raw);
    if (!Number.isSafeInteger(n) || n <= 0) return null;
    return n;
  }

  /** Langue : ?lang= valide > localStorage "pitchside.lang" valide > "fr". */
  function resolveLang() {
    const requested = new URLSearchParams(window.location.search).get("lang");
    if (VALID_LANGS.has(requested)) return requested;
    let saved = null;
    try { saved = localStorage.getItem(STORAGE_KEY); } catch { saved = null; }
    if (VALID_LANGS.has(saved)) return saved;
    return "fr";
  }

  /** Réglage anti-spoiler : actif seulement si spoiler === true (booléen
   *  strict). localStorage et JSON.parse en try/catch : jamais d'erreur. */
  function readSpoilerSetting() {
    try {
      const raw = localStorage.getItem(SETTINGS_KEY);
      if (!raw) return false;
      const parsed = JSON.parse(raw);
      return !!parsed && typeof parsed === "object" && parsed.spoiler === true;
    } catch {
      return false;
    }
  }

  /** Fuseau horaire utilisateur : lit localStorage[SETTINGS_KEY].timeZone.
   *  Valeurs autorisées : "UTC", "device", "Etc/GMT±N". "device" = fuseau du navigateur.
   *  JSON invalide, clé absente, stockage indisponible, valeur invalide → "UTC". */
  function readTimeZoneSetting() {
    try {
      const raw = localStorage.getItem(SETTINGS_KEY);
      if (!raw) return "UTC";
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") return "UTC";
      const tz = parsed.timeZone;
      if (typeof tz !== "string") return "UTC";
      return tz === "device" || GMT_OFFSET_ZONE.test(tz) ? tz : "UTC";
    } catch {
      return "UTC";
    }
  }

  /** Instant du coup d'envoi (ms epoch) : timestamp (secondes) puis date ISO. */
  function matchKickoffMs(match) {
    const ts = toNumber(match?.timestamp);
    if (ts !== null) {
      const ms = ts * 1000;
      if (Number.isFinite(ms)) return ms;
    }
    if (typeof match?.date === "string" && match.date !== "") {
      const parsed = Date.parse(match.date);
      if (Number.isFinite(parsed)) return parsed;
    }
    return null;
  }

  /** Millisecondes de kickoff pour le tri (repli 0 si indisponible). */
  function kickoffSortMs(match) {
    const ms = matchKickoffMs(match);
    return Number.isFinite(ms) ? ms : 0;
  }

  /** Renvoie le timeZone pour Intl : undefined si "device" (fuseau hôte/navigateur),
   *  sinon le nom IANA (ex: "Africa/Casablanca", "UTC", etc.). */
  function zonedTimeZone() {
    const tz = state.timeZone;
    if (tz === "device") return undefined;
    return tz;
  }

  /** Heure HH:mm dans le fuseau utilisateur (chiffres latins en ar). */
  function formatZonedTime(date) {
    try {
      return new Intl.DateTimeFormat(LOCALES[state.lang], {
        timeZone: zonedTimeZone(),
        hour: "2-digit", minute: "2-digit", hour12: false,
      }).format(date);
    } catch {
      return "";
    }
  }

  /** Date lisible (jour mois) dans le fuseau utilisateur. */
  function formatZonedDate(date) {
    try {
      return new Intl.DateTimeFormat(LOCALES[state.lang], {
        timeZone: zonedTimeZone(),
        weekday: "short", day: "numeric", month: "short",
      }).format(date);
    } catch {
      return "";
    }
  }

  /** Libellé « heure de l'appareil » par langue. */
  const TZ_DEVICE_LABELS = { fr: "heure de l'appareil", en: "device time", ar: "وقت الجهاز" };

  /** Libellé du fuseau courant : « GMT », « GMT+3 », « GMT−5 » ou heure de l'appareil. */
  function tzLabel() {
    if (state.timeZone === "device") {
      return TZ_DEVICE_LABELS[state.lang] ?? TZ_DEVICE_LABELS.en;
    }
    const offset = /^Etc\/GMT([+-])(\d+)$/.exec(state.timeZone);
    if (!offset) return "GMT";
    return `GMT${offset[1] === "-" ? "+" : "\u2212"}${offset[2]}`;
  }

  /** Un match « a un score » si les deux scores sont numériques non null. */
  function matchHasScore(match) {
    return (
      toNumber(match?.home_score) !== null && toNumber(match?.away_score) !== null
    );
  }

  /** URL d'une page de match (id numérique validé + langue encodée). */
  function matchUrl(id) {
    return `match.html?id=${id}&lang=${encodeURIComponent(state.lang)}`;
  }

  /** URL d'une page de club (id numérique validé + langue encodée). */
  function teamUrl(id) {
    return `team.html?id=${id}&lang=${encodeURIComponent(state.lang)}`;
  }

  /* --------------------------------------------------------------------------
     4. Logos (mêmes conventions que js/app.js : .logo .logo--sm/--lg,
        repli initiales, aucune image de joueur)
     -------------------------------------------------------------------------- */

  const LOGO_SIZES = { sm: 24, md: 32, lg: 48 };

  function logoHue(name) {
    const text = String(name ?? "");
    let sum = 0;
    for (let i = 0; i < text.length; i += 1) sum += text.charCodeAt(i);
    return sum % 360;
  }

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

  function logoFallback(name) {
    const span = el("span", "logo__fallback");
    span.setAttribute("aria-hidden", "true");
    span.textContent = logoInitials(name);
    span.style.background = `hsl(${logoHue(name)}, 55%, 28%)`;
    return span;
  }

  /** Logo (http(s) valide uniquement) ou repli initiales ; ne lève jamais. */
  function renderLogo(url, name, size = "sm") {
    const sizeKey = Object.prototype.hasOwnProperty.call(LOGO_SIZES, size)
      ? size
      : "sm";
    const px = LOGO_SIZES[sizeKey];

    const wrap = el("span", `logo logo--${sizeKey}`);

    if (isHttpUrl(url)) {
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
        img.replaceWith(logoFallback(name));
      }, { once: true });
      wrap.appendChild(img);
    } else {
      wrap.appendChild(logoFallback(name));
    }
    return wrap;
  }

  /* --------------------------------------------------------------------------
     5. Couche API (timeout 10 s, erreurs typées, génération anti-course)
     -------------------------------------------------------------------------- */

  class ApiError extends Error {
    constructor(kind) {
      super(kind);
      this.name = "ApiError";
      /** network | timeout */
      this.kind = kind;
    }
  }

  async function fetchJson(url) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
    try {
      const response = await fetch(url, {
        signal: controller.signal,
        headers: { Accept: "application/json" },
      });
      const text = await response.text();
      let data = null;
      try {
        data = text.trim() ? JSON.parse(text) : null;
      } catch {
        data = null; // corps non JSON : jamais planter
      }
      return { status: response.status, data };
    } catch (error) {
      if (error?.name === "AbortError") throw new ApiError("timeout");
      throw new ApiError("network");
    } finally {
      clearTimeout(timer);
    }
  }

  /** Clé i18n d'un code HTTP d'erreur (502/503 → erreur fournisseur). */
  function httpReasonKey(status) {
    if (status >= 500) return "api.server";
    return "api.client";
  }

  /** Clé i18n d'une erreur réseau/timeout. */
  function errorReasonKey(error) {
    if (error?.kind === "network") return "api.network";
    if (error?.kind === "timeout") return "api.timeout";
    return "api.invalidResponse";
  }

  /* --------------------------------------------------------------------------
     6. Rendu — états (chargement / invalide / introuvable / erreur / vide)
     -------------------------------------------------------------------------- */

  function renderLoading(container, key) {
    container.textContent = "";
    const p = el("p", "fixtures-card__state", t(key));
    p.setAttribute("role", "status");
    container.appendChild(p);
  }

  function renderNotice(container, key) {
    container.textContent = "";
    const p = el("p", "fixtures-card__state fixtures-card__state--error", t(key));
    p.setAttribute("role", "alert");
    container.appendChild(p);
  }

  function renderEmpty(container, key) {
    container.textContent = "";
    const p = el("p", "fixtures-card__state", t(key));
    p.setAttribute("role", "status");
    container.appendChild(p);
  }

  function renderError(container, messageKey, reasonKey) {
    container.textContent = "";
    const p = el("p", "fixtures-card__state fixtures-card__state--error");
    p.setAttribute("role", "alert");
    p.textContent = `${t(messageKey)} ${t(reasonKey)} `;
    const retry = el("button", "btn btn--ghost", t("team.retry"));
    retry.type = "button";
    retry.dataset.action = "retry";
    retry.style.marginInlineStart = "8px";
    p.appendChild(retry);
    container.appendChild(p);
  }

  /* --------------------------------------------------------------------------
     7. Rendu — fiche du club
     -------------------------------------------------------------------------- */

  function addDetailRow(list, label, valueNode) {
    const li = document.createElement("li");
    // Style inline minimal (indispensable) : les valeurs longues (URL, noms)
    // passent à la ligne au lieu de déborder à 320 px. overflow-wrap étant
    // hérité, un seul endroit suffit pour la ligne et ses enfants.
    li.style.overflowWrap = "anywhere";
    const b = document.createElement("b");
    b.textContent = `${label} : `;
    li.appendChild(b);
    li.appendChild(valueNode);
    list.appendChild(li);
  }

  function colorsText(colors) {
    if (Array.isArray(colors)) {
      const parts = colors
        .map((c) => (c == null ? "" : String(c).trim()))
        .filter(Boolean);
      return parts.length ? parts.join(", ") : "—";
    }
    return textOrDash(colors);
  }

  function coachText(team) {
    const coach = team?.coach == null ? "" : String(team.coach).trim();
    const nationality =
      team?.coach_nationality == null ? "" : String(team.coach_nationality).trim();
    if (!coach) return "—";
    return nationality ? `${coach} (${nationality})` : coach;
  }

  function renderTeam(team) {
    const teamCard = $("#team-card");
    if (!teamCard) return;
    teamCard.textContent = "";

    const teamId = safePositiveId(team.id);
    const resolvedName = clubDisplayName(teamId, team.name ?? "");

    const head = el("div", "standings-card__head");
    head.style.overflowWrap = "anywhere"; // noms longs : retour à la ligne
    head.appendChild(renderLogo(team.logo ?? null, team.name ?? "", "lg"));
    const nameBox = document.createElement("div");
    nameBox.style.minWidth = "0";
    nameBox.appendChild(el("h2", "standings-card__title", textOrDash(resolvedName)));
    head.appendChild(nameBox);
    teamCard.appendChild(head);

    // Titre de page dynamique : nom résolu (suit les changements de langue)
    document.title = `${textOrDash(resolvedName)} — Pitchside`;

    const list = el("ul");
    list.setAttribute("role", "list");

    addDetailRow(list, t("team.country"), document.createTextNode(textOrDash(team.country)));

    const shortName = team.short_name == null ? "" : String(team.short_name).trim();
    if (shortName && shortName !== String(team.name ?? "")) {
      addDetailRow(list, t("team.shortName"), document.createTextNode(shortName));
    }

    const founded = toNumber(team.founded);
    addDetailRow(
      list,
      t("team.founded"),
      document.createTextNode(founded !== null ? String(founded) : textOrDash(team.founded)),
    );

    addDetailRow(list, t("team.stadium"), document.createTextNode(textOrDash(team.stadium)));
    addDetailRow(list, t("team.colors"), document.createTextNode(colorsText(team.colors)));
    addDetailRow(list, t("team.coach"), document.createTextNode(coachText(team)));

    if (isHttpUrl(team.website)) {
      const link = el("a", null, team.website);
      link.href = team.website;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      addDetailRow(list, t("team.website"), link);
    }

    teamCard.appendChild(list);
  }

  function renderSquad(squad) {
    const squadCard = $("#squad-card");
    if (!squadCard) return;
    squadCard.textContent = "";

    if (!Array.isArray(squad) || squad.length === 0) {
      renderEmpty(squadCard, "team.squadEmpty");
      return;
    }

    const list = el("ul");
    list.setAttribute("role", "list");
    for (const player of squad) {
      if (!player || typeof player !== "object") continue;
      const li = document.createElement("li");
      li.style.overflowWrap = "anywhere";
      const name = el("b", null, textOrDash(player.name));
      li.appendChild(name);
      const meta = el(
        "span",
        null,
        ` · ${textOrDash(player.position)} · ${textOrDash(player.nationality)}`,
      );
      li.appendChild(meta);
      list.appendChild(li);
    }
    squadCard.appendChild(list);
  }

  /* --------------------------------------------------------------------------
     8. Rendu — matchs et résultats (liste .match-row, pas de .table)
     -------------------------------------------------------------------------- */

  /** Timers de retrait des boutons calendrier au coup d'envoi.
   *  Map bouton → { timer, kickoffMs }. Nettoyés à chaque re-rendu. */
  const kickoffTimers = new Map();

  function clearKickoffTimers() {
    for (const entry of kickoffTimers.values()) clearTimeout(entry.timer);
    kickoffTimers.clear();
  }

  /** Planifie le retrait du bouton quand le kickoff est atteint. Le délai
   *  pouvant dépasser le plafond setTimeout (~24,85 j), on rearme en tranches. */
  function scheduleKickoffRemoval(btn, kickoffMs) {
    const arm = () => {
      const remaining = kickoffMs - Date.now();
      if (remaining <= 0) {
        btn.remove();
        kickoffTimers.delete(btn);
        return;
      }
      const slice = Math.min(remaining, MAX_TIMEOUT_MS);
      const timer = setTimeout(() => {
        kickoffTimers.delete(btn);
        arm();
      }, slice);
      kickoffTimers.set(btn, { timer, kickoffMs });
    };
    arm();
  }

  /** Re-vérifie les boutons présents (retour d'onglet, focus) et retire ceux
   *  dont le kickoff est passé. */
  function revalidateKickoffButtons() {
    document.querySelectorAll(".cal-btn[data-kickoff-ms]").forEach((btn) => {
      const ms = Number(btn.dataset.kickoffMs);
      if (Number.isFinite(ms) && ms <= Date.now()) {
        const entry = kickoffTimers.get(btn);
        if (entry) {
          clearTimeout(entry.timer);
          kickoffTimers.delete(btn);
        }
        btn.remove();
      }
    });
  }

  /** Libellé de statut : status_label du backend (déjà localisé) en priorité,
   *  sinon libellé traduit de secours selon le code statut. */
  function matchStatusLabel(match, internalStatus) {
    const rawLabel =
      typeof match.status_label === "string" ? match.status_label.trim() : "";
    if (rawLabel) return rawLabel;
    if (internalStatus && STATUS_LABEL_KEYS[internalStatus]) {
      return t(STATUS_LABEL_KEYS[internalStatus]);
    }
    return typeof match.status === "string" && match.status
      ? match.status
      : t("status.scheduled");
  }

  function ltrBdi(text, extraStyle) {
    const bdi = document.createElement("bdi");
    bdi.setAttribute("dir", "ltr");
    bdi.textContent = text;
    if (extraStyle) bdi.style.cssText = extraStyle;
    return bdi;
  }

  /** Cellule club : logo + nom. Lien .team-link vers team.html UNIQUEMENT si
   *  allowTeamLink et id entier sûr > 0 ; sinon simple texte non cliquable.
   *  Le nom AFFICHÉ est résolu via PitchsideClubs.name (suit les changements de langue).
   *  renderLogo reçoit le nom BRUT (initiales + couleur inchangées). */
  function buildTeamCell(match, side, allowTeamLink) {
    const isHome = side === "home";
    const rawName = isHome ? match.home_team : match.away_team;
    const logo = isHome ? match.home_logo : match.away_logo;
    const teamId = safePositiveId(isHome ? match.home_team_id : match.away_team_id);
    const displayName = clubDisplayName(teamId, rawName ?? "");

    const cell = el("div", `match-row__team match-row__team--${side}`);
    const inner = document.createDocumentFragment();
    if (isHome) {
      inner.appendChild(renderLogo(logo ?? null, rawName ?? "", "sm"));
      inner.appendChild(el("span", "match-row__team-name", textOrDash(displayName)));
    } else {
      inner.appendChild(el("span", "match-row__team-name", textOrDash(displayName)));
      inner.appendChild(renderLogo(logo ?? null, rawName ?? "", "sm"));
    }

    if (allowTeamLink && teamId !== null) {
      const link = el("a", "team-link");
      link.href = teamUrl(teamId);
      link.appendChild(inner);
      cell.appendChild(link);
    } else {
      cell.appendChild(inner);
    }
    return cell;
  }

  /** Cellule score : score isolé LTR (+ t.a.b. le cas échéant), ou heure seule
   *  pour un match à venir sans score, ou « Score masqué » (anti-spoiler).
   *  Aucun chiffre dans le DOM quand les scores sont masqués (les tirs au but
   *  sont masqués avec le score). */
  function buildScoreCell(data) {
    const cell = el("div", "match-row__score");
    const {
      hasScore, hasPenalties, homeScore, awayScore,
      homePenalties, awayPenalties, isUpcomingNoScore, kickoffMs, hideScores,
    } = data;

    if (hasScore) {
      if (hideScores) {
        cell.appendChild(el("span", null, t("spoiler.hidden")));
      } else {
        cell.appendChild(ltrBdi(`${homeScore} - ${awayScore}`));
        if (hasPenalties) {
          const small = document.createElement("small");
          small.appendChild(document.createTextNode(`${t("score.pens")} `));
          small.appendChild(ltrBdi(`${homePenalties} - ${awayPenalties}`));
          cell.appendChild(small);
        }
      }
    } else if (isUpcomingNoScore) {
      // L'heure d'un match à venir n'est pas un score : reste visible.
      const time =
        kickoffMs !== null
          ? formatZonedTime(new Date(kickoffMs))
          : "";
      cell.appendChild(
        ltrBdi(time || "–", "font-size:var(--fs-sm);font-weight:700;color:var(--ink)"),
      );
    } else {
      cell.textContent = "–";
    }
    return cell;
  }

  /** Construit une ligne .match-row : 5 enfants directs (info, domicile,
   *  score, extérieur, statut) — grille CSS responsive existante.
   *  options.teamLinks : cellule club = lien .team-link vers team.html
   *                      (uniquement si id d'équipe entier sûr > 0)
   *  options.dateLink  : la date du statut devient un lien vers match.html
   *                      (uniquement si id de match entier sûr > 0)
   *  options.hideScores : anti-spoiler actif et non révélé → aucun chiffre
   *                      de score dans le DOM (tirs au but masqués avec lui)
   *  Aucun lien imbriqué : chaque cellule ne contient qu'un seul <a> au plus. */
  function buildMatchRow(match, options) {
    const opts = options || {};
    const row = el("div", "match-row");
    const kickoffMs = matchKickoffMs(match);
    const status = typeof match.status === "string" ? match.status.toUpperCase() : "";
    const internalStatus = STATUS_MAP[status] ?? null;

    const homeScore = toNumber(match.home_score);
    const awayScore = toNumber(match.away_score);
    const hasScore = homeScore !== null && awayScore !== null;
    const homePenalties = toNumber(match.home_penalties);
    const awayPenalties = toNumber(match.away_penalties);
    const hasPenalties = homePenalties !== null && awayPenalties !== null;

    // Match à venir sans score : l'heure vit dans la cellule centrale
    // (même convention que js/app.js) ; .match-row__info reste vide.
    const isUpcomingNoScore =
      (status === "SCHEDULED" || status === "TIMED") && !hasScore;

    /* Colonne info : heure (masquée sur mobile par le CSS existant ;
       l'heure des matchs à venir est alors reprise dans la cellule score). */
    const info = el("div", "match-row__info");
    if (!isUpcomingNoScore) {
      const time =
        kickoffMs !== null
          ? formatZonedTime(new Date(kickoffMs))
          : "";
      if (time) {
        info.appendChild(ltrBdi(time));
      } else {
        info.textContent = "–";
      }
    }
    row.appendChild(info);

    /* Équipe domicile (+ logo, lien vers team.html si activé). */
    row.appendChild(buildTeamCell(match, "home", opts.teamLinks === true));

    /* Score (ou heure du match à venir, sinon tiret ; masqué si anti-spoiler). */
    row.appendChild(buildScoreCell({
      hasScore, hasPenalties, homeScore, awayScore,
      homePenalties, awayPenalties, isUpcomingNoScore, kickoffMs,
      hideScores: opts.hideScores === true,
    }));

    /* Équipe extérieur. */
    row.appendChild(buildTeamCell(match, "away", opts.teamLinks === true));

    /* Statut : date (fuseau utilisateur) + libellé (badge pour en direct / mi-temps),
       puis bouton calendrier si SCHEDULED/TIMED strictement futur. La date
       peut être un lien vers match.html (un seul <a> par cellule, jamais
       imbriqué dans un autre lien). */
    const statusCell = el("div", "match-row__status");
    if (kickoffMs !== null) {
      const dateText = formatZonedDate(new Date(kickoffMs));
      if (dateText) {
        const matchId = safePositiveId(match.id);
        if (opts.dateLink === true && matchId !== null) {
          const link = el("a", null, dateText);
          link.href = matchUrl(matchId);
          link.style.display = "inline-block";
          link.style.lineHeight = "24px";
          statusCell.appendChild(link);
        } else {
          statusCell.appendChild(el("span", null, dateText));
        }
      }
    }

    // --- Nouveau rendu statuts (identique à match.js) ---
    // live/ht/ft : clés dédiées, title + visually-hidden + aria-hidden visible.
    // Autres statuts : mécanisme existant (status_label → t() → brut) CONSERVÉ.
    // team.js n'a AUCUNE ligne de type confrontations (pas d'option info:"date") :
    // la condition « ne rien afficher pour ft en confrontations » de match.js NE S'APPLIQUE PAS.
    // Tous les statuts live/ht/ft sont rendus.
    if (internalStatus === "live" || internalStatus === "ht" || internalStatus === "ft") {
      let visibleNode;
      let fullText;
      let className = "";
      let style = "";

      if (internalStatus === "live") {
        const elapsed = toNumber(match.elapsed);
        if (elapsed !== null) {
          // Avec minute : visible = "67'" dans isolat LTR ; lu = status.liveMinute
          visibleNode = ltrBdi(`${elapsed}'`);
          fullText = t("status.liveMinute", { m: elapsed });
        } else {
          // Sans minute : visible = status.liveShort (isolat LTR si AR sans arabes) ; lu = status.live
          const shortText = t("status.liveShort");
          if (state.lang === "ar" && !hasArabicChars(shortText)) {
            visibleNode = ltrBdi(shortText);
          } else {
            visibleNode = document.createTextNode(shortText);
          }
          fullText = t("status.live");
          // Sans minute : le badge « En direct » (FR) dépasse 60 px à ≤760 px.
          // Style inline minimal pour permettre le retour à la ligne (FR) sans
          // affecter EN/AR (tiennent sur une ligne).
          style = "max-width:100%;white-space:normal";
        }
        className = "badge-live";
      } else if (internalStatus === "ht") {
        // visible = status.ht (isolat LTR si AR sans arabes) ; lu = status.ht.full
        const htText = t("status.ht");
        if (state.lang === "ar" && !hasArabicChars(htText)) {
          visibleNode = ltrBdi(htText);
        } else {
          visibleNode = document.createTextNode(htText);
        }
        fullText = t("status.ht.full");
      } else { // "ft"
        // visible = status.ft (isolat LTR si AR sans arabes) ; lu = status.ft.full
        const ftText = t("status.ft");
        if (state.lang === "ar" && !hasArabicChars(ftText)) {
          visibleNode = ltrBdi(ftText);
        } else {
          visibleNode = document.createTextNode(ftText);
        }
        fullText = t("status.ft.full");
      }

      // Enveloppe : title = fullText, enfant visible (aria-hidden), enfant visually-hidden = fullText
      const wrap = el("span", className);
      wrap.setAttribute("title", fullText);
      if (style) wrap.style.cssText = style;

      const visibleSpan = el("span");
      visibleSpan.setAttribute("aria-hidden", "true");
      visibleSpan.appendChild(visibleNode);
      wrap.appendChild(visibleSpan);

      const hiddenSpan = el("span", "visually-hidden", fullText);
      wrap.appendChild(hiddenSpan);

      statusCell.appendChild(wrap);
    } else {
      // Autres statuts (scheduled, postponed, cancelled, abandoned, suspended, interrupted, inconnu)
      // Mécanisme actuel CONSERVÉ : status_label backend → t(clé) → statut brut
      statusCell.appendChild(el("span", null, matchStatusLabel(match, internalStatus)));
    }

    const isCalendarEligible =
      (status === "SCHEDULED" || status === "TIMED") &&
      kickoffMs !== null &&
      kickoffMs > Date.now();
    if (isCalendarEligible) {
      const btn = el("button", "cal-btn", "📅");
      btn.type = "button";
      // Noms résolus pour l'aria-label (suit les changements de langue)
      const homeId = safePositiveId(match.home_team_id);
      const awayId = safePositiveId(match.away_team_id);
      const homeResolved = clubDisplayName(homeId, match.home_team);
      const awayResolved = clubDisplayName(awayId, match.away_team);
      btn.setAttribute(
        "aria-label",
        t("team.addCalendar", {
          home: textOrDash(homeResolved),
          away: textOrDash(awayResolved),
        }),
      );
      btn.dataset.matchId = String(match.id ?? "");
      btn.dataset.kickoffMs = String(kickoffMs);
      statusCell.appendChild(btn);
      scheduleKickoffRemoval(btn, kickoffMs);
    }

    row.appendChild(statusCell);
    return row;
  }

  function renderMatches(matches) {
    const matchesCard = $("#matches-card");
    if (!matchesCard) return;
    matchesCard.textContent = "";

    if (!Array.isArray(matches) || matches.length === 0) {
      renderEmpty(matchesCard, "matches.empty");
      return;
    }
    const hideScores = state.spoilerActive && !state.revealed;
    for (const match of matches) {
      if (!match || typeof match !== "object") continue;
      matchesCard.appendChild(buildMatchRow(match, {
        teamLinks: true,
        dateLink: true,
        hideScores,
      }));
    }
    // Afficher le libellé du fuseau une seule fois, après la liste des matchs
    const tzSpan = el("div", null, tzLabel());
    tzSpan.style.fontSize = "var(--fs-sm)";
    tzSpan.style.opacity = "0.7";
    tzSpan.style.marginTop = "0.5rem";
    matchesCard.appendChild(tzSpan);
  }

  /** Statut « terminé » (FINISHED/AWARDED) : exclu des prochains matchs. */
  function isFinishedStatus(status) {
    return typeof status === "string" && FINISHED_STATUSES.has(status.toUpperCase());
  }

  /** Prochains matchs : exclut les statuts terminés (FINISHED/AWARDED), trie
   *  par timestamp croissant (défensif : l'API le fait déjà) et limite aux
   *  3 premiers affichés. */
  function normalizeUpcomingMatches(rows) {
    const list = rows.filter(
      (row) => row && typeof row === "object" && !isFinishedStatus(row.status),
    );
    list.sort((a, b) => {
      const ta = toNumber(a.timestamp);
      const tb = toNumber(b.timestamp);
      if (ta !== null && tb !== null) return ta - tb;
      return 0;
    });
    return list.slice(0, UPCOMING_LIMIT);
  }

  /** Résultats : ne garde que les objets, trie du plus récent au plus ancien
   *  (défensif : l'API le fait déjà) et limite à 4. */
  function normalizeResults(rows) {
    if (!Array.isArray(rows)) return [];
    const list = rows.filter(
      (row) => row && typeof row === "object" && !Array.isArray(row),
    );
    list.sort((a, b) => kickoffSortMs(b) - kickoffSortMs(a));
    return list.slice(0, RESULTS_LIMIT);
  }

  /** Erreur résultats : message + bouton « Réessayer » qui ne recharge QUE
   *  les résultats (le club, l'effectif et les prochains matchs ne sont pas
   *  écrasés). Le conteneur est déjà vidé par l'appelant. */
  function appendResultsError(container, reasonKey) {
    const p = el("p", "fixtures-card__state fixtures-card__state--error");
    p.setAttribute("role", "alert");
    p.textContent = `${t("results.error")} ${t(reasonKey)} `;
    const retry = el("button", "btn btn--ghost", t("team.retry"));
    retry.type = "button";
    retry.dataset.action = "retry-results";
    retry.style.marginInlineStart = "8px";
    p.appendChild(retry);
    container.appendChild(p);
  }

  /** Bouton de révélation anti-spoiler : présent UNE seule fois en tête de
   *  #results-card (comme js/match.js dans #match-card), jamais dupliqué par
   *  ligne. Affiché seulement si le spoiler est actif ET qu'il existe au
   *  moins un score masquable (résultats ou prochains matchs). */
  function renderSpoilerToggle(container) {
    const resultsList =
      state.results.status === "ok" && Array.isArray(state.results.list)
        ? state.results.list
        : [];
    const matchesList = Array.isArray(state.matches) ? state.matches : [];
    const hasMaskableScore =
      resultsList.some(matchHasScore) || matchesList.some(matchHasScore);
    if (!state.spoilerActive || !hasMaskableScore) return;

    const wrap = el("div");
    wrap.style.display = "flex";
    wrap.style.padding = ".5rem 1rem";
    const btn = el(
      "button",
      "btn btn--ghost",
      state.revealed ? t("spoiler.hide") : t("spoiler.show"),
    );
    btn.type = "button";
    btn.dataset.action = "toggle-spoiler";
    btn.setAttribute("aria-pressed", String(state.revealed));
    btn.style.minHeight = "24px"; // cible tactile ≥ 24 px
    wrap.appendChild(btn);
    container.appendChild(wrap);
  }

  /** Rendu de #results-card : bouton anti-spoiler (en tête), puis états
   *  (chargement / erreur / vide) ou lignes .match-row (liens clubs + lien
   *  date ; scores masqués sans aucun chiffre dans le DOM si anti-spoiler). */
  function renderResults() {
    const resultsCard = $("#results-card");
    if (!resultsCard) return;
    resultsCard.textContent = "";

    const results = state.results;
    const list =
      results.status === "ok" && Array.isArray(results.list) ? results.list : [];

    renderSpoilerToggle(resultsCard);

    if (results.status === "loading") {
      const p = el("p", "fixtures-card__state", t("results.loading"));
      p.setAttribute("role", "status");
      resultsCard.appendChild(p);
      return;
    }

    if (results.status === "error") {
      appendResultsError(resultsCard, results.reasonKey);
      return;
    }

    if (list.length === 0) {
      const p = el("p", "fixtures-card__state", t("results.empty"));
      p.setAttribute("role", "status");
      resultsCard.appendChild(p);
      return;
    }

    const hideScores = state.spoilerActive && !state.revealed;
    for (const match of list) {
      resultsCard.appendChild(buildMatchRow(match, {
        teamLinks: true,
        dateLink: true,
        hideScores,
      }));
    }
  }

  /** Re-rendu complet sans refetch (bascule anti-spoiler) : prochains matchs
   *  (si déjà chargés) puis résultats. */
  function renderAll() {
    clearKickoffTimers(); // aucun timer orphelin après re-rendu
    if (Array.isArray(state.matches)) renderMatches(state.matches);
    renderResults();
  }

  /* --------------------------------------------------------------------------
     9. Chargement des données (génération anti-course)
     -------------------------------------------------------------------------- */

  async function loadAll() {
    const generation = ++state.generation;
    state.revealed = false; // réinitialisée à chaque rechargement/changement de langue
    state.spoilerActive = readSpoilerSetting();
    state.team = null;
    state.matches = null;
    state.results = { status: "loading", list: [], reasonKey: null };
    clearKickoffTimers(); // aucun timer orphelin après re-rendu/changement langue

    const teamCard = $("#team-card");
    const squadCard = $("#squad-card");
    const matchesCard = $("#matches-card");
    const resultsCard = $("#results-card");
    const squadSection = $("#squad-section");
    const matchesSection = $("#matches-section");
    const resultsSection = $("#results-section");
    if (!teamCard || !squadCard || !matchesCard || !resultsCard) return;

    // Id invalide : état dédié, aucune requête réseau.
    if (state.teamId === null) {
      if (squadSection) squadSection.hidden = true;
      if (matchesSection) matchesSection.hidden = true;
      if (resultsSection) resultsSection.hidden = true;
      renderNotice(teamCard, "team.invalidId");
      squadCard.textContent = "";
      matchesCard.textContent = "";
      resultsCard.textContent = "";
      return;
    }

    if (squadSection) squadSection.hidden = false;
    if (matchesSection) matchesSection.hidden = false;
    if (resultsSection) resultsSection.hidden = false;
    renderLoading(teamCard, "team.loading");
    renderLoading(squadCard, "team.squadLoading");
    renderLoading(matchesCard, "matches.loading");
    renderLoading(resultsCard, "results.loading");

    const lang = encodeURIComponent(state.lang);
    const clubUrl = `${API_BASE}/api/teams/${state.teamId}`;
    const matchesUrl =
      `${API_BASE}/api/teams/${state.teamId}/matches?lang=${lang}`;
    const resultsUrl =
      `${API_BASE}/api/teams/${state.teamId}/results?lang=${lang}`;

    const [teamSettled, matchesSettled, resultsSettled] = await Promise.allSettled([
      fetchJson(clubUrl),
      fetchJson(matchesUrl),
      fetchJson(resultsUrl),
    ]);

    // Réponse obsolète (langue ou rechargement pendant la requête) : ignorée.
    if (generation !== state.generation) return;

    /* --- Détail du club (prioritaire : son 404 = « club introuvable »). --- */
    let teamOk = false;
    if (teamSettled.status === "fulfilled") {
      const { status, data } = teamSettled.value;
      if (status === 200 && data && typeof data === "object" && !Array.isArray(data)) {
        state.team = data;
        teamOk = true;
        renderTeam(data);
      } else if (status === 404) {
        state.team = null;
        renderNotice(teamCard, "team.notFound");
      } else {
        state.team = null;
        renderError(teamCard, "team.error", httpReasonKey(status));
      }
    } else {
      state.team = null;
      renderError(teamCard, "team.error", errorReasonKey(teamSettled.reason));
    }

    if (!teamOk) {
      // Club en échec : toutes les sections dépendantes masquées et vidées
      // (effectif, prochains matchs ET résultats).
      if (squadSection) squadSection.hidden = true;
      if (matchesSection) matchesSection.hidden = true;
      if (resultsSection) resultsSection.hidden = true;
      state.results = { status: null, list: [], reasonKey: null };
      squadCard.textContent = "";
      matchesCard.textContent = "";
      resultsCard.textContent = "";
      return;
    }

    /* --- Effectif (liste, jamais de tableau .table, aucune photo). --- */
    renderSquad(Array.isArray(state.team.squad) ? state.team.squad : []);

    /* --- Prochains matchs (liste ; erreurs gérées séparément). --- */
    if (matchesSettled.status === "fulfilled") {
      const { status, data } = matchesSettled.value;
      if (status === 200 && Array.isArray(data)) {
        state.matches = normalizeUpcomingMatches(data);
        renderMatches(state.matches);
      } else {
        state.matches = null;
        renderError(matchesCard, "matches.error", httpReasonKey(status));
      }
    } else {
      state.matches = null;
      renderError(matchesCard, "matches.error", errorReasonKey(matchesSettled.reason));
    }

    /* --- Résultats (indépendants : un échec ici ne bloque JAMAIS le club,
           l'effectif ni les prochains matchs). --- */
    if (resultsSettled.status === "fulfilled") {
      const { status, data } = resultsSettled.value;
      if (status === 200 && Array.isArray(data)) {
        state.results = { status: "ok", list: normalizeResults(data), reasonKey: null };
      } else {
        state.results = { status: "error", list: [], reasonKey: httpReasonKey(status) };
      }
    } else {
      state.results = {
        status: "error",
        list: [],
        reasonKey: errorReasonKey(resultsSettled.reason),
      };
    }
    renderResults();
  }

  /** Ne recharge QUE les résultats (bouton Réessayer de #results-card) : le
   *  club, l'effectif et les prochains matchs ne sont pas écrasés. Respecte
   *  la génération anti-course (réponse obsolète ignorée). */
  async function loadResultsOnly() {
    if (state.teamId === null || state.team === null) return;
    const generation = ++state.generation;
    const resultsCard = $("#results-card");
    if (!resultsCard) return;

    state.results = { status: "loading", list: [], reasonKey: null };
    renderLoading(resultsCard, "results.loading");

    const lang = encodeURIComponent(state.lang);
    let settled;
    try {
      settled = {
        status: "fulfilled",
        value: await fetchJson(
          `${API_BASE}/api/teams/${state.teamId}/results?lang=${lang}`,
        ),
      };
    } catch (error) {
      settled = { status: "rejected", reason: error };
    }

    if (generation !== state.generation) return;

    if (settled.status === "fulfilled") {
      const { status, data } = settled.value;
      if (status === 200 && Array.isArray(data)) {
        state.results = { status: "ok", list: normalizeResults(data), reasonKey: null };
      } else {
        state.results = { status: "error", list: [], reasonKey: httpReasonKey(status) };
      }
    } else {
      state.results = {
        status: "error",
        list: [],
        reasonKey: errorReasonKey(settled.reason),
      };
    }
    renderResults();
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

  /** Changement de langue via le sélecteur : état, localStorage, URL
   *  (history.replaceState en conservant ?id=), lang/dir du document,
   *  retraduction de l'interface puis rechargement (status_label localisé). */
  function setLanguage(lang) {
    if (!VALID_LANGS.has(lang)) return;
    state.lang = lang;
    state.revealed = false; // réinitialisée à chaque changement de langue
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    const select = $("#lang-select");
    if (select) select.value = lang;
    try { localStorage.setItem(STORAGE_KEY, lang); } catch { /* ignore */ }

    try {
      const params = new URLSearchParams(window.location.search);
      params.set("lang", lang);
      const query = params.toString();
      window.history.replaceState(
        null,
        "",
        `${window.location.pathname}${query ? `?${query}` : ""}`,
      );
    } catch { /* file:// ou history indisponible : URL non mise à jour */ }

    applyStaticI18n();
    loadAll();
  }

  /* --------------------------------------------------------------------------
     11. Événements
     -------------------------------------------------------------------------- */

  /** Clic sur un bouton .cal-btn : délègue à js/ics.js (défensif : objet
   *  manquant, match introuvable ou kickoff invalide → aucune action). */
  function handleIcsClick(rawId) {
    if (
      !window.PitchsideIcs ||
      typeof window.PitchsideIcs.downloadMatch !== "function"
    ) {
      return;
    }
    const match = (state.matches ?? []).find(
      (row) => String(row?.id ?? "") === String(rawId),
    );
    if (!match) return;
    window.PitchsideIcs.downloadMatch(match);
  }

  function bindEvents() {
    $("#lang-select")?.addEventListener("change", (event) => {
      setLanguage(event.target.value);
    });

    // Boutons « Réessayer » (états erreur), résultats seuls, et bascule
    // anti-spoiler.
    document.addEventListener("click", (event) => {
      if (event.target.closest?.('[data-action="retry"]')) {
        loadAll();
        return;
      }
      if (event.target.closest?.('[data-action="retry-results"]')) {
        loadResultsOnly();
        return;
      }
      if (event.target.closest?.('[data-action="toggle-spoiler"]')) {
        state.revealed = !state.revealed;
        renderAll(); // re-rendu sans refetch
        // Focus conservé/restauré sur le bouton de révélation.
        document.querySelector('[data-action="toggle-spoiler"]')?.focus();
        return;
      }
      const icsBtn = event.target.closest?.(".cal-btn");
      if (icsBtn) {
        handleIcsClick(icsBtn.dataset.matchId ?? "");
      }
    });

    // Le bouton calendrier disparaît au coup d'envoi : re-vérification au
    // retour sur l'onglet et au focus (en plus des setTimeout découpés).
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) revalidateKickoffButtons();
    });
    window.addEventListener("focus", revalidateKickoffButtons);
  }

  /* --------------------------------------------------------------------------
     12. Démarrage
     -------------------------------------------------------------------------- */

  function init() {
    if (!$("#team-card")) return; // page qui ne convient pas à ce script

    state.lang = resolveLang();
    state.teamId = readTeamId();
    state.timeZone = readTimeZoneSetting();

    document.documentElement.lang = state.lang;
    document.documentElement.dir = state.lang === "ar" ? "rtl" : "ltr";
    const select = $("#lang-select");
    if (select) select.value = state.lang;

    applyStaticI18n();
    bindEvents();
    loadAll();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else {
    init();
  }
})();