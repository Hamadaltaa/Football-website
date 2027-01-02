/* ==========================================================================
   Pitchside — match.js
   Page « Fiche du match » (match.html?id=<entier>&lang=fr|en|ar).
   Contrat API (backend existant, non modifié ; aucune clé côté client) :
     GET /api/fixtures/{id}?lang=fr|en|ar    → détail du match
     GET /api/fixtures/{id}/h2h?lang=...     → confrontations directes
   Conventions réutilisées de js/team.js : API_BASE (localhost/railway),
   TIMEOUT_MS, ApiError/fetchJson, textOrDash/toNumber, renderLogo (repli
   initiales), formatZonedDate/Time (fuseau utilisateur), timers de
   retrait du bouton calendrier au coup d'envoi, applyStaticI18n,
   setLanguage avec history.replaceState, génération anti-course.
   ICS délégué à window.PitchsideIcs (js/ics.js, défensif). Aucune
   dépendance à js/app.js.
   Sécurité : rendu 100 % DOM (createElement / textContent / setAttribute),
   aucun innerHTML nulle part dans ce fichier.
   ========================================================================== */

(function () {
  "use strict";

  /* --------------------------------------------------------------------------
     1. Configuration (même base et même timeout que js/team.js)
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

  /* --------------------------------------------------------------------------
     2. Traductions (FR / EN / AR complètes)
     -------------------------------------------------------------------------- */

  const I18N = {
    fr: {
      "meta.title": "Pitchside — Fiche du match",
      "meta.description": "Fiche du match : score, statut et confrontations directes.",
      "a11y.skip": "Aller au contenu",
      "brand.tag": "FOOTBALL",
      "actions.langLabel": "Langue",
      "nav.home": "Accueil",
      "nav.back": "Retour à l'accueil",
      "nav.aria": "Navigation principale",
      "match.title": "Fiche du match",
      "match.loading": "Chargement de la fiche du match…",
      "match.invalidId": "Identifiant de match invalide. L'adresse doit contenir un numéro de match valide, par exemple match.html?id=12345.",
      "match.notFound": "Match introuvable.",
      "match.unavailable": "Match indisponible pour le moment.",
      "match.retry": "Réessayer",
      "match.round": "Journée {n}",
      "match.addCalendar": "Ajouter {home} - {away} au calendrier",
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
      "h2h.title": "Confrontations",
      "h2h.loading": "Chargement des confrontations…",
      "h2h.error": "Impossible de charger les confrontations.",
      "h2h.empty": "Aucune confrontation disponible",
      "h2h.retry": "Réessayer",
      "best.title": "Plus gros résultat parmi les confrontations disponibles",
      "spoiler.show": "Afficher les scores",
      "spoiler.hide": "Masquer les scores",
      "spoiler.hidden": "Score masqué",
      "api.network": "Serveur injoignable. Vérifie ta connexion.",
      "api.timeout": "Le serveur met trop de temps à répondre.",
      "api.client": "Requête refusée par le serveur.",
      "api.server": "Erreur du serveur. Réessaie dans un instant.",
      "api.invalidResponse": "Réponse invalide du serveur.",
      "footer.note": "Pitchside — fiches de matchs, résultats et confrontations.",
      "footer.privacy": "Confidentialité",
      "footer.legal": "Mentions légales",
      "footer.logos": "Les logos et écussons appartiennent à leurs propriétaires respectifs. Pitchside n'est affilié à aucun club, ligue ou compétition.",
      "footer.aria": "Liens de pied de page",
    },
    en: {
      "meta.title": "Pitchside — Match profile",
      "meta.description": "Match profile: score, status and head-to-head.",
      "a11y.skip": "Skip to content",
      "brand.tag": "FOOTBALL",
      "actions.langLabel": "Language",
      "nav.home": "Home",
      "nav.back": "Back to home",
      "nav.aria": "Main navigation",
      "match.title": "Match profile",
      "match.loading": "Loading match profile…",
      "match.invalidId": "Invalid match ID. The address must contain a valid match number, for example match.html?id=12345.",
      "match.notFound": "Match not found.",
      "match.unavailable": "Match unavailable for now.",
      "match.retry": "Retry",
      "match.round": "Matchday {n}",
      "match.addCalendar": "Add {home} - {away} to calendar",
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
      "h2h.title": "Head-to-head",
      "h2h.loading": "Loading head-to-head…",
      "h2h.error": "Could not load the head-to-head.",
      "h2h.empty": "No head-to-head available",
      "h2h.retry": "Retry",
      "best.title": "Biggest result among available head-to-head matches",
      "spoiler.show": "Show scores",
      "spoiler.hide": "Hide scores",
      "spoiler.hidden": "Score hidden",
      "api.network": "Server unreachable. Check your connection.",
      "api.timeout": "The server is taking too long to respond.",
      "api.client": "Request rejected by the server.",
      "api.server": "Server error. Try again in a moment.",
      "api.invalidResponse": "Invalid server response.",
      "footer.note": "Pitchside — match profiles, results and head-to-head.",
      "footer.privacy": "Privacy",
      "footer.legal": "Legal notice",
      "footer.logos": "Logos and crests belong to their respective owners. Pitchside is not affiliated with any club, league or competition.",
      "footer.aria": "Footer links",
    },
    ar: {
      "meta.title": "Pitchside — تفاصيل المباراة",
      "meta.description": "تفاصيل المباراة: النتيجة والحالة والمواجهات المباشرة.",
      "a11y.skip": "الانتقال إلى المحتوى",
      "brand.tag": "كرة القدم",
      "actions.langLabel": "اللغة",
      "nav.home": "الرئيسية",
      "nav.back": "العودة إلى الرئيسية",
      "nav.aria": "التنقل الرئيسي",
      "match.title": "تفاصيل المباراة",
      "match.loading": "جارٍ تحميل تفاصيل المباراة…",
      "match.invalidId": "معرّف المباراة غير صالح. يجب أن يحتوي العنوان على رقم مباراة صحيح، مثال: match.html?id=12345",
      "match.notFound": "المباراة غير موجودة.",
      "match.unavailable": "المباراة غير متاحة حاليًا.",
      "match.retry": "إعادة المحاولة",
      "match.round": "الجولة {n}",
      "match.addCalendar": "أضف {home} - {away} إلى التقويم",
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
      "h2h.title": "المواجهات المباشرة",
      "h2h.loading": "جارٍ تحميل المواجهات المباشرة…",
      "h2h.error": "تعذّر تحميل المواجهات المباشرة.",
      "h2h.empty": "لا توجد مواجهات مباشرة متاحة",
      "h2h.retry": "إعادة المحاولة",
      "best.title": "أكبر نتيجة من بين المواجهات المباشرة المتاحة",
      "spoiler.show": "إظهار النتائج",
      "spoiler.hide": "إخفاء النتائج",
      "spoiler.hidden": "النتيجة مخفية",
      "api.network": "تعذّر الوصول إلى الخادم. تحقق من اتصالك.",
      "api.timeout": "الخادم يستغرق وقتًا طويلاً في الرد.",
      "api.client": "رفض الخادم الطلب.",
      "api.server": "خطأ في الخادم. حاول مجددًا بعد قليل.",
      "api.invalidResponse": "استجابة غير صالحة من الخادم.",
      "footer.note": "Pitchside — تفاصيل المباريات والنتائج والمواجهات المباشرة.",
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
    matchId: null,          // entier sûr > 0 lu depuis ?id=, sinon null
    generation: 0,          // ignore les réponses obsolètes (changement de langue)
    fixture: null,          // détail du match (objet) ou null
    spoilerActive: false,   // réglage « pitchside.settings ».spoiler === true
    revealed: false,        // révélation en mémoire (non persistée)
    h2h: { status: null, list: [], reasonKey: null },
    timeZone: "UTC",        // fuseau utilisateur : "UTC" | "device" | nom IANA
    // status : "loading" | "ok" | "error" | null ; reasonKey : clé i18n d'erreur
  };

  /** Statut API (MAJUSCULES) → clé interne (même sémantique que js/team.js). */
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

  /** Nom de club résolu via PitchsideClubs.name (mirror de app.js).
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

  /** Traduit une clé ; vars remplace les jetons {nom}. Repli en puis clé. */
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

  /** Normalise une valeur numérique (string, number, null) → number | null. */
  function toNumber(value) {
    if (value === null || value === undefined || value === "") return null;
    const n = Number(value);
    return Number.isFinite(n) ? n : null;
  }

  /** Entier sûr strictement positif (ids d'équipe / de match) sinon null. */
  function safePositiveId(value) {
    const n = toNumber(value);
    if (n === null || !Number.isSafeInteger(n) || n <= 0) return null;
    return n;
  }

  /** URL http(s) uniquement (logos). */
  function isHttpUrl(value) {
    return typeof value === "string" && /^https?:\/\//i.test(value);
  }

  /** Chaîne valide pour ?id= : entiers strictement positifs, entier sûr. */
  function readMatchId() {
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

  /** URL d'une page de match (id numérique validé + langue encodée). */
  function matchUrl(id) {
    return `match.html?id=${id}&lang=${encodeURIComponent(state.lang)}`;
  }

  /** URL d'une page de club (id numérique validé + langue encodée). */
  function teamUrl(id) {
    return `team.html?id=${id}&lang=${encodeURIComponent(state.lang)}`;
  }

  /* --------------------------------------------------------------------------
     4. Logos (mêmes conventions que js/team.js : .logo .logo--sm/--lg,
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
     5. Couche API (timeout 10 s, erreurs typées)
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

  /** Clé i18n d'un code HTTP d'erreur (5xx → erreur serveur/fournisseur). */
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

  /** Match indisponible (400/422, 5xx, réseau, timeout) : message + bouton
   *  « Réessayer » qui relance le chargement complet. */
  function renderMatchError(container, reasonKey) {
    container.textContent = "";
    const p = el("p", "fixtures-card__state fixtures-card__state--error");
    p.setAttribute("role", "alert");
    p.textContent = `${t("match.unavailable")} ${t(reasonKey)} `;
    const retry = el("button", "btn btn--ghost", t("match.retry"));
    retry.type = "button";
    retry.dataset.action = "retry";
    retry.style.marginInlineStart = "8px";
    p.appendChild(retry);
    container.appendChild(p);
  }

  /** Erreur h2h : message dans #h2h-card + bouton qui ne recharge QUE le h2h
   *  (le match reste affiché). */
  function renderH2hError(container, reasonKey) {
    container.textContent = "";
    const p = el("p", "fixtures-card__state fixtures-card__state--error");
    p.setAttribute("role", "alert");
    p.textContent = `${t("h2h.error")} ${t(reasonKey)} `;
    const retry = el("button", "btn btn--ghost", t("h2h.retry"));
    retry.type = "button";
    retry.dataset.action = "retry-h2h";
    retry.style.marginInlineStart = "8px";
    p.appendChild(retry);
    container.appendChild(p);
  }

  /* --------------------------------------------------------------------------
     7. Timers de retrait du bouton calendrier au coup d'envoi
        (mécanisme de js/team.js : tranches MAX_TIMEOUT_MS + revalidation)
     -------------------------------------------------------------------------- */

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

  /* --------------------------------------------------------------------------
     8. Lignes de match (.match-row : 5 enfants directs, CSS responsive existant)
     -------------------------------------------------------------------------- */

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

  /** Cellule club : logo + nom. Lien vers team.html UNIQUEMENT si
   *  allowTeamLink et id entier sûr > 0 ; sinon simple texte non cliquable.
   *  Le nom AFFICHÉ est résolu via PitchsideClubs.name (suit les changements de langue).
   *  renderLogo reçoit le nom BRUT (initiales + couleur inchangées). */
  function buildTeamCell(match, side, allowTeamLink) {
    const isHome = side === "home";
    const rawName = isHome ? match.home_team : match.away_team;
    const logo = isHome ? match.home_logo : match.away_logo;
    const teamId = safePositiveId(isHome ? match.home_team_id : match.away_team_id);
    const displayName = clubDisplayName(teamId, rawName);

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
   *  Aucun chiffre dans le DOM quand les scores sont masqués. */
  function buildScoreCell(match, data) {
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
      const timeNode = ltrBdi(time || "–", "font-size:var(--fs-sm);font-weight:700;color:var(--ink)");
      cell.appendChild(timeNode);
    } else {
      cell.textContent = "–";
    }
    return cell;
  }

  /** Construit une ligne .match-row.
   *  options.info : "time" (en-tête) | "date" (confrontations)
   *  options.header : ligne de l'en-tête (liens clubs, date dans le statut,
   *                   bouton calendrier si SCHEDULED/TIMED strictement futur)
   *  options.teamLinks : liens clubs activés (en-tête uniquement)
   *  options.rowLink : href → la ligne entière devient un lien (confrontations
   *                   et plus gros résultat ; un seul lien par ligne, aucun
   *                   lien club imbriqué)
   *  options.hideScores : anti-spoiler actif et non révélé */
  function buildMatchRow(match, options) {
    const opts = options || {};
    let row;
    if (opts.rowLink) {
      row = document.createElement("a");
      row.className = "match-row";
      row.href = opts.rowLink;
      // Styles inline minimaux : un <a> n'est pas une grille par défaut et
      // les noms longs doivent passer à la ligne à 320 px.
      row.style.display = "grid";
      row.style.textDecoration = "none";
      row.style.color = "inherit";
      row.style.cursor = "pointer";
      row.style.overflowWrap = "anywhere";
    } else {
      row = el("div", "match-row");
    }

    const kickoffMs = matchKickoffMs(match);
    const status = typeof match.status === "string" ? match.status.toUpperCase() : "";
    const internalStatus = STATUS_MAP[status] ?? null;

    const homeScore = toNumber(match.home_score);
    const awayScore = toNumber(match.away_score);
    const hasScore = homeScore !== null && awayScore !== null;
    const homePenalties = toNumber(match.home_penalties);
    const awayPenalties = toNumber(match.away_penalties);
    const hasPenalties = homePenalties !== null && awayPenalties !== null;

    // Match à venir sans score : l'heure vit dans la cellule centrale.
    const isUpcomingNoScore =
      (status === "SCHEDULED" || status === "TIMED") && !hasScore;

    /* Colonne info : heure (en-tête) ou date (confrontations) ;
       masquée sur mobile par le CSS existant. */
    const info = el("div", "match-row__info");
    if (opts.info === "date") {
      const dateText =
        kickoffMs !== null
          ? formatZonedDate(new Date(kickoffMs))
          : "";
      if (dateText) {
        info.appendChild(ltrBdi(dateText));
      } else {
        info.textContent = "–";
      }
    } else {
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

    /* Équipe domicile. */
    row.appendChild(buildTeamCell(match, "home", opts.teamLinks === true));

    /* Score (ou heure du match à venir, sinon tiret). */
    row.appendChild(buildScoreCell(match, {
      hasScore, hasPenalties, homeScore, awayScore,
      homePenalties, awayPenalties, isUpcomingNoScore, kickoffMs,
      hideScores: opts.hideScores === true,
    }));

    /* Équipe extérieur. */
    row.appendChild(buildTeamCell(match, "away", opts.teamLinks === true));

    /* Statut : date optionnelle (en-tête), libellé (badge pour en direct /
       mi-temps avec minute elapsed), bouton calendrier si éligible. */
    const statusCell = el("div", "match-row__status");
    if (opts.showDateInStatus && kickoffMs !== null) {
      const dateText = formatZonedDate(new Date(kickoffMs));
      if (dateText) statusCell.appendChild(el("span", null, dateText));
    }

    // --- Nouveau rendu statuts (identique à app.js) ---
    // live/ht/ft : clés dédiées, title + visually-hidden + aria-hidden visible.
    // Autres statuts : mécanisme existant (status_label → t() → brut) CONSERVÉ.
    // Lignes confrontations (info:"date") : AUCUN statut pour ft (condition conservée).
    if (internalStatus === "live" || internalStatus === "ht" || internalStatus === "ft") {
      // Ne rien afficher pour les lignes confrontations (info:"date") de statut ft.
      if (!(opts.info === "date" && internalStatus === "ft")) {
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
      }
    } else if (!(opts.info === "date" && internalStatus === "ft")) {
      // Autres statuts (scheduled, postponed, cancelled, abandoned, suspended, interrupted, inconnu)
      // Mécanisme actuel CONSERVÉ : status_label backend → t(clé) → statut brut
      statusCell.appendChild(el("span", null, matchStatusLabel(match, internalStatus)));
    }

    if (
      opts.header &&
      (status === "SCHEDULED" || status === "TIMED") &&
      kickoffMs !== null &&
      kickoffMs > Date.now()
    ) {
      const btn = el("button", "cal-btn", "📅");
      btn.type = "button";
      // Noms résolus pour l'aria-label (suit les changements de langue)
      const homeId = safePositiveId(match.home_team_id);
      const awayId = safePositiveId(match.away_team_id);
      const homeResolved = clubDisplayName(homeId, match.home_team);
      const awayResolved = clubDisplayName(awayId, match.away_team);
      btn.setAttribute(
        "aria-label",
        t("match.addCalendar", {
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

  /* --------------------------------------------------------------------------
     9. Confrontations : filtrage, tri, plus gros résultat
     -------------------------------------------------------------------------- */

  /** Ne garde que les matchs TERMINÉS, exclut le match affiché (comparaison
   *  d'id en chaîne), les entrées non-objet, déduplique par id et trie du
   *  plus récent au plus ancien (timestamp puis date, repli 0).
   *  Renvoie null si rows n'est pas un tableau. */
  function normalizeH2h(rows, fixture, matchId) {
    if (!Array.isArray(rows)) return null;

    const exclude = new Set();
    if (fixture && fixture.id !== null && fixture.id !== undefined && fixture.id !== "") {
      exclude.add(String(fixture.id));
    }
    if (matchId !== null) exclude.add(String(matchId));

    const seen = new Set();
    const list = [];
    for (const row of rows) {
      if (!row || typeof row !== "object" || Array.isArray(row)) continue;
      const status = typeof row.status === "string" ? row.status.toUpperCase() : "";
      if (status !== "FINISHED") continue; // matchs terminés uniquement
      const idKey =
        row.id !== null && row.id !== undefined && row.id !== ""
          ? String(row.id)
          : null;
      if (idKey !== null) {
        if (exclude.has(idKey) || seen.has(idKey)) continue;
        seen.add(idKey);
      }
      list.push(row);
    }

    list.sort((a, b) => kickoffSortMs(b) - kickoffSortMs(a));
    return list;
  }

  /** Plus gros résultat : plus grand écart de buts, puis plus grand total de
   *  buts, puis le plus récent. Renvoie null si aucun candidat (scores des
   *  deux côtés non null). */
  function pickBestResult(list) {
    let best = null;
    for (const m of list) {
      const homeScore = toNumber(m.home_score);
      const awayScore = toNumber(m.away_score);
      if (homeScore === null || awayScore === null) continue;
      const diff = Math.abs(homeScore - awayScore);
      const total = homeScore + awayScore;
      const ms = kickoffSortMs(m);
      if (
        best === null ||
        diff > best.diff ||
        (diff === best.diff && total > best.total) ||
        (diff === best.diff && total === best.total && ms > best.ms)
      ) {
        best = { match: m, diff, total, ms };
      }
    }
    return best;
  }

  /* --------------------------------------------------------------------------
     10. Rendu — carte du match (en-tête)
     -------------------------------------------------------------------------- */

  /** Compétition : competition, repli competition_code, sinon « — ». */
  function competitionText(fixture) {
    const name =
      typeof fixture.competition === "string" ? fixture.competition.trim() : "";
    if (name) return name;
    const code =
      typeof fixture.competition_code === "string"
        ? fixture.competition_code.trim()
        : "";
    return code || "—";
  }

  function renderMatchCard() {
    const card = $("#match-card");
    const fixture = state.fixture;
    if (!card || fixture === null) return;
    card.textContent = "";

    const hideScores = state.spoilerActive && !state.revealed;

    /* Bouton global de révélation : affiché seulement si le spoiler est actif
       ET qu'il existe au moins un score masquable ou un plus gros résultat à
       masquer. */
    const homeScore = toNumber(fixture.home_score);
    const awayScore = toNumber(fixture.away_score);
    const fixtureHasScore = homeScore !== null && awayScore !== null;
    const h2hList =
      state.h2h.status === "ok" && Array.isArray(state.h2h.list)
        ? state.h2h.list
        : [];
    const h2hHasScore = h2hList.some(
      (m) => toNumber(m.home_score) !== null && toNumber(m.away_score) !== null,
    );
    const best = h2hList.length ? pickBestResult(h2hList) : null;
    const bestVisible = best !== null && best.diff > 0;

    if (state.spoilerActive && (fixtureHasScore || h2hHasScore || bestVisible)) {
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
      card.appendChild(wrap);
    }

    /* Compétition / journée (round seulement s'il est numérique non null). */
    const metaRow = el("div", "fixtures-card__comp");
    metaRow.style.overflowWrap = "anywhere";
    metaRow.appendChild(el("span", null, competitionText(fixture)));
    const round = toNumber(fixture.round);
    if (round !== null) {
      metaRow.appendChild(el("span", null, t("match.round", { n: round })));
    }
    card.appendChild(metaRow);

    /* Stade / date et heure du coup d'envoi (fuseau utilisateur). */
    const infoRow = el("div", "fixtures-card__comp");
    infoRow.style.overflowWrap = "anywhere";
    infoRow.appendChild(el("span", null, textOrDash(fixture.venue)));
    const kickoffMs = matchKickoffMs(fixture);
    if (kickoffMs !== null) {
      const dateText = formatZonedDate(new Date(kickoffMs));
      const timeText = formatZonedTime(new Date(kickoffMs));
      if (dateText || timeText) {
        const dateTime = document.createElement("span");
        if (dateText) dateTime.appendChild(document.createTextNode(dateText));
        if (timeText) {
          if (dateText) dateTime.appendChild(document.createTextNode(" "));
          dateTime.appendChild(ltrBdi(timeText)); // chiffres isolés pour le RTL
          dateTime.appendChild(document.createTextNode(" "));
          dateTime.appendChild(document.createTextNode(tzLabel()));
        }
        infoRow.appendChild(dateTime);
      } else {
        infoRow.appendChild(el("span", null, "—"));
      }
    } else {
      infoRow.appendChild(el("span", null, "—"));
    }
    card.appendChild(infoRow);

    /* Ligne du match (5 enfants directs : info, home, score, away, status). */
    card.appendChild(buildMatchRow(fixture, {
      header: true,
      info: "time",
      showDateInStatus: true,
      teamLinks: true,
      hideScores,
    }));

    // Titre de page dynamique : noms résolus (suit les changements de langue)
    const homeId = safePositiveId(fixture.home_team_id);
    const awayId = safePositiveId(fixture.away_team_id);
    const homeResolved = clubDisplayName(homeId, fixture.home_team);
    const awayResolved = clubDisplayName(awayId, fixture.away_team);
    document.title = `${textOrDash(homeResolved)} - ${textOrDash(awayResolved)} — Pitchside`;
  }

  /* --------------------------------------------------------------------------
     11. Rendu — section confrontations (+ plus gros résultat)
     -------------------------------------------------------------------------- */

  function renderBestResult(bestCard, best) {
    bestCard.hidden = false;
    bestCard.textContent = "";

    const h3 = el("h3", null, t("best.title"));
    // Styles inline minimaux : pas de classe de titre dédiée dans style.css.
    h3.style.margin = "0";
    h3.style.padding = ".75rem 1rem .25rem";
    h3.style.fontSize = "1rem";
    h3.style.overflowWrap = "anywhere";
    bestCard.appendChild(h3);

    const id = safePositiveId(best.match.id);
    bestCard.appendChild(buildMatchRow(best.match, {
      info: "date",
      hideScores: false, // le bloc n'est rendu que si les scores ne sont pas masqués
      rowLink: id !== null ? matchUrl(id) : null,
    }));
  }

  function renderH2hSection() {
    const section = $("#h2h-section");
    const card = $("#h2h-card");
    const bestCard = $("#best-card");
    if (!section || !card || !bestCard) return;

    // Match en échec (404/erreur/id invalide) : section masquée et vidée.
    if (state.fixture === null) {
      section.hidden = true;
      card.textContent = "";
      bestCard.hidden = true;
      bestCard.textContent = "";
      return;
    }
    section.hidden = false;

    const h2h = state.h2h;
    if (h2h.status === "loading") {
      renderLoading(card, "h2h.loading");
    } else if (h2h.status === "error") {
      renderH2hError(card, h2h.reasonKey);
    } else if (!Array.isArray(h2h.list) || h2h.list.length === 0) {
      renderEmpty(card, "h2h.empty");
    } else {
      card.textContent = "";
      const hideScores = state.spoilerActive && !state.revealed;
      for (const m of h2h.list) {
        const id = safePositiveId(m.id);
        // Un seul lien par ligne (vers match.html) ; pas de lien club imbriqué.
        card.appendChild(buildMatchRow(m, {
          info: "date",
          hideScores,
          rowLink: id !== null ? matchUrl(id) : null,
        }));
      }
    }

    /* Plus gros résultat : masqué (non rendu) s'il n'y a aucun candidat, si
       le meilleur a un écart de 0 (que des nuls) ou si les scores sont masqués. */
    const best =
      h2h.status === "ok" && Array.isArray(h2h.list)
        ? pickBestResult(h2h.list)
        : null;
    const hideBest = state.spoilerActive && !state.revealed;
    if (best === null || best.diff === 0 || hideBest) {
      bestCard.hidden = true;
      bestCard.textContent = "";
    } else {
      renderBestResult(bestCard, best);
    }
  }

  /** Re-rendu complet sans refetch (bascule anti-spoiler). */
  function renderAll() {
    clearKickoffTimers(); // aucun timer orphelin après re-rendu
    renderMatchCard();
    renderH2hSection();
  }

  /* --------------------------------------------------------------------------
     12. Chargement des données (génération anti-course)
     -------------------------------------------------------------------------- */

  async function loadAll() {
    const generation = ++state.generation;
    clearKickoffTimers();
    state.revealed = false; // réinitialisée à chaque rechargement/changement de langue
    state.fixture = null;
    state.h2h = { status: "loading", list: [], reasonKey: null };

    const matchCard = $("#match-card");
    const h2hCard = $("#h2h-card");
    const h2hSection = $("#h2h-section");
    const bestCard = $("#best-card");
    if (!matchCard || !h2hCard || !h2hSection || !bestCard) return;

    // Id invalide : état dédié, aucune requête réseau.
    if (state.matchId === null) {
      renderNotice(matchCard, "match.invalidId");
      h2hSection.hidden = true;
      h2hCard.textContent = "";
      bestCard.hidden = true;
      bestCard.textContent = "";
      return;
    }

    renderLoading(matchCard, "match.loading");
    h2hSection.hidden = false;
    bestCard.hidden = true;
    bestCard.textContent = "";
    renderLoading(h2hCard, "h2h.loading");

    const lang = encodeURIComponent(state.lang);
    const [fixtureSettled, h2hSettled] = await Promise.allSettled([
      fetchJson(`${API_BASE}/api/fixtures/${state.matchId}?lang=${lang}`),
      fetchJson(`${API_BASE}/api/fixtures/${state.matchId}/h2h?lang=${lang}`),
    ]);

    // Réponse obsolète (langue ou rechargement pendant la requête) : ignorée.
    if (generation !== state.generation) return;

    /* --- Match (prioritaire : son 404 = « match introuvable »). --- */
    let fixtureOk = false;
    if (fixtureSettled.status === "fulfilled") {
      const { status, data } = fixtureSettled.value;
      if (status === 200 && data && typeof data === "object" && !Array.isArray(data)) {
        state.fixture = data;
        state.spoilerActive = readSpoilerSetting();
        fixtureOk = true;
      } else if (status === 404) {
        renderNotice(matchCard, "match.notFound");
      } else {
        renderMatchError(matchCard, httpReasonKey(status));
      }
    } else {
      renderMatchError(matchCard, errorReasonKey(fixtureSettled.reason));
    }

    if (!fixtureOk) {
      // Match en échec : pas de section confrontations (vidée).
      state.h2h = { status: null, list: [], reasonKey: null };
      h2hSection.hidden = true;
      h2hCard.textContent = "";
      bestCard.hidden = true;
      bestCard.textContent = "";
      return;
    }

    /* --- Confrontations (un échec ici n'empêche JAMAIS l'affichage du match). --- */
    if (h2hSettled.status === "fulfilled") {
      const { status, data } = h2hSettled.value;
      if (status === 200 && Array.isArray(data)) {
        state.h2h = {
          status: "ok",
          list: normalizeH2h(data, state.fixture, state.matchId) ?? [],
          reasonKey: null,
        };
      } else {
        state.h2h = { status: "error", list: [], reasonKey: httpReasonKey(status) };
      }
    } else {
      state.h2h = {
        status: "error",
        list: [],
        reasonKey: errorReasonKey(h2hSettled.reason),
      };
    }

    renderAll();
  }

  /** Ne recharge QUE les confrontations (bouton Réessayer du h2h). */
  async function loadH2hOnly() {
    if (state.matchId === null || state.fixture === null) return;
    const generation = ++state.generation;
    const h2hCard = $("#h2h-card");
    if (!h2hCard) return;

    state.h2h = { status: "loading", list: [], reasonKey: null };
    renderLoading(h2hCard, "h2h.loading");

    const lang = encodeURIComponent(state.lang);
    let settled;
    try {
      settled = {
        status: "fulfilled",
        value: await fetchJson(
          `${API_BASE}/api/fixtures/${state.matchId}/h2h?lang=${lang}`,
        ),
      };
    } catch (error) {
      settled = { status: "rejected", reason: error };
    }

    if (generation !== state.generation) return;

    if (settled.status === "fulfilled") {
      const { status, data } = settled.value;
      if (status === 200 && Array.isArray(data)) {
        state.h2h = {
          status: "ok",
          list: normalizeH2h(data, state.fixture, state.matchId) ?? [],
          reasonKey: null,
        };
      } else {
        state.h2h = { status: "error", list: [], reasonKey: httpReasonKey(status) };
      }
    } else {
      state.h2h = {
        status: "error",
        list: [],
        reasonKey: errorReasonKey(settled.reason),
      };
    }
    renderH2hSection();
  }

  /* --------------------------------------------------------------------------
     13. Internationalisation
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
     14. Événements
     -------------------------------------------------------------------------- */

  /** Clic sur un bouton .cal-btn : délègue à js/ics.js (défensif : objet
   *  manquant, match absent ou kickoff invalide → aucune action). Le fixture
   *  brut contient date, id, home_team, away_team, competition (ce que
   *  ics.normalizeMatch attend). */
  function handleIcsClick(rawId) {
    if (
      !window.PitchsideIcs ||
      typeof window.PitchsideIcs.downloadMatch !== "function"
    ) {
      return;
    }
    const fixture = state.fixture;
    if (!fixture) return;
    if (rawId !== "" && String(fixture.id ?? "") !== rawId) return;
    window.PitchsideIcs.downloadMatch(fixture);
  }

  function bindEvents() {
    $("#lang-select")?.addEventListener("change", (event) => {
      setLanguage(event.target.value);
    });

    document.addEventListener("click", (event) => {
      if (event.target.closest?.('[data-action="retry"]')) {
        loadAll();
        return;
      }
      if (event.target.closest?.('[data-action="retry-h2h"]')) {
        loadH2hOnly();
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
     15. Démarrage
     -------------------------------------------------------------------------- */

  function init() {
    if (!$("#match-card")) return; // page qui ne convient pas à ce script

    state.lang = resolveLang();
    state.matchId = readMatchId();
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