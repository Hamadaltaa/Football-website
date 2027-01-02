/* ==========================================================================
   Pitchside — js/settings.js  (vue Paramètres #parametres)
   --------------------------------------------------------------------------
   Logique EXCLUSIVE de la vue Paramètres. Tout l'état et toute écriture
   passent par window.Pitchside (API publique de js/app.js) + l'événement
   « pitchside:change ». Aucun localStorage/sessionStorage, aucun fetch/XHR,
   aucune fonction interne d'app.js.

   Sécurité : aucun innerHTML/outerHTML/insertAdjacentHTML/document.write ;
   construction via createElement / textContent / setAttribute /
   replaceChildren uniquement. Logos : <img> que si URL https valide (new URL),
   alt="" + aria-hidden + loading=lazy + decoding=async + referrerpolicy ;
   repli « initiales » décoratif sinon. Aucun eval, aucune URL javascript:,
   aucun gestionnaire inline.

   i18n : dictionnaire propio (clés « settings.* »), appliqué au chargement et
   à chaque changement de langue via « pitchside:change ». Les éléments HTML
   portent data-settings-i18n / -aria / -placeholder (JAMAIS data-i18n, que
   app.js écraserait). document.documentElement.lang/dir n'est PAS écrit ici
   (géré par app.js).
   ========================================================================== */

(function () {
  "use strict";

  /* ----------------------------------------------------------------------
     1. Dictionnaire de traduction (FR / EN / AR) — complet et réel.
     ---------------------------------------------------------------------- */
  var I18N = {
    fr: {
      "settings.gearAria": "Paramètres",
      "settings.back": "Retour",
      "settings.title": "Paramètres",
      "settings.previewTitle": "Aperçu",
      "settings.previewHome": "Équipe domicile",
      "settings.previewAway": "Équipe extérieur",
      "settings.previewStatus": "Terminé",
      "settings.displayTitle": "Affichage",
      "settings.nameLabel": "Pseudo",
      "settings.nameSave": "Enregistrer",
      "settings.nameSaved": "Pseudo enregistré.",
      "settings.nameLength": "Le pseudo doit contenir entre 2 et 30 caractères.",
      "settings.nameRejected": "Ce pseudo n'est pas accepté.",
      "settings.nameNetwork": "Impossible d'enregistrer le pseudo pour le moment. Réessaie.",
      "settings.favoritesTitle": "Mes favoris",
      "settings.clubSearchLabel": "Rechercher un club",
      "settings.clubSearchPlaceholder": "Nom du club…",
      "settings.retry": "Réessayer",
      "settings.myClubs": "Mes clubs",
      "settings.favEmpty": "Aucun club favori pour l'instant.",
      "settings.favFirst": "Favoris en premier",
      "settings.favFirstDesc": "Dans chaque compétition, les matchs de tes favoris passent en tête.",
      "settings.compOrderTitle": "Ordre des compétitions",
      "settings.spoiler": "Masquer les scores",
      "settings.spoilerDesc": "Masque les scores non révélés dans la liste des matchs et le bandeau.",
      "settings.tickerTitle": "Barre défilante",
      "settings.ticker": "Barre défilante des scores",
      "settings.tickerDesc": "Affiche la barre défilante des scores en direct.",
      "settings.speedLegend": "Vitesse de défilement",
      "settings.speedSlow": "Lente",
      "settings.speedNormal": "Normale",
      "settings.speedFast": "Rapide",
      "settings.demoTeam1": "Équipe Nord",
      "settings.demoTeam2": "Équipe Sud",
      "settings.demoTeam3": "Équipe Est",
      "settings.demoTeam4": "Équipe Ouest",
      "settings.langLegend": "Langue",
      "settings.reset": "Réinitialiser les réglages",
      "settings.resetConfirm": "Réinitialiser tous les réglages ? Tes favoris sont conservés.",
      "settings.resetYes": "Confirmer",
      "settings.resetCancel": "Annuler",
      "settings.scoreMasked": "Score masqué",
      "settings.add": "Ajouter",
      "settings.remove": "Retirer",
      "settings.addToFavs": "Ajouter {name} aux favoris",
      "settings.removeFromFavs": "Retirer {name} des favoris",
      "settings.limit": "Limite de favoris atteinte.",
      "settings.clubLoading": "Chargement des clubs…",
      "settings.clubError": "Impossible de charger les clubs.",
      "settings.clubNoResults": "Aucun club trouvé.",
      "settings.clubPrompt": "Recherche un club par son nom.",
      "settings.compUp": "Monter {name}",
      "settings.compDown": "Descendre {name}",
      "settings.compEmpty": "Aucune compétition disponible.",
      "settings.compError": "Impossible de charger les compétitions.",
      "settings.compPosition": "{name} : position {pos} sur {total}",
      "settings.resetDone": "Réglages réinitialisés.",
      "settings.accountTitle": "Mon compte",
      "settings.deleteAccount": "Supprimer mon compte",
      "settings.deleteWarning": "Cette action est définitive. Tes favoris restent sur cet appareil.",
      "settings.deletePassword": "Mot de passe",
      "settings.deleteYes": "Supprimer définitivement",
      "settings.signedIn": "Connecté : {name} ({email})",
      "settings.deleted": "Compte supprimé",
      "settings.passwordRequired": "Saisis ton mot de passe.",
      "settings.wrongPassword": "Mot de passe incorrect",
      "settings.rateLimited": "Trop de tentatives. Réessaie dans quelques minutes.",
      "settings.sessionExpired": "Session expirée. Reconnecte-toi.",
      "settings.networkError": "Suppression impossible pour le moment. Réessaie.",
      "settings.error": "Une erreur est survenue.",
      "settings.bootError": "L'application n'a pas pu démarrer. Actualise la page.",
      "settings.timeZoneLabel": "Fuseau horaire",
      "settings.tzDevice": "Heure de mon appareil",
      "settings.tzMinus": "Retirer une heure",
      "settings.tzPlus": "Ajouter une heure"
    },
    en: {
      "settings.gearAria": "Settings",
      "settings.back": "Back",
      "settings.title": "Settings",
      "settings.previewTitle": "Preview",
      "settings.previewHome": "Home team",
      "settings.previewAway": "Away team",
      "settings.previewStatus": "Finished",
      "settings.displayTitle": "Display",
      "settings.nameLabel": "Display name",
      "settings.nameSave": "Save",
      "settings.nameSaved": "Display name saved.",
      "settings.nameLength": "Display name must be between 2 and 30 characters.",
      "settings.nameRejected": "This display name is not accepted.",
      "settings.nameNetwork": "Could not save the display name right now. Try again.",
      "settings.favoritesTitle": "My favourites",
      "settings.clubSearchLabel": "Search for a club",
      "settings.clubSearchPlaceholder": "Club name…",
      "settings.retry": "Retry",
      "settings.myClubs": "My clubs",
      "settings.favEmpty": "No favorite clubs yet.",
      "settings.favFirst": "Favorites first",
      "settings.favFirstDesc": "In each competition, your favorite teams' matches come first.",
      "settings.compOrderTitle": "Competition order",
      "settings.spoiler": "Hide scores",
      "settings.spoilerDesc": "Hides unrevealed scores in the match list and the ribbon.",
      "settings.tickerTitle": "Ticker",
      "settings.ticker": "Scores ribbon",
      "settings.tickerDesc": "Shows the live scores scrolling ribbon.",
      "settings.speedLegend": "Scrolling speed",
      "settings.speedSlow": "Slow",
      "settings.speedNormal": "Normal",
      "settings.speedFast": "Fast",
      "settings.demoTeam1": "North Team",
      "settings.demoTeam2": "South Team",
      "settings.demoTeam3": "East Team",
      "settings.demoTeam4": "West Team",
      "settings.langLegend": "Language",
      "settings.reset": "Reset settings",
      "settings.resetConfirm": "Reset all settings? Your favorites are kept.",
      "settings.resetYes": "Confirm",
      "settings.resetCancel": "Cancel",
      "settings.scoreMasked": "Score hidden",
      "settings.add": "Add",
      "settings.remove": "Remove",
      "settings.addToFavs": "Add {name} to favorites",
      "settings.removeFromFavs": "Remove {name} from favorites",
      "settings.limit": "Favorites limit reached.",
      "settings.clubLoading": "Loading clubs…",
      "settings.clubError": "Could not load clubs.",
      "settings.clubNoResults": "No club found.",
      "settings.clubPrompt": "Search for a club by name.",
      "settings.compUp": "Move {name} up",
      "settings.compDown": "Move {name} down",
      "settings.compEmpty": "No competitions available.",
      "settings.compError": "Could not load competitions.",
      "settings.compPosition": "{name}: position {pos} of {total}",
      "settings.resetDone": "Settings reset.",
      "settings.accountTitle": "My account",
      "settings.deleteAccount": "Delete my account",
      "settings.deleteWarning": "This action is permanent. Your favorites stay on this device.",
      "settings.deletePassword": "Password",
      "settings.deleteYes": "Delete permanently",
      "settings.signedIn": "Signed in: {name} ({email})",
      "settings.deleted": "Account deleted",
      "settings.passwordRequired": "Enter your password.",
      "settings.wrongPassword": "Incorrect password",
      "settings.rateLimited": "Too many attempts. Try again in a few minutes.",
      "settings.sessionExpired": "Session expired. Sign in again.",
      "settings.networkError": "Account deletion is unavailable right now. Try again.",
      "settings.error": "An error occurred.",
      "settings.bootError": "The app could not start. Refresh the page.",
      "settings.timeZoneLabel": "Time zone",
      "settings.tzDevice": "Device time",
      "settings.tzMinus": "Subtract one hour",
      "settings.tzPlus": "Add one hour"
    },
    ar: {
      "settings.gearAria": "الإعدادات",
      "settings.back": "رجوع",
      "settings.title": "الإعدادات",
      "settings.previewTitle": "معاينة",
      "settings.previewHome": "الفريق المضيف",
      "settings.previewAway": "الفريق الضيف",
      "settings.previewStatus": "انتهت",
      "settings.displayTitle": "العرض",
      "settings.nameLabel": "الاسم المستعار",
      "settings.nameSave": "حفظ",
      "settings.nameSaved": "تم حفظ الاسم المستعار.",
      "settings.nameLength": "يجب أن يتكون الاسم المستعار من 2 إلى 30 حرفًا.",
      "settings.nameRejected": "هذا الاسم المستعار غير مقبول.",
      "settings.nameNetwork": "تعذّر حفظ الاسم المستعار حاليًا. أعد المحاولة.",
      "settings.favoritesTitle": "مفضلاتي",
      "settings.clubSearchLabel": "ابحث عن نادٍ",
      "settings.clubSearchPlaceholder": "اسم النادي…",
      "settings.retry": "إعادة المحاولة",
      "settings.myClubs": "أنديتي",
      "settings.favEmpty": "لا توجد أندية مفضلة بعد.",
      "settings.favFirst": "المفضلة أولاً",
      "settings.favFirstDesc": "في كل بطولة، تتصدر مباريات فرقك المفضلة.",
      "settings.compOrderTitle": "ترتيب البطولات",
      "settings.spoiler": "إخفاء النتائج",
      "settings.spoilerDesc": "إخفاء النتائج غير المكشوفة في قائمة المباريات والشريط.",
      "settings.tickerTitle": "الشريط المتحرك",
      "settings.ticker": "شريط النتائج",
      "settings.tickerDesc": "إظهار شريط النتائج المتحرك مباشرة.",
      "settings.speedLegend": "سرعة التمرير",
      "settings.speedSlow": "بطيئة",
      "settings.speedNormal": "عادية",
      "settings.speedFast": "سريعة",
      "settings.demoTeam1": "فريق الشمال",
      "settings.demoTeam2": "فريق الجنوب",
      "settings.demoTeam3": "فريق الشرق",
      "settings.demoTeam4": "فريق الغرب",
      "settings.langLegend": "اللغة",
      "settings.reset": "إعادة تعيين الإعدادات",
      "settings.resetConfirm": "إعادة تعيين كل الإعدادات؟ ستبقى مفضلاتك محفوظة.",
      "settings.resetYes": "تأكيد",
      "settings.resetCancel": "إلغاء",
      "settings.scoreMasked": "النتيجة مخفية",
      "settings.add": "إضافة",
      "settings.remove": "إزالة",
      "settings.addToFavs": "أضف {name} إلى المفضلة",
      "settings.removeFromFavs": "أزل {name} من المفضلة",
      "settings.limit": "تم بلوغ حد المفضلة.",
      "settings.clubLoading": "جارٍ تحميل الأندية…",
      "settings.clubError": "تعذّر تحميل الأندية.",
      "settings.clubNoResults": "لم يتم العثور على أي نادٍ.",
      "settings.clubPrompt": "ابحث عن نادٍ بالاسم.",
      "settings.compUp": "رفع {name}",
      "settings.compDown": "تنزيل {name}",
      "settings.compEmpty": "لا توجد بطولات متاحة.",
      "settings.compError": "تعذّر تحميل البطولات.",
      "settings.compPosition": "{name}: المرتبة {pos} من {total}",
      "settings.resetDone": "تمت إعادة تعيين الإعدادات.",
      "settings.accountTitle": "حسابي",
      "settings.deleteAccount": "حذف حسابي",
      "settings.deleteWarning": "هذا الإجراء نهائي. تبقى مفضلاتك على هذا الجهاز.",
      "settings.deletePassword": "كلمة المرور",
      "settings.deleteYes": "حذف نهائيًا",
      "settings.signedIn": "متصل: {name} ({email})",
      "settings.deleted": "تم حذف الحساب",
      "settings.passwordRequired": "أدخل كلمة المرور.",
      "settings.wrongPassword": "كلمة المرور غير صحيحة",
      "settings.rateLimited": "محاولات كثيرة جدًا. أعد المحاولة بعد بضع دقائق.",
      "settings.sessionExpired": "انتهت الجلسة. سجّل الدخول مرة أخرى.",
      "settings.networkError": "تعذّر حذف الحساب حاليًا. أعد المحاولة.",
      "settings.error": "حدث خطأ.",
      "settings.bootError": "تعذّر تشغيل التطبيق. حدّث الصفحة.",
      "settings.timeZoneLabel": "المنطقة الزمنية",
      "settings.tzDevice": "وقت الجهاز",
      "settings.tzMinus": "إنقاص ساعة",
      "settings.tzPlus": "إضافة ساعة"
    }
  };

  /* ----------------------------------------------------------------------
     2. État local (jamais source de vérité : relu via l'API à chaque rendu).
     ---------------------------------------------------------------------- */
  var state = {
    clubs: [],            // Array<{id,name,logo}> chargés par loadClubs()
    clubsStatus: "idle",  // idle | loading | ready | error
    clubQuery: "",        // requête de recherche locale
    limitNotice: false    // « Limite de favoris atteinte. » à afficher
  };
  var clubById = new Map();   // id -> club (pour logos des favoris)
  var favTeamIds = new Set(); // ids d'équipes favorites (rapide)

  // Routage / vue
  var isOpen = false;
  var pushedByUs = false;
  var savedScroll = 0;
  var clubsLoadAttempted = false;
  var deleteBusy = false; // suppression de compte en cours (bloque les doubles envois)

  // Champ pseudo (#settings-name-form)
  var nameDirty = false;  // l'utilisateur a saisi dans le champ (jamais écrasé)
  var nameBusy = false;   // envoi en cours (bloque les doubles envois)
  var nameMessage = null; // null ou { kind: "status" | "error", key: "settings.xxx" }

  // Cache des éléments + groupes de radios
  var els = {};
  var speedRadios = [];
  var langRadios = [];

  /* ----------------------------------------------------------------------
     3. Utilitaires
     ---------------------------------------------------------------------- */
  function toArray(nodeList) {
    return Array.prototype.slice.call(nodeList);
  }

  function hasPitchside() {
    return !!(window.Pitchside &&
      typeof window.Pitchside.getSettings === "function");
  }

  function getLangSafe() {
    try {
      if (window.Pitchside && typeof window.Pitchside.getLang === "function") {
        var lang = window.Pitchside.getLang();
        if (lang === "fr" || lang === "en" || lang === "ar") return lang;
      }
    } catch (err) { /* ignore */ }
    return "fr";
  }

  /** Renvoie le nom d'affichage d'un club dans la langue courante, résolu via
   *  js/club-names.js (window.PitchsideClubs.name(id, repli, langue)).
   *  Ne casse JAMAIS : si PitchsideClubs est absent ou lève, renvoie le nom reçu. */
  function resolveClubName(teamId, fallback) {
    var safe = fallback == null ? "" : String(fallback);
    try {
      if (window.PitchsideClubs && typeof window.PitchsideClubs.name === "function") {
        var resolved = window.PitchsideClubs.name(teamId, safe, getLangSafe());
        return resolved == null ? safe : String(resolved);
      }
    } catch (err) { /* ignore */ }
    return safe;
  }

  /** Noms candidats (normalisés) pour la recherche : nom reçu, nom latin (« fr »)
   *  et nom arabe (« ar »), via PitchsideClubs avec repli sur le nom reçu. */
  function clubSearchNames(club) {
    var candidates = [normalizeName(club.name)];
    try {
      if (window.PitchsideClubs && typeof window.PitchsideClubs.name === "function") {
        var fr = window.PitchsideClubs.name(club.id, club.name, "fr");
        var ar = window.PitchsideClubs.name(club.id, club.name, "ar");
        candidates.push(normalizeName(fr == null ? club.name : fr));
        candidates.push(normalizeName(ar == null ? club.name : ar));
      }
    } catch (err) { /* ignore */ }
    return candidates;
  }

  /** Traduit une clé ; vars remplace les jetons {nom}. Ne dépend PAS de
   *  window.Pitchside (repli fr) pour fonctionner même en cas d'échec d'amorçage. */
  function t(key, vars) {
    var dict = I18N[getLangSafe()] || I18N.fr;
    var value = dict[key];
    if (value == null) value = I18N.fr[key];
    if (value == null) value = key;
    if (vars) {
      var names = Object.keys(vars);
      for (var i = 0; i < names.length; i++) {
        var name = names[i];
        value = value.split("{" + name + "}").join(String(vars[name] == null ? "" : vars[name]));
      }
    }
    return value;
  }

  function announce(message) {
    if (els.status) els.status.textContent = message;
  }

  /** Normalise un nom : minuscules + sans diacritiques (NFD). */
  function normalizeName(value) {
    return String(value == null ? "" : value)
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f\u064b-\u065f]/g, "");
  }

  /** Initiales décoratives (première + dernière lettre, ou une seule). */
  function initials(name) {
    var words = String(name == null ? "" : name).trim().split(/\s+/).filter(Boolean);
    if (words.length === 0) return "";
    if (words.length === 1) return words[0].charAt(0).toUpperCase();
    return (words[0].charAt(0) + words[words.length - 1].charAt(0)).toUpperCase();
  }

  /** Renvoie l'URL si elle est strictement https (validée via new URL), sinon null. */
  function safeHttpsUrl(value) {
    if (typeof value !== "string") return null;
    var trimmed = value.trim();
    if (!trimmed) return null;
    if (!/^https:\/\//i.test(trimmed)) return null;
    try {
      var url = new URL(trimmed);
      if (url.protocol === "https:") return url.href;
    } catch (err) {
      return null;
    }
    return null;
  }

  /* ----------------------------------------------------------------------
     4. Construction du DOM (createElement / textContent uniquement)
     ---------------------------------------------------------------------- */

  /** Conteneur logo/crête : repli initiales derrière, <img> https par-dessus.
   *  Si l'image échoue (error) ou si le logo est null/invalide : repli visible. */
  function buildCrest(name, logo) {
    var wrap = document.createElement("span");
    wrap.className = "settings-crest";
    wrap.appendChild(buildCrestFallback(name));
    var url = safeHttpsUrl(logo);
    if (url) {
      var img = document.createElement("img");
      img.className = "settings-crest__img";
      img.setAttribute("alt", "");
      img.setAttribute("aria-hidden", "true");
      img.setAttribute("loading", "lazy");
      img.setAttribute("decoding", "async");
      img.setAttribute("referrerpolicy", "no-referrer");
      img.addEventListener("error", function () {
        img.remove(); // le repli (déjà derrière) réapparaît
      });
      img.src = url;
      wrap.appendChild(img);
    }
    return wrap;
  }

  function buildCrestFallback(name) {
    var fb = document.createElement("span");
    fb.className = "settings-crest__fallback";
    fb.setAttribute("aria-hidden", "true");
    fb.textContent = initials(name);
    return fb;
  }

  /** Ligne de résultat de recherche (club) : crête + nom + bouton Ajouter/Retirer. */
  function buildClubRow(club) {
    var li = document.createElement("li");
    li.className = "settings-club";
    li.appendChild(buildCrest(club.name, club.logo));

    var displayName = resolveClubName(club.id, club.name);
    var name = document.createElement("span");
    name.className = "settings-club__name";
    name.textContent = displayName;
    li.appendChild(name);

    var isFav = favTeamIds.has(club.id);
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn--ghost settings-club__action";
    btn.setAttribute("data-club-id", String(club.id));
    btn.textContent = isFav ? t("settings.remove") : t("settings.add");
    btn.setAttribute("aria-label", isFav
      ? t("settings.removeFromFavs", { name: displayName })
      : t("settings.addToFavs", { name: displayName }));
    li.appendChild(btn);
    return li;
  }

  /** Ligne de la liste « Mes clubs » (favori) : crête + nom + bouton Retirer. */
  function buildFavRow(team) {
    var li = document.createElement("li");
    li.className = "settings-club";
    var club = clubById.get(team.id);
    li.appendChild(buildCrest(team.name, club ? club.logo : null));

    var displayName = resolveClubName(team.id, team.name);
    var name = document.createElement("span");
    name.className = "settings-club__name";
    name.textContent = displayName;
    li.appendChild(name);

    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn--ghost settings-club__action";
    btn.setAttribute("data-club-id", String(team.id));
    btn.textContent = t("settings.remove");
    btn.setAttribute("aria-label", t("settings.removeFromFavs", { name: displayName }));
    li.appendChild(btn);
    return li;
  }

  /** Ligne d'ordre de compétition : nom + flèches ↑ ↓ (disabled en bord). */
  function buildCompRow(comp, index, total) {
    var li = document.createElement("li");
    li.className = "settings-comp";
    li.setAttribute("data-comp-code", comp.code);

    var name = document.createElement("span");
    name.className = "settings-comp__name";
    name.textContent = comp.name;
    li.appendChild(name);

    var up = document.createElement("button");
    up.type = "button";
    up.className = "settings-comp__move";
    up.setAttribute("data-action", "comp-up");
    up.setAttribute("data-comp-code", comp.code);
    up.textContent = "\u2191"; // ↑
    up.disabled = index === 0;
    up.setAttribute("aria-label", t("settings.compUp", { name: comp.name }));
    li.appendChild(up);

    var down = document.createElement("button");
    down.type = "button";
    down.className = "settings-comp__move";
    down.setAttribute("data-action", "comp-down");
    down.setAttribute("data-comp-code", comp.code);
    down.textContent = "\u2193"; // ↓
    down.disabled = index === total - 1;
    down.setAttribute("aria-label", t("settings.compDown", { name: comp.name }));
    li.appendChild(down);

    return li;
  }

  /* ----------------------------------------------------------------------
     5. Rendu — zones « Mon football »
     ---------------------------------------------------------------------- */
  function filterClubs(query) {
    var normalizedQuery = normalizeName(query).trim();
    if (!normalizedQuery) return [];
    var words = normalizedQuery.split(/\s+/).filter(Boolean);
    var result = [];
    for (var i = 0; i < state.clubs.length; i++) {
      var club = state.clubs[i];
      // Chaque mot de la requête doit être trouvé dans AU MOINS UN des noms.
      var candidates = clubSearchNames(club);
      var ok = true;
      for (var w = 0; w < words.length; w++) {
        var found = false;
        for (var c = 0; c < candidates.length; c++) {
          if (candidates[c].indexOf(words[w]) !== -1) { found = true; break; }
        }
        if (!found) { ok = false; break; }
      }
      if (ok) result.push(club);
    }
    return result;
  }

  function renderClubResults() {
    var ul = els.clubResults;
    ul.replaceChildren();
    if (state.clubsStatus === "loading") {
      ul.setAttribute("aria-busy", "true");
      return;
    }
    ul.setAttribute("aria-busy", "false");
    if (state.clubsStatus !== "ready") return;
    var query = state.clubQuery.trim();
    if (!query) return; // invite affichée par renderClubStatus
    var matches = filterClubs(query);
    var shown = matches.slice(0, 20); // limite d'affichage
    for (var i = 0; i < shown.length; i++) {
      ul.appendChild(buildClubRow(shown[i]));
    }
  }

  function renderClubStatus() {
    var el = els.clubStatus;
    var retry = els.clubRetry;
    if (state.clubsStatus === "loading") {
      el.textContent = t("settings.clubLoading");
      retry.hidden = true;
      return;
    }
    if (state.clubsStatus === "error") {
      el.textContent = t("settings.clubError");
      retry.hidden = false;
      return;
    }
    retry.hidden = true;
    if (state.clubsStatus === "ready") {
      if (state.limitNotice) {
        el.textContent = t("settings.limit");
        return;
      }
      var query = state.clubQuery.trim();
      if (!query) {
        el.textContent = t("settings.clubPrompt");
        return;
      }
      if (filterClubs(query).length === 0) {
        el.textContent = t("settings.clubNoResults");
        return;
      }
      el.textContent = "";
      return;
    }
    el.textContent = "";
  }

  function renderFavList() {
    var ul = els.favList;
    var empty = els.favEmpty;
    ul.replaceChildren();
    var teams = [];
    try {
      var favorites = window.Pitchside.getFavorites();
      if (favorites && Array.isArray(favorites.teams)) teams = favorites.teams;
    } catch (err) {
      teams = [];
    }
    if (teams.length === 0) {
      empty.hidden = false;
      return;
    }
    empty.hidden = true;
    for (var i = 0; i < teams.length; i++) {
      ul.appendChild(buildFavRow(teams[i]));
    }
  }

  /** Ordre affiché : codes de compOrder présents dans competitions() d'abord,
   *  puis les autres dans l'ordre de competitions(). Ne lève jamais. */
  function getOrderedComps() {
    var comps = [];
    try {
      var result = window.Pitchside.competitions();
      if (Array.isArray(result)) comps = result;
    } catch (err) {
      return { error: true, comps: [] };
    }
    var settings;
    try {
      settings = window.Pitchside.getSettings();
    } catch (err) {
      settings = null;
    }
    var order = (settings && Array.isArray(settings.compOrder)) ? settings.compOrder : [];
    var byCode = new Map();
    for (var i = 0; i < comps.length; i++) {
      if (comps[i] && typeof comps[i].code === "string") byCode.set(comps[i].code, comps[i]);
    }
    var ordered = [];
    var seen = new Set();
    for (var o = 0; o < order.length; o++) {
      var code = order[o];
      if (typeof code === "string" && byCode.has(code) && !seen.has(code)) {
        ordered.push(byCode.get(code));
        seen.add(code);
      }
    }
    for (var c = 0; c < comps.length; c++) {
      var comp = comps[c];
      if (comp && typeof comp.code === "string" && !seen.has(comp.code)) {
        ordered.push(comp);
        seen.add(comp.code);
      }
    }
    return { error: false, comps: ordered };
  }

  function renderCompList() {
    var ol = els.compList;
    var status = els.compStatus;
    var retry = els.compRetry;
    ol.replaceChildren();
    var result = getOrderedComps();
    if (result.error) {
      status.textContent = t("settings.compError");
      retry.hidden = false;
      return;
    }
    retry.hidden = true;
    var comps = result.comps;
    if (comps.length === 0) {
      status.textContent = t("settings.compEmpty");
      return;
    }
    status.textContent = "";
    for (var i = 0; i < comps.length; i++) {
      ol.appendChild(buildCompRow(comps[i], i, comps.length));
    }
  }

  /* ----------------------------------------------------------------------
     6. Rendu — aperçu + démonstration du bandeau
     ---------------------------------------------------------------------- */
  function renderPreview(settings) {
    var scoreEl = els.previewScore;
    if (settings.spoiler) {
      // Aucun chiffre dans le DOM : texte traduit « Score masqué ».
      scoreEl.textContent = t("settings.scoreMasked");
      scoreEl.classList.add("is-spoiler");
    } else {
      var bdi = document.createElement("bdi");
      bdi.setAttribute("dir", "ltr");
      bdi.textContent = "2 \u2013 1"; // 2 – 1
      scoreEl.replaceChildren(bdi);
      scoreEl.classList.remove("is-spoiler");
    }
  }

  function updatePreviewBadges() {
    // Pastilles colorées SANS lettre : texte vide, classes conservées.
    var homeBadge = els.preview.querySelector(".settings-preview__badge--home");
    var awayBadge = els.preview.querySelector(".settings-preview__badge--away");
    if (homeBadge) homeBadge.textContent = "";
    if (awayBadge) awayBadge.textContent = "";
  }

  function renderTickerDemo(settings) {
    var demo = els.tickerDemo;
    demo.setAttribute("data-ticker", settings.ticker ? "on" : "off");
    var speed = settings.tickerSpeed;
    demo.setAttribute("data-speed",
      (speed === "slow" || speed === "normal" || speed === "fast") ? speed : "normal");
    var scores = toArray(demo.querySelectorAll(".settings-ticker-demo__score"));
    for (var i = 0; i < scores.length; i++) {
      var el = scores[i];
      if (settings.spoiler) {
        el.replaceChildren(document.createTextNode(t("settings.scoreMasked")));
      } else {
        var fake = el.getAttribute("data-fake") || "";
        var bdi = document.createElement("bdi");
        bdi.setAttribute("dir", "ltr");
        bdi.textContent = fake;
        el.replaceChildren(bdi);
      }
    }
  }

  /* ----------------------------------------------------------------------
     7. i18n — application du dictionnaire (portée document : couvre l'engrenage)
     ---------------------------------------------------------------------- */
  function applyI18n() {
    var dict = I18N[getLangSafe()] || I18N.fr;
    var textNodes = toArray(document.querySelectorAll("[data-settings-i18n]"));
    for (var i = 0; i < textNodes.length; i++) {
      var key = textNodes[i].getAttribute("data-settings-i18n");
      var value = dict[key];
      if (value) textNodes[i].textContent = value;
    }
    var ariaNodes = toArray(document.querySelectorAll("[data-settings-i18n-aria]"));
    for (var j = 0; j < ariaNodes.length; j++) {
      var ariaKey = ariaNodes[j].getAttribute("data-settings-i18n-aria");
      var ariaValue = dict[ariaKey];
      if (ariaValue) ariaNodes[j].setAttribute("aria-label", ariaValue);
    }
    var phNodes = toArray(document.querySelectorAll("[data-settings-i18n-placeholder]"));
    for (var k = 0; k < phNodes.length; k++) {
      var phKey = phNodes[k].getAttribute("data-settings-i18n-placeholder");
      var phValue = dict[phKey];
      if (phValue) phNodes[k].setAttribute("placeholder", phValue);
    }
    // Message du champ pseudo : suit le changement de langue (via t()).
    renderNameMessage();
  }

  /* ----------------------------------------------------------------------
     8. renderAll — resynchronise TOUTE l'UI à partir de l'API (jamais mise en cache)
     ---------------------------------------------------------------------- */
  function renderAll() {
    applyI18n();
    // Carte compte : mise à jour indépendamment du reste (avant tout retour anticipé).
    renderAccountCard();
    var settings;
    try {
      settings = window.Pitchside.getSettings();
    } catch (err) {
      settings = null;
    }
    if (!settings) return;

    var lang = getLangSafe();

    // Fuseau horaire
    renderTimeZone(settings.timeZone);

    // ids des équipes favorites (pour libellés Ajouter/Retirer)
    favTeamIds = new Set();
    try {
      var favorites = window.Pitchside.getFavorites();
      var teams = (favorites && Array.isArray(favorites.teams)) ? favorites.teams : [];
      for (var f = 0; f < teams.length; f++) favTeamIds.add(teams[f].id);
    } catch (err) { /* ignore */ }

    // Interrupteurs (aria-checked)
    els.favFirst.setAttribute("aria-checked", settings.favFirst ? "true" : "false");
    els.spoiler.setAttribute("aria-checked", settings.spoiler ? "true" : "false");
    els.ticker.setAttribute("aria-checked", settings.ticker ? "true" : "false");

    // Fieldset vitesse : désactivé (visuel + attribut) quand le ticker est éteint
    els.speedFieldset.disabled = !settings.ticker;
    els.speedFieldset.classList.toggle("is-disabled", !settings.ticker);
    for (var s = 0; s < speedRadios.length; s++) {
      speedRadios[s].checked = (speedRadios[s].value === settings.tickerSpeed);
    }

    // Radios langue
    for (var l = 0; l < langRadios.length; l++) {
      langRadios[l].checked = (langRadios[l].value === lang);
    }

    // Aperçu + badges (après applyI18n : noms déjà localisés)
    renderPreview(settings);
    updatePreviewBadges();

    // Démonstration du bandeau
    renderTickerDemo(settings);

    // Zones « Mon football »
    renderClubResults();
    renderClubStatus();
    renderFavList();
    renderCompList();
  }

  /* ----------------------------------------------------------------------
     9. Chargement des clubs
     ---------------------------------------------------------------------- */
  function ensureClubsLoaded() {
    if (clubsLoadAttempted) return;
    clubsLoadAttempted = true;
    loadClubs();
  }

  function loadClubs() {
    state.clubsStatus = "loading";
    renderClubResults();
    renderClubStatus();
    var promise;
    try {
      promise = window.Pitchside.loadClubs();
    } catch (err) {
      state.clubsStatus = "error";
      renderClubResults();
      renderClubStatus();
      return;
    }
    Promise.resolve(promise).then(function (clubs) {
      var list = Array.isArray(clubs) ? clubs : [];
      if (list.length === 0) {
        // [] = état ERREUR (les championnats ont normalement des clubs)
        state.clubs = [];
        state.clubsStatus = "error";
      } else {
        state.clubs = list;
        state.clubsStatus = "ready";
        clubById = new Map();
        for (var i = 0; i < list.length; i++) {
          var club = list[i];
          if (club && typeof club.id === "number") clubById.set(club.id, club);
        }
      }
      renderClubResults();
      renderClubStatus();
      renderFavList(); // logos des favoris résolus depuis state.clubs
    }).catch(function () {
      state.clubsStatus = "error";
      renderClubResults();
      renderClubStatus();
    });
  }

  /* ----------------------------------------------------------------------
     10. Actions — favoris, compétitions, interrupteurs, radios, réinitialisation
     ---------------------------------------------------------------------- */
  /* --- Carte « Mon compte » + suppression de compte --------------------- */

  /** Renvoie la copie utilisateur { displayName, email } ou null. Ne lève jamais. */
  function getUserSafe() {
    try {
      if (window.Pitchside && typeof window.Pitchside.getUser === "function") {
        var user = window.Pitchside.getUser();
        if (user && typeof user === "object") return user;
      }
    } catch (err) { /* ignore */ }
    return null;
  }

  function setDeleteError(message) {
    els.deleteError.textContent = message;
    els.deleteError.hidden = false;
  }

  function clearDeleteError() {
    els.deleteError.textContent = "";
    els.deleteError.hidden = true;
  }

  /** Vide le mot de passe et referme/réinitialise le formulaire de suppression. */
  function resetDeleteForm() {
    els.deleteForm.hidden = true;
    els.deletePassword.value = "";
    clearDeleteError();
  }

  /** Ferme le formulaire et rend le focus au bouton, sauf si la carte est cachée. */
  function closeDeleteForm() {
    resetDeleteForm();
    if (els.account && !els.account.hidden && els.delete) els.delete.focus();
  }

  /** Message « Connecté : {nom} ({email}) » construit UNIQUEMENT via
   *  createElement/textContent : nom et e-mail chacun dans un <bdi>. */
  function renderAccountUser(user) {
    var template = t("settings.signedIn");
    var parts = template.split(/\{(name|email)\}/);
    var nameBdi = document.createElement("bdi");
    nameBdi.textContent = user.displayName == null ? "" : String(user.displayName);
    var emailBdi = document.createElement("bdi");
    emailBdi.textContent = user.email == null ? "" : String(user.email);
    els.accountUser.replaceChildren();
    for (var i = 0; i < parts.length; i++) {
      if (parts[i] === "name") els.accountUser.appendChild(nameBdi);
      else if (parts[i] === "email") els.accountUser.appendChild(emailBdi);
      else if (parts[i] !== "") els.accountUser.appendChild(document.createTextNode(parts[i]));
    }
  }

  /** Resynchronise la carte compte : visible seulement si getUser() != null.
   *  Si l'utilisateur devient null : vider le mot de passe, masquer et
   *  réinitialiser le formulaire et l'erreur (sans focaliser un bouton caché).
   *  Resynchronise aussi le champ pseudo (syncNameInput, gardé contre les null). */
  function renderAccountCard() {
    var user = getUserSafe();
    syncNameInput(user);
    if (!els.account) return;
    if (!user) {
      els.account.hidden = true;
      els.accountUser.replaceChildren();
      resetDeleteForm();
      return;
    }
    els.account.hidden = false;
    renderAccountUser(user);
  }

  function onDeleteClick() {
    clearDeleteError();
    els.deleteForm.hidden = false;
    els.deletePassword.focus();
  }

  /** Traite le résultat de deleteAccount : { ok: true } ou { ok: false, error }. */
  function handleDeleteResult(result) {
    if (result && result.ok === true) {
      resetDeleteForm();
      renderAccountCard(); // la carte doit être masquée (déconnexion via l'API)
      announce(t("settings.deleted"));
      if (isOpen && els.title) els.title.focus();
      return;
    }
    var error = result ? result.error : null;
    if (error === "password") {
      setDeleteError(t("settings.wrongPassword"));
      els.deletePassword.value = "";
      if (!els.deleteForm.hidden) els.deletePassword.focus();
      return;
    }
    if (error === "rateLimited") {
      setDeleteError(t("settings.rateLimited"));
      return;
    }
    if (error === "session") {
      resetDeleteForm(); // la session a pu déclencher la déconnexion (pitchside:change)
      announce(t("settings.sessionExpired"));
      if (isOpen && els.title) els.title.focus();
      return;
    }
    // network, valeur inconnue, exception : message générique
    setDeleteError(t("settings.networkError"));
  }

  function onDeleteSubmit(event) {
    event.preventDefault();
    if (deleteBusy) return;
    var password = els.deletePassword.value; // lu au moment de l'envoi
    clearDeleteError();
    if (!password) {
      setDeleteError(t("settings.passwordRequired"));
      els.deletePassword.focus();
      return;
    }
    deleteBusy = true;
    els.deleteYes.disabled = true;
    els.deleteCancel.disabled = true;
    var promise;
    try {
      promise = window.Pitchside.deleteAccount(password);
    } catch (err) {
      promise = Promise.reject(err);
    }
    var finish = function () {
      // TOUJOURS exécuté : succès, erreur ou exception, formulaire fermé entre-temps.
      deleteBusy = false;
      els.deleteYes.disabled = false;
      els.deleteCancel.disabled = false;
    };
    Promise.resolve(promise).then(function (result) {
      try {
        handleDeleteResult(result);
      } finally {
        finish();
      }
    }, function () {
      try {
        handleDeleteResult({ ok: false, error: "network" });
      } finally {
        finish();
      }
    });
  }

  /* --- Champ pseudo (#settings-name-form) --------------------------------- */

  /** Lit le nom d'un utilisateur : user.display_name s'il est présent, sinon
   *  user.displayName, sinon "". Ne lève jamais. */
  function getUserName(user) {
    if (!user || typeof user !== "object") return "";
    if (user.display_name != null) return String(user.display_name);
    if (user.displayName != null) return String(user.displayName);
    return "";
  }

  /** Écrit nameMessage (traduit via t()) dans le DOM. Un seul message à la
   *  fois : erreur XOR statut. Ne lève jamais si un élément manque. */
  function renderNameMessage() {
    if (!els.nameError || !els.nameStatus) return;
    if (!nameMessage) {
      els.nameError.textContent = "";
      els.nameError.hidden = true;
      els.nameStatus.textContent = "";
      return;
    }
    var text = t(nameMessage.key);
    if (nameMessage.kind === "error") {
      els.nameError.textContent = text;
      els.nameError.hidden = false;
      els.nameStatus.textContent = "";
    } else {
      els.nameStatus.textContent = text;
      els.nameError.textContent = "";
      els.nameError.hidden = true;
    }
  }

  /** Définit le message affiché (kind + clé) puis le rend. */
  function setNameMessage(kind, key) {
    nameMessage = { kind: kind, key: key };
    renderNameMessage();
  }

  /** Efface le message du champ pseudo (status + error + hidden + état). */
  function clearNameMessage() {
    nameMessage = null;
    renderNameMessage();
  }

  /** Pose ou retire aria-invalid sur le champ pseudo. */
  function setNameFieldInvalid(invalid) {
    if (!els.nameInput) return;
    if (invalid) els.nameInput.setAttribute("aria-invalid", "true");
    else els.nameInput.removeAttribute("aria-invalid");
  }

  /** Resynchronise le champ pseudo depuis l'API, SANS écraser une saisie en
   *  cours : préremplissage seulement si !nameDirty && !nameBusy, jamais sur
   *  un champ focalisé avec une valeur différente. Déconnexion : vide le
   *  champ et les messages (nameBusy inchangé : finish() s'en charge). */
  function syncNameInput(user) {
    if (!els.nameInput) return;
    if (!user) {
      els.nameInput.value = "";
      nameDirty = false;
      clearNameMessage();
      setNameFieldInvalid(false);
      return;
    }
    if (nameDirty || nameBusy) return;
    var current = getUserName(user);
    if (els.nameInput.value === current) return;
    if (document.activeElement === els.nameInput) return; // focalisé : ne pas écraser
    els.nameInput.value = current;
  }

  /** Traite le résultat de updateProfile : { ok: true } ou { ok: false, error }.
   *  Ne rejette jamais. Le pseudo saisi (trimmed) sert de repli au succès. */
  function handleNameResult(result, trimmed) {
    if (result && result.ok === true) {
      var user = getUserSafe();
      if (!user) return; // déconnecté entre-temps : le message est effacé à la déconnexion
      nameDirty = false;
      if (els.nameInput) {
        els.nameInput.value = getUserName(user) || trimmed;
        els.nameInput.removeAttribute("aria-invalid");
      }
      setNameMessage("status", "settings.nameSaved");
      return;
    }
    var error = result ? result.error : null;
    if (error === "validation") {
      nameDirty = true; // on conserve la saisie
      setNameFieldInvalid(true);
      if (els.nameInput) els.nameInput.focus();
      setNameMessage("error", "settings.nameRejected");
      return;
    }
    if (error === "rateLimited") {
      // Pas d'aria-invalid ; la saisie est conservée.
      setNameMessage("error", "settings.rateLimited");
      return;
    }
    if (error === "session") {
      // app.js déconnecte et émet pitchside:change → renderAccountCard nettoie.
      if (getUserSafe()) {
        // Repli : l'utilisateur est toujours présent, on l'indique clairement.
        setNameMessage("error", "settings.sessionExpired");
      }
      return;
    }
    // network, valeur inconnue, exception : message générique, saisie conservée.
    setNameMessage("error", "settings.nameNetwork");
  }

  function onNameInput() {
    nameDirty = true; // une saisie n'est jamais écrasée par le préremplissage
    clearNameMessage();
    setNameFieldInvalid(false);
  }

  function onNameSubmit(event) {
    event.preventDefault();
    if (nameBusy) return; // anti double envoi
    if (!els.nameInput || !els.nameSave) return;
    var trimmed = String(els.nameInput.value).trim();
    // Longueur en points de code (2 à 30), comme len() côté backend Python.
    var length = Array.from(trimmed).length;
    if (length < 2 || length > 30) {
      setNameFieldInvalid(true);
      setNameMessage("error", "settings.nameLength");
      els.nameInput.focus();
      return; // aucun appel API
    }
    clearNameMessage(); // efface les messages précédents
    nameBusy = true;
    els.nameSave.disabled = true;
    var promise;
    try {
      promise = window.Pitchside.updateProfile(trimmed);
    } catch (err) {
      promise = Promise.reject(err); // throw synchrone → échec réseau
    }
    var finish = function () {
      // TOUJOURS exécuté : succès, erreur ou exception, déconnexion entre-temps.
      nameBusy = false;
      els.nameSave.disabled = false;
    };
    Promise.resolve(promise).then(function (result) {
      try {
        handleNameResult(result, trimmed);
      } finally {
        finish();
      }
    }, function () {
      try {
        handleNameResult({ ok: false, error: "network" }, trimmed);
      } finally {
        finish();
      }
    });
  }

  /* --- Fuseau horaire ----------------------------------------------------- */

  var TZ_MIN = -12;
  var TZ_MAX = 14;

  /** Décalage actuel de l'appareil, en heures (peut valoir 5.5). */
  function deviceOffset() {
    return -new Date().getTimezoneOffset() / 60;
  }

  /** Décalage en heures d'une valeur de réglage. "Etc/GMT-3" vaut +3. */
  function offsetOf(timeZone) {
    if (timeZone === "device") return deviceOffset();
    var match = /^Etc\/GMT([+-])(\d+)$/.exec(timeZone || "");
    if (!match) return 0;
    return (match[1] === "-" ? 1 : -1) * Number(match[2]);
  }

  function zoneFromOffset(offset) {
    if (offset === 0) return "UTC";
    return "Etc/GMT" + (offset > 0 ? "-" : "+") + Math.abs(offset);
  }

  function offsetLabel(offset) {
    if (offset === 0) return "GMT";
    var abs = Math.abs(offset);
    var minutes = Math.round((abs % 1) * 60);
    return "GMT" + (offset > 0 ? "+" : "\u2212") + Math.floor(abs)
      + (minutes ? ":" + minutes : "");
  }

  /** aria-disabled (et non disabled) : le bouton garde le focus clavier. */
  function setTzLimit(button, reached) {
    if (!button) return;
    button.setAttribute("aria-disabled", reached ? "true" : "false");
    button.style.opacity = reached ? "0.4" : "";
  }

  function renderTimeZone(timeZone) {
    var offset = offsetOf(timeZone);
    if (els.tzValue) els.tzValue.textContent = offsetLabel(offset);
    if (els.tzDevice) {
      els.tzDevice.setAttribute("aria-checked", timeZone === "device" ? "true" : "false");
    }
    setTzLimit(els.tzMinus, offset <= TZ_MIN);
    setTzLimit(els.tzPlus, offset >= TZ_MAX);
  }

  function saveTimeZone(value) {
    try {
      window.Pitchside.setSettings({ timeZone: value });
    } catch (err) {
      announce(t("settings.error"));
    }
  }

  /** Avance ou recule d'une heure ; quitte le mode « heure de mon appareil ». */
  function stepTimeZone(step) {
    var current = offsetOf(window.Pitchside.getSettings().timeZone);
    var next = step > 0 ? Math.floor(current) + 1 : Math.ceil(current) - 1;
    if (next < TZ_MIN || next > TZ_MAX) return;
    saveTimeZone(zoneFromOffset(next));
  }

  function onTimeZoneDevice() {
    var current = window.Pitchside.getSettings().timeZone;
    if (current !== "device") {
      saveTimeZone("device");
      return;
    }
    // Désactivation : on garde l'heure entière la plus proche de l'appareil.
    var offset = Math.round(deviceOffset());
    saveTimeZone(zoneFromOffset(Math.max(TZ_MIN, Math.min(TZ_MAX, offset))));
  }

  function focusClubButton(clubId) {
    var buttons = toArray(els.clubResults.querySelectorAll("[data-club-id]"));
    for (var i = 0; i < buttons.length; i++) {
      if (buttons[i].getAttribute("data-club-id") === String(clubId)) {
        buttons[i].focus();
        return;
      }
    }
    els.clubSearch.focus();
  }

  function handleTeamToggle(clubId, clubName) {
    var beforeTeams = [];
    try {
      var before = window.Pitchside.getFavorites();
      if (before && Array.isArray(before.teams)) beforeTeams = before.teams;
    } catch (err) { beforeTeams = []; }
    var wasFav = false;
    for (var i = 0; i < beforeTeams.length; i++) {
      if (beforeTeams[i].id === clubId) { wasFav = true; break; }
    }
    var after;
    try {
      after = window.Pitchside.toggleTeam(clubId, clubName);
    } catch (err) {
      announce(t("settings.error"));
      return;
    }
    // toggleTeam émet « pitchside:change » (renderAll déjà effectué).
    var afterTeams = (after && Array.isArray(after.teams)) ? after.teams : [];
    var nowFav = false;
    for (var j = 0; j < afterTeams.length; j++) {
      if (afterTeams[j].id === clubId) { nowFav = true; break; }
    }
    // Ajout refusé (limite) : le favori n'apparaît pas dans le retour.
    state.limitNotice = (!wasFav && !nowFav);
    renderClubStatus();
    focusClubButton(clubId);
  }

  function onClubResultsClick(event) {
    var btn = event.target.closest("[data-club-id]");
    if (!btn || !els.clubResults.contains(btn)) return;
    var clubId = Number(btn.getAttribute("data-club-id"));
    if (!Number.isInteger(clubId) || clubId < 1) return;
    var club = clubById.get(clubId);
    var clubName = club ? club.name : "";
    handleTeamToggle(clubId, clubName);
  }

  function focusAfterFavRemove(removedIndex) {
    var buttons = toArray(els.favList.querySelectorAll("[data-club-id]"));
    if (buttons.length === 0) {
      els.clubSearch.focus();
      return;
    }
    var targetIndex = removedIndex;
    if (targetIndex >= buttons.length) targetIndex = buttons.length - 1;
    if (targetIndex < 0) targetIndex = 0;
    if (buttons[targetIndex]) { buttons[targetIndex].focus(); return; }
    els.clubSearch.focus();
  }

  function onFavListClick(event) {
    var btn = event.target.closest("[data-club-id]");
    if (!btn || !els.favList.contains(btn)) return;
    var teamId = Number(btn.getAttribute("data-club-id"));
    if (!Number.isInteger(teamId) || teamId < 1) return;
    var teams = [];
    try {
      var favorites = window.Pitchside.getFavorites();
      if (favorites && Array.isArray(favorites.teams)) teams = favorites.teams;
    } catch (err) { teams = []; }
    var removedIndex = -1;
    var teamName = "";
    for (var i = 0; i < teams.length; i++) {
      if (teams[i].id === teamId) {
        removedIndex = i;
        teamName = teams[i].name;
        break;
      }
    }
    try {
      window.Pitchside.toggleTeam(teamId, teamName); // retire le favori
    } catch (err) {
      announce(t("settings.error"));
      return;
    }
    focusAfterFavRemove(removedIndex);
  }

  function focusCompButton(code, action) {
    var rows = toArray(els.compList.querySelectorAll("[data-comp-code]"));
    var sameBtn = null;
    var otherBtn = null;
    for (var i = 0; i < rows.length; i++) {
      if (rows[i].getAttribute("data-comp-code") !== code) continue;
      var upBtn = rows[i].querySelector('[data-action="comp-up"]');
      var downBtn = rows[i].querySelector('[data-action="comp-down"]');
      if (action === "up") { sameBtn = upBtn; otherBtn = downBtn; }
      else { sameBtn = downBtn; otherBtn = upBtn; }
      break;
    }
    if (sameBtn && !sameBtn.disabled) { sameBtn.focus(); return; }
    if (otherBtn && !otherBtn.disabled) { otherBtn.focus(); return; }
    var title = document.getElementById("settings-comp-title") ||
      document.getElementById("settings-football-title");
    if (title) title.focus();
  }

  function handleCompMove(code, direction) {
    var result = getOrderedComps();
    if (result.error) return;
    var comps = result.comps;
    var index = -1;
    for (var i = 0; i < comps.length; i++) {
      if (comps[i].code === code) { index = i; break; }
    }
    if (index === -1) return;
    var targetIndex = (direction === "up") ? index - 1 : index + 1;
    if (targetIndex < 0 || targetIndex >= comps.length) return;
    var newOrder = [];
    for (var c = 0; c < comps.length; c++) newOrder.push(comps[c].code);
    var tmp = newOrder[index];
    newOrder[index] = newOrder[targetIndex];
    newOrder[targetIndex] = tmp;
    try {
      window.Pitchside.setSettings({ compOrder: newOrder });
    } catch (err) {
      announce(t("settings.error"));
      return;
    }
    // setSettings émet « pitchside:change » (renderAll déjà effectué).
    var movedCode = comps[index].code;
    var movedName = comps[index].name;
    focusCompButton(movedCode, direction);
    announce(t("settings.compPosition", {
      name: movedName,
      pos: targetIndex + 1,
      total: comps.length
    }));
  }

  function onCompListClick(event) {
    var btn = event.target.closest("[data-action]");
    if (!btn || !els.compList.contains(btn)) return;
    if (btn.disabled) return;
    var action = btn.getAttribute("data-action");
    var code = btn.getAttribute("data-comp-code");
    if (!code) return;
    if (action === "comp-up") handleCompMove(code, "up");
    else if (action === "comp-down") handleCompMove(code, "down");
  }

  function onSwitchClick(key) {
    return function () {
      try {
        var current = window.Pitchside.getSettings()[key];
        window.Pitchside.setSettings(patchForSwitch(key, !current));
      } catch (err) {
        announce(t("settings.error"));
      }
    };
  }

  function patchForSwitch(key, value) {
    var patch = {};
    patch[key] = value;
    return patch;
  }

  function onSpeedChange(event) {
    var radio = event.currentTarget;
    if (!radio.checked) return;
    var value = radio.value;
    if (value !== "slow" && value !== "normal" && value !== "fast") return;
    try {
      window.Pitchside.setSettings({ tickerSpeed: value });
    } catch (err) {
      announce(t("settings.error"));
    }
  }

  function onLangChange(event) {
    var radio = event.currentTarget;
    if (!radio.checked) return;
    var value = radio.value;
    if (value !== "fr" && value !== "en" && value !== "ar") return;
    try {
      window.Pitchside.setLanguage(value);
    } catch (err) { /* langue invalide ignorée par l'API */ }
  }

  function closeResetConfirm() {
    els.resetConfirm.hidden = true;
    els.reset.focus();
  }

  function onResetClick() {
    els.resetConfirm.hidden = false;
    els.resetYes.focus();
  }

  function onResetConfirmYes() {
    try {
      window.Pitchside.resetSettings(); // ne touche NI aux favoris NI à la langue
    } catch (err) {
      announce(t("settings.error"));
    }
    els.resetConfirm.hidden = true;
    renderAll();
    els.reset.focus();
    announce(t("settings.resetDone"));
  }

  function onClubSearchInput() {
    state.clubQuery = els.clubSearch.value;
    state.limitNotice = false; // une nouvelle saisie efface le message de limite
    renderClubResults();
    renderClubStatus();
  }

  /* ----------------------------------------------------------------------
     11. Routage / ouverture / fermeture de la vue
     ---------------------------------------------------------------------- */
  function showView() {
    document.body.classList.add("settings-open");
    els.view.hidden = false;
    els.gear.setAttribute("aria-expanded", "true");
  }

  function hideView() {
    document.body.classList.remove("settings-open");
    els.view.hidden = true;
    els.gear.setAttribute("aria-expanded", "false");
  }

  function openView(options) {
    if (isOpen) return;
    var push = !!(options && options.push);
    if (push) {
      history.pushState({ pitchsideSettings: true }, "", "#parametres");
      pushedByUs = true;
    } else {
      pushedByUs = false;
    }
    isOpen = true;
    savedScroll = window.scrollY;
    showView();
    window.scrollTo(0, 0);
    if (els.title) els.title.focus();
    ensureClubsLoaded();
    renderAll();
  }

  function closeView(options) {
    if (!isOpen) return;
    var restoreFocus = !!(options && options.restoreFocus);
    var active = document.activeElement;
    var focusIn = !!(active && (els.view.contains(active) || active === document.body));
    isOpen = false;
    hideView();
    if (els.resetConfirm && !els.resetConfirm.hidden) els.resetConfirm.hidden = true;
    // Vide le mot de passe et réinitialise le formulaire de suppression (sans focaliser de caché).
    if (els.deleteForm) resetDeleteForm();
    window.scrollTo(0, savedScroll);
    if (restoreFocus && focusIn && els.gear) els.gear.focus();
  }

  function requestClose() {
    if (!isOpen) return;
    if (pushedByUs) {
      history.back(); // le popstate (syncFromLocation) ferme la vue
    } else {
      history.replaceState(null, "", location.pathname + location.search);
      closeView({ restoreFocus: true });
    }
  }

  function syncFromLocation() {
    var shouldBeOpen = window.location.hash === "#parametres";
    if (shouldBeOpen && !isOpen) {
      openView({ push: false });
    } else if (!shouldBeOpen && isOpen) {
      closeView({ restoreFocus: true });
    }
  }

  function onKeydown(event) {
    if (event.key !== "Escape") return;
    if (!isOpen) return; // vue fermée : rien à faire ici (app.js gère la modale)
    var modal = document.getElementById("auth-modal");
    if (modal && !modal.hidden) return; // modale visible : app.js la referme
    if (els.deleteForm && !els.deleteForm.hidden) {
      // Formulaire de suppression visible : Échap le referme en premier.
      event.preventDefault();
      closeDeleteForm();
      return;
    }
    if (els.resetConfirm && !els.resetConfirm.hidden) {
      event.preventDefault();
      closeResetConfirm();
      return;
    }
    event.preventDefault();
    requestClose();
  }

  /* ----------------------------------------------------------------------
     12. Échec d'amorçage (window.Pitchside absent) : message + ouverture minimale
     ---------------------------------------------------------------------- */
  function bootFailed() {
    var message = t("settings.bootError");
    if (els.status) els.status.textContent = message;
    if (els.clubStatus) els.clubStatus.textContent = message;
    if (els.gear) {
      els.gear.addEventListener("click", function () {
        if (isOpen) return;
        isOpen = true;
        savedScroll = window.scrollY;
        showView();
        window.scrollTo(0, 0);
        if (els.title) els.title.focus();
      });
    }
    if (els.back) {
      els.back.addEventListener("click", function () {
        if (!isOpen) return;
        isOpen = false;
        hideView();
        window.scrollTo(0, savedScroll);
        if (els.gear) els.gear.focus();
      });
    }
  }

  /* ----------------------------------------------------------------------
     13. Cache des éléments + liaison des événements
     ---------------------------------------------------------------------- */
  function cacheEls() {
    els.view = document.getElementById("parametres");
    els.gear = document.getElementById("btn-settings");
    els.back = document.getElementById("settings-back");
    els.title = document.getElementById("settings-title");
    els.status = document.getElementById("settings-status");
    els.preview = document.getElementById("settings-preview");
    els.previewScore = document.getElementById("settings-preview-score");
    els.previewStatus = document.getElementById("settings-preview-status");
    els.clubSearch = document.getElementById("settings-club-search");
    els.clubStatus = document.getElementById("settings-club-status");
    els.clubRetry = document.getElementById("settings-club-retry");
    els.clubResults = document.getElementById("settings-club-results");
    els.favList = document.getElementById("settings-fav-list");
    els.favEmpty = document.getElementById("settings-fav-empty");
    els.favStatus = document.getElementById("settings-fav-status");
    els.favFirst = document.getElementById("settings-fav-first");
    els.compList = document.getElementById("settings-comp-list");
    els.compStatus = document.getElementById("settings-comp-status");
    els.compRetry = document.getElementById("settings-comp-retry");
    els.spoiler = document.getElementById("settings-spoiler");
    els.ticker = document.getElementById("settings-ticker");
    els.speedFieldset = document.getElementById("settings-speed-fieldset");
    els.tickerDemo = document.getElementById("settings-ticker-demo");
    els.reset = document.getElementById("settings-reset");
    els.resetConfirm = document.getElementById("settings-reset-confirm");
    els.resetYes = document.getElementById("settings-reset-confirm-yes");
    els.resetCancel = document.getElementById("settings-reset-cancel");
    els.account = document.getElementById("settings-account");
    els.accountUser = document.getElementById("settings-account-user");
    els.delete = document.getElementById("settings-delete");
    els.deleteForm = document.getElementById("settings-delete-form");
    els.deletePassword = document.getElementById("settings-delete-password");
    els.deleteError = document.getElementById("settings-delete-error");
    els.deleteYes = document.getElementById("settings-delete-yes");
    els.deleteCancel = document.getElementById("settings-delete-cancel");
    els.nameForm = document.getElementById("settings-name-form");
    els.nameInput = document.getElementById("settings-name");
    els.nameSave = document.getElementById("settings-name-save");
    els.nameError = document.getElementById("settings-name-error");
    els.nameStatus = document.getElementById("settings-name-status");
    els.tzMinus = document.getElementById("settings-tz-minus");
    els.tzPlus = document.getElementById("settings-tz-plus");
    els.tzValue = document.getElementById("settings-tz-value");
    els.tzDevice = document.getElementById("settings-tz-device");
    speedRadios = toArray(document.querySelectorAll('input[name="settings-ticker-speed"]'));
    langRadios = toArray(document.querySelectorAll('input[name="settings-lang"]'));
  }

  function bindEvents() {
    els.gear.addEventListener("click", function () {
      openView({ push: window.location.hash !== "#parametres" });
    });
    els.back.addEventListener("click", requestClose);
    // Capture : observé AVANT le gestionnaire de modale d'app.js (Escape).
    document.addEventListener("keydown", onKeydown, true);

    els.clubSearch.addEventListener("input", onClubSearchInput);
    els.clubResults.addEventListener("click", onClubResultsClick);
    els.favList.addEventListener("click", onFavListClick);
    els.compList.addEventListener("click", onCompListClick);
    els.clubRetry.addEventListener("click", function () { loadClubs(); });
    els.compRetry.addEventListener("click", function () { renderCompList(); });

    els.favFirst.addEventListener("click", onSwitchClick("favFirst"));
    els.spoiler.addEventListener("click", onSwitchClick("spoiler"));
    els.ticker.addEventListener("click", onSwitchClick("ticker"));

    for (var s = 0; s < speedRadios.length; s++) {
      speedRadios[s].addEventListener("change", onSpeedChange);
    }
    for (var l = 0; l < langRadios.length; l++) {
      langRadios[l].addEventListener("change", onLangChange);
    }

    els.reset.addEventListener("click", onResetClick);
    els.resetCancel.addEventListener("click", closeResetConfirm);
    els.resetYes.addEventListener("click", onResetConfirmYes);

    // Suppression de compte
    els.delete.addEventListener("click", onDeleteClick);
    els.deleteCancel.addEventListener("click", closeDeleteForm);
    els.deleteForm.addEventListener("submit", onDeleteSubmit);

    // Pseudo (formulaire #settings-name-form) : éléments possibilitynels
    if (els.nameInput) els.nameInput.addEventListener("input", onNameInput);
    if (els.nameForm) els.nameForm.addEventListener("submit", onNameSubmit);

    // Fuseau horaire
    if (els.tzMinus) els.tzMinus.addEventListener("click", function () { stepTimeZone(-1); });
    if (els.tzPlus) els.tzPlus.addEventListener("click", function () { stepTimeZone(1); });
    if (els.tzDevice) els.tzDevice.addEventListener("click", onTimeZoneDevice);
  }

  /* ----------------------------------------------------------------------
     14. Amorçage
     ---------------------------------------------------------------------- */
  function onPitchsideChange() {
    // Resynchronise l'UI SANS réécrire les réglages (pas de boucle infinie).
    renderAll();
  }

  function init() {
    cacheEls();
    if (!els.view) return; // vue absente : rien à faire
    if (!hasPitchside()) {
      bootFailed();
      return;
    }
    bindEvents();
    window.addEventListener("pitchside:change", onPitchsideChange);
    window.addEventListener("popstate", syncFromLocation);
    window.addEventListener("hashchange", syncFromLocation);
    if (window.location.hash === "#parametres") {
      openView({ push: false }); // deep link : n'écrit pas l'historique
    } else {
      renderAll();
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else {
    init();
  }
})();