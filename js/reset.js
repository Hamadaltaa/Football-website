/* ==========================================================================
   Pitchside — reset.js
   Page « Nouveau mot de passe » (reset.html?lang=fr|en|ar#token=...) et
   « Mot de passe oublié » (sans jeton valide, ou depuis le bloc « lien
   invalide »). Contrats API (backend existant, non modifiés) :
     POST /api/auth/reset  { token, password }
       → 204 succès (sans corps)
       → 400 { detail: { code: "RESET_INVALID" } } lien invalide/expiré
       → 429 trop de tentatives
     POST /api/auth/forgot { email, lang }  (lang ∈ "fr"|"en"|"ar")
       → 202 succès { ok:true } : message identique que le compte existe
         ou non (aucune révélation d'existence)
       → 429 trop de tentatives
       → 503 ou tout autre statut/corps → message générique
   Conventions réutilisées de js/team.js et js/app.js : API_BASE/timeout,
   localStorage "pitchside.lang" / "pitchside.token", objet I18N complet
   FR/EN/AR, applyStaticI18n ([data-i18n], [data-i18n-aria], meta description,
   document.title), champs dir="ltr" pour la saisie latine.
   Sécurité : le jeton de réinitialisation est conservé UNIQUEMENT en mémoire
   (fermeture) ; jamais dans localStorage/sessionStorage, le DOM, l'URL, les
   journaux ou une requête autre que le POST final. L'adresse e-mail n'est
   JAMAIS stockée (ni localStorage/sessionStorage, ni URL, ni cookie, ni
   console.log). Le fragment #token=... est retiré de la barre d'adresse dès
   l'init. Rendu 100 % DOM (textContent / setAttribute), aucun innerHTML avec
   des données, aucun console.log.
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
  const STORAGE_LANG = "pitchside.lang";
  const STORAGE_TOKEN = "pitchside.token";
  const VALID_LANGS = new Set(["fr", "en", "ar"]);

  // Validation e-mail pragmatique (sans bibliothèque) : local @ domaine.TLD,
  // sans espace ; 254 caractères = limite usuelle des serveurs de messagerie.
  const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  const EMAIL_MAX_LENGTH = 254;

  /* --------------------------------------------------------------------------
     2. Traductions (FR / EN / AR complètes)
     -------------------------------------------------------------------------- */

  const I18N = {
    fr: {
      "meta.title": "Pitchside — Nouveau mot de passe",
      "meta.description": "Choisis un nouveau mot de passe pour ton compte Pitchside.",
      "a11y.skip": "Aller au contenu",
      "brand.tag": "FOOTBALL",
      "actions.langLabel": "Langue",
      "nav.home": "Accueil",
      "nav.back": "Retour à l'accueil",
      "nav.aria": "Navigation principale",
      "reset.title": "Nouveau mot de passe",
      "reset.password": "Nouveau mot de passe",
      "reset.confirm": "Confirme le mot de passe",
      "reset.hint": "8 à 128 caractères.",
      "reset.submit": "Enregistrer le mot de passe",
      "reset.submitting": "Enregistrement…",
      "reset.err.length": "Le mot de passe doit contenir entre 8 et 128 caractères.",
      "reset.err.mismatch": "Les mots de passe ne correspondent pas.",
      "reset.err.invalid": "Ce lien de réinitialisation est invalide ou expiré.",
      "reset.err.rate": "Trop de tentatives. Réessaie dans quelques minutes.",
      "reset.err.network": "Serveur injoignable. Vérifie ta connexion.",
      "reset.err.timeout": "Le serveur met trop de temps à répondre.",
      "reset.err.generic": "Impossible de réinitialiser le mot de passe. Réessaie dans un instant.",
      "reset.success": "Ton mot de passe a été modifié. Tu peux maintenant te connecter avec le nouveau.",
      "reset.home": "Retour à l'accueil",
      "forgot.meta.title": "Pitchside — Mot de passe oublié",
      "forgot.meta.description": "Reçois un lien pour réinitialiser ton mot de passe Pitchside.",
      "forgot.title": "Mot de passe oublié",
      "forgot.email": "Adresse e-mail",
      "forgot.submit": "Envoyer le lien",
      "forgot.submitting": "Envoi…",
      "forgot.request": "Demander un nouveau lien",
      "forgot.success": "Si un compte existe pour cette adresse, un e-mail vient d'être envoyé. Pense à vérifier les spams. Le lien est valable 30 minutes.",
      "forgot.err.email": "Adresse e-mail invalide. Vérifie la saisie.",
      "forgot.err.rate": "Trop de tentatives. Réessaie dans quelques minutes.",
      "forgot.err.network": "Serveur injoignable. Vérifie ta connexion.",
      "forgot.err.timeout": "Le serveur met trop de temps à répondre.",
      "forgot.err.generic": "Impossible d'envoyer le lien de réinitialisation. Réessaie dans un instant.",
      "footer.note": "Pitchside — scores en direct, actualités et classements de football.",
      "footer.privacy": "Confidentialité",
      "footer.legal": "Mentions légales",
      "footer.logos": "Les logos et écussons appartiennent à leurs propriétaires respectifs. Pitchside n'est affilié à aucun club, ligue ou compétition.",
      "footer.aria": "Liens de pied de page",
    },
    en: {
      "meta.title": "Pitchside — New password",
      "meta.description": "Choose a new password for your Pitchside account.",
      "a11y.skip": "Skip to content",
      "brand.tag": "FOOTBALL",
      "actions.langLabel": "Language",
      "nav.home": "Home",
      "nav.back": "Back to home",
      "nav.aria": "Main navigation",
      "reset.title": "New password",
      "reset.password": "New password",
      "reset.confirm": "Confirm password",
      "reset.hint": "8 to 128 characters.",
      "reset.submit": "Save password",
      "reset.submitting": "Saving…",
      "reset.err.length": "The password must be between 8 and 128 characters.",
      "reset.err.mismatch": "The passwords do not match.",
      "reset.err.invalid": "This reset link is invalid or has expired.",
      "reset.err.rate": "Too many attempts. Try again in a few minutes.",
      "reset.err.network": "Server unreachable. Check your connection.",
      "reset.err.timeout": "The server is taking too long to respond.",
      "reset.err.generic": "Could not reset the password. Try again in a moment.",
      "reset.success": "Your password has been changed. You can now log in with the new one.",
      "reset.home": "Back to home",
      "forgot.meta.title": "Pitchside — Forgot password",
      "forgot.meta.description": "Get a link to reset your Pitchside password.",
      "forgot.title": "Forgot password",
      "forgot.email": "Email address",
      "forgot.submit": "Send the link",
      "forgot.submitting": "Sending…",
      "forgot.request": "Request a new link",
      "forgot.success": "If an account exists for this address, an email has just been sent. Remember to check your spam folder. The link is valid for 30 minutes.",
      "forgot.err.email": "Invalid email address. Check your entry.",
      "forgot.err.rate": "Too many attempts. Try again in a few minutes.",
      "forgot.err.network": "Server unreachable. Check your connection.",
      "forgot.err.timeout": "The server is taking too long to respond.",
      "forgot.err.generic": "Could not send the reset link. Try again in a moment.",
      "footer.note": "Pitchside — live scores, news and football standings.",
      "footer.privacy": "Privacy",
      "footer.legal": "Legal notice",
      "footer.logos": "Logos and crests belong to their respective owners. Pitchside is not affiliated with any club, league or competition.",
      "footer.aria": "Footer links",
    },
    ar: {
      "meta.title": "Pitchside — كلمة مرور جديدة",
      "meta.description": "اختر كلمة مرور جديدة لحسابك في Pitchside.",
      "a11y.skip": "الانتقال إلى المحتوى",
      "brand.tag": "كرة القدم",
      "actions.langLabel": "اللغة",
      "nav.home": "الرئيسية",
      "nav.back": "العودة إلى الرئيسية",
      "nav.aria": "التنقل الرئيسي",
      "reset.title": "كلمة مرور جديدة",
      "reset.password": "كلمة المرور الجديدة",
      "reset.confirm": "تأكيد كلمة المرور",
      "reset.hint": "من 8 إلى 128 حرفًا.",
      "reset.submit": "حفظ كلمة المرور",
      "reset.submitting": "جارٍ الحفظ…",
      "reset.err.length": "يجب أن تحتوي كلمة المرور على 8 إلى 128 حرفًا.",
      "reset.err.mismatch": "كلمتا المرور غير متطابقتين.",
      "reset.err.invalid": "رابط إعادة التعيين هذا غير صالح أو منتهي الصلاحية.",
      "reset.err.rate": "محاولات كثيرة جدًا. أعد المحاولة بعد بضع دقائق.",
      "reset.err.network": "تعذّر الوصول إلى الخادم. تحقق من اتصالك.",
      "reset.err.timeout": "الخادم يستغرق وقتًا طويلاً في الرد.",
      "reset.err.generic": "تعذّر إعادة تعيين كلمة المرور. حاول مجددًا بعد قليل.",
      "reset.success": "تم تغيير كلمة المرور. يمكنك الآن تسجيل الدخول بكلمة المرور الجديدة.",
      "reset.home": "العودة إلى الرئيسية",
      "forgot.meta.title": "Pitchside — نسيت كلمة المرور",
      "forgot.meta.description": "احصل على رابط لإعادة تعيين كلمة المرور الخاصة بك في Pitchside.",
      "forgot.title": "نسيت كلمة المرور",
      "forgot.email": "البريد الإلكتروني",
      "forgot.submit": "إرسال الرابط",
      "forgot.submitting": "جارٍ الإرسال…",
      "forgot.request": "اطلب رابطًا جديدًا",
      "forgot.success": "إذا كان هناك حساب مرتبط بهذا العنوان، فقد أُرسل للتو بريد إلكتروني. تذكّر التحقق من مجلد الرسائل المزعجة. الرابط صالح لمدة 30 دقيقة.",
      "forgot.err.email": "البريد الإلكتروني غير صالح. تحقق من الإدخال.",
      "forgot.err.rate": "محاولات كثيرة جدًا. أعد المحاولة بعد بضع دقائق.",
      "forgot.err.network": "تعذّر الوصول إلى الخادم. تحقق من اتصالك.",
      "forgot.err.timeout": "الخادم يستغرق وقتًا طويلاً في الرد.",
      "forgot.err.generic": "تعذّر إرسال رابط إعادة التعيين. حاول مجددًا بعد قليل.",
      "footer.note": "Pitchside — النتائج المباشرة والأخبار وترتيب كرة القدم.",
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
    token: null,        // jeton de réinitialisation : en mémoire uniquement
    mode: "reset",      // reset (nouveau mot de passe) | forgot (mot de passe oublié)
    view: "form",       // form | invalid | reset-success | forgot-success
    errorKey: null,     // clé i18n de l'erreur courante du formulaire affiché
    busy: false,        // anti double envoi
  };

  const $ = (sel) => document.querySelector(sel);

  /** Traduit une clé (repli EN puis clé brute). */
  function t(key) {
    return I18N[state.lang]?.[key] ?? I18N.en[key] ?? key;
  }

  /** Langue : ?lang= valide > localStorage "pitchside.lang" valide > "fr". */
  function resolveLang() {
    const requested = new URLSearchParams(window.location.search).get("lang");
    if (VALID_LANGS.has(requested)) return requested;
    let saved = null;
    try { saved = localStorage.getItem(STORAGE_LANG); } catch { saved = null; }
    if (VALID_LANGS.has(saved)) return saved;
    return "fr";
  }

  /** Jeton depuis le fragment « #token=... » ; null/vide/espaces → absent.
   *  Valeur retournée telle quelle (aucun trim : le jeton est exact). */
  function readTokenFromHash() {
    const hash = window.location.hash;
    if (!hash.startsWith("#")) return null;
    const token = new URLSearchParams(hash.slice(1)).get("token");
    if (token === null || token.trim() === "") return null;
    return token;
  }

  /** Retire le fragment de la barre d'adresse (conserve ?lang=...) pour que
   *  le jeton ne subsiste ni dans l'historique ni dans une capture d'écran. */
  function stripHashFromUrl() {
    if (!window.location.hash) return;
    try {
      window.history.replaceState(
        null,
        "",
        `${window.location.pathname}${window.location.search}`,
      );
    } catch { /* file:// ou history indisponible : fragment non retirable */ }
  }

  /* --------------------------------------------------------------------------
     4. Internationalisation
     -------------------------------------------------------------------------- */

  function applyStaticI18n() {
    // h1 : clé adaptée au mode courant (nouveau mot de passe / mot de passe
    // oublié) AVANT la passe générique [data-i18n].
    const titleNode = $("#reset-title");
    if (titleNode) {
      titleNode.dataset.i18n = state.mode === "forgot" ? "forgot.title" : "reset.title";
    }
    document.querySelectorAll("[data-i18n]").forEach((node) => {
      const value = t(node.dataset.i18n);
      if (value) node.textContent = value;
    });
    document.querySelectorAll("[data-i18n-aria]").forEach((node) => {
      const value = t(node.dataset.i18nAria);
      if (value) node.setAttribute("aria-label", value);
    });
    // Meta description et document.title selon le mode courant.
    const keys = state.mode === "forgot"
      ? { title: "forgot.meta.title", description: "forgot.meta.description" }
      : { title: "meta.title", description: "meta.description" };
    const description = document.querySelector('meta[name="description"]');
    if (description) description.setAttribute("content", t(keys.description));
    document.title = t(keys.title);
  }

  /** Re-rend les textes dynamiques après un changement de langue : erreur
   *  courante du formulaire actif et textes des boutons (y compris
   *  « enregistrement… » / « envoi… »). Ne change ni l'état ni les valeurs
   *  saisies ; ne vole pas le focus. */
  function renderDynamicText() {
    // Erreurs : seule l'erreur du formulaire actif (mode courant) est
    // retraduite ; les autres sont masquées.
    const resetError = $("#reset-error");
    if (resetError) {
      if (state.view === "form" && state.mode === "reset" && state.errorKey) {
        resetError.textContent = t(state.errorKey);
        resetError.hidden = false;
      } else {
        resetError.textContent = "";
        resetError.hidden = true;
      }
    }
    const forgotError = $("#forgot-error");
    if (forgotError) {
      if (state.view === "form" && state.mode === "forgot" && state.errorKey) {
        forgotError.textContent = t(state.errorKey);
        forgotError.hidden = false;
      } else {
        forgotError.textContent = "";
        forgotError.hidden = true;
      }
    }
    const resetSubmit = $("#auth-submit");
    if (resetSubmit) {
      resetSubmit.textContent = state.busy ? t("reset.submitting") : t("reset.submit");
    }
    const forgotSubmit = $("#forgot-submit");
    if (forgotSubmit) {
      forgotSubmit.textContent = state.busy ? t("forgot.submitting") : t("forgot.submit");
    }
  }

  /** Changement de langue via le sélecteur : état, localStorage, URL sans
   *  fragment (le jeton n'est jamais remis dans la barre d'adresse), lang/dir
   *  du document, puis retraduction statique + textes dynamiques. */
  function setLanguage(lang) {
    if (!VALID_LANGS.has(lang)) return;
    state.lang = lang;
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    const select = $("#lang-select");
    if (select) select.value = lang;
    try { localStorage.setItem(STORAGE_LANG, lang); } catch { /* ignore */ }

    try {
      const params = new URLSearchParams(window.location.search);
      params.set("lang", lang);
      window.history.replaceState(
        null,
        "",
        `${window.location.pathname}?${params.toString()}`,
      );
    } catch { /* file:// ou history indisponible : URL non mise à jour */ }

    applyStaticI18n();
    renderDynamicText();
  }

  /* --------------------------------------------------------------------------
     5. États (form | invalid | succès) & erreurs des formulaires
     -------------------------------------------------------------------------- */

  function showView(view) {
    state.view = view;
    const resetForm = $("#reset-form");
    const forgotForm = $("#forgot-form");
    const invalid = $("#reset-invalid");
    const resetSuccess = $("#reset-success");
    const forgotSuccess = $("#forgot-success");
    if (resetForm) resetForm.hidden = !(view === "form" && state.mode === "reset");
    if (forgotForm) forgotForm.hidden = !(view === "form" && state.mode === "forgot");
    if (invalid) invalid.hidden = view !== "invalid";
    if (resetSuccess) resetSuccess.hidden = view !== "reset-success";
    if (forgotSuccess) forgotSuccess.hidden = view !== "forgot-success";
  }

  /** Nœud d'erreur du formulaire actif (selon le mode courant). */
  function currentErrorNode() {
    return state.mode === "forgot" ? $("#forgot-error") : $("#reset-error");
  }

  /** Affiche une erreur sous le formulaire actif (clé conservée pour la
   *  retraduction au changement de langue). */
  function setFormError(key) {
    state.errorKey = key;
    const error = currentErrorNode();
    if (error) {
      error.textContent = t(key);
      error.hidden = false;
    }
  }

  function clearFormError() {
    state.errorKey = null;
    const error = currentErrorNode();
    if (error) {
      error.textContent = "";
      error.hidden = true;
    }
  }

  /** Masque les DEUX messages d'erreur (changement de mode). */
  function hideAllFormErrors() {
    state.errorKey = null;
    ["#reset-error", "#forgot-error"].forEach((selector) => {
      const error = $(selector);
      if (error) {
        error.textContent = "";
        error.hidden = true;
      }
    });
  }

  /** Retire aria-invalid de tous les champs de saisie (début de soumission,
   *  champs édités, changement de mode). */
  function clearFieldValidity() {
    $("#reset-password")?.removeAttribute("aria-invalid");
    $("#reset-confirm")?.removeAttribute("aria-invalid");
    $("#forgot-email")?.removeAttribute("aria-invalid");
  }

  /** Lien invalide/expiré (jeton refusé par le serveur) : le jeton est
   *  détruit, les champs vidés, le formulaire masqué. Un « Demander un
   *  nouveau lien » reste disponible dans le bloc invalide. */
  function showInvalidState() {
    state.token = null; // ce jeton ne peut plus servir
    const password = $("#reset-password");
    const confirm = $("#reset-confirm");
    if (password) password.value = "";
    if (confirm) confirm.value = "";
    clearFieldValidity();
    clearFormError();
    showView("invalid");
    $("#reset-invalid-error")?.focus();
  }

  /** Succès reset (HTTP 204) : jeton détruit, champs et jeton de session
   *  vidés, formulaire masqué, message de succès focused. « pitchside.lang »
   *  est conservé (seul « pitchside.token » est supprimé). */
  function showSuccessState() {
    state.token = null;
    const password = $("#reset-password");
    const confirm = $("#reset-confirm");
    if (password) password.value = "";
    if (confirm) confirm.value = "";
    try { localStorage.removeItem(STORAGE_TOKEN); } catch { /* ignore */ }
    showView("reset-success");
    $("#reset-success-message")?.focus();
  }

  /** Succès « mot de passe oublié » (HTTP 202) : l'e-mail n'est pas conservé
   *  même dans le DOM, formulaire masqué (aucun renvoi possible), message
   *  role="status" focusable focused. Message identique que le compte existe
   *  ou non. */
  function showForgotSuccessState() {
    const emailInput = $("#forgot-email");
    if (emailInput) emailInput.value = "";
    clearFieldValidity();
    hideAllFormErrors();
    showView("forgot-success");
    $("#forgot-success-message")?.focus();
  }

  /** « Demander un nouveau lien » depuis le bloc invalide (jeton ABSENT ou
   *  REFUSÉ par le serveur) : bascule en mode « Mot de passe oublié ». Le
   *  jeton est détruit en mémoire, les champs mot de passe vidés, h1 /
   *  document.title / meta mis à jour selon le mode sans jeton,
   *  #reset-invalid masqué, formulaire de demande affiché, focus sur le
   *  champ e-mail. L'URL ne contient jamais de jeton ni d'e-mail. */
  function switchToForgotMode() {
    state.token = null;
    state.mode = "forgot";
    const password = $("#reset-password");
    const confirm = $("#reset-confirm");
    if (password) password.value = "";
    if (confirm) confirm.value = "";
    clearFieldValidity();
    hideAllFormErrors();
    applyStaticI18n(); // h1, document.title et meta selon le mode sans jeton
    showView("form");
    $("#forgot-email")?.focus();
  }

  /* --------------------------------------------------------------------------
     6. Envoi (POST /api/auth/reset et /api/auth/forgot, timeout 10 s, corps
        lu défensivement)
     -------------------------------------------------------------------------- */

  /** Envoie le formulaire reset. Ne lève jamais : retourne toujours
   *  { kind: "success" } | { kind: "invalid" } | { kind: "error", key }.
   *  Succès UNIQUEMENT sur 204 ; le jeton et le mot de passe ne sont jamais
   *  journalisés (aucun console.log dans ce fichier). */
  async function sendReset(token, password) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
    try {
      const response = await fetch(`${API_BASE}/api/auth/reset`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify({ token, password }),
        signal: controller.signal,
      });

      // Corps lu défensivement : un corps non JSON ne doit jamais faire planter.
      let data = null;
      try {
        const text = await response.text();
        data = text.trim() ? JSON.parse(text) : null;
      } catch {
        data = null;
      }

      if (response.status === 204) return { kind: "success" };
      if (response.status === 400 && data?.detail?.code === "RESET_INVALID") {
        return { kind: "invalid" };
      }
      if (response.status === 429) return { kind: "error", key: "reset.err.rate" };
      // Tout autre statut/corps (400 autre code, 422, 5xx, 2xx ≠ 204) : générique.
      return { kind: "error", key: "reset.err.generic" };
    } catch (error) {
      if (error?.name === "AbortError") return { kind: "error", key: "reset.err.timeout" };
      return { kind: "error", key: "reset.err.network" };
    } finally {
      clearTimeout(timer);
    }
  }

  /** Envoie la demande de lien. Ne lève jamais : retourne toujours
   *  { kind: "success" } | { kind: "error", key }. Succès UNIQUEMENT sur
   *  202 ; l'e-mail n'est jamais journalisé (aucun console.log dans ce
   *  fichier). */
  async function sendForgot(email) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
    try {
      const response = await fetch(`${API_BASE}/api/auth/forgot`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify({ email, lang: state.lang }),
        signal: controller.signal,
      });

      // Corps lu défensivement (texte puis JSON.parse dans try/catch) : le
      // contrat « forgot » ne dépend que du statut, un corps illisible ne
      // doit jamais faire planter le flux.
      try {
        const text = await response.text();
        if (text.trim()) JSON.parse(text);
      } catch { /* corps vide ou illisible : ignoré */ }

      if (response.status === 202) return { kind: "success" };
      if (response.status === 429) return { kind: "error", key: "forgot.err.rate" };
      // 503 et tout autre statut/corps (400, 422, 5xx, 2xx ≠ 202) : générique.
      return { kind: "error", key: "forgot.err.generic" };
    } catch (error) {
      if (error?.name === "AbortError") return { kind: "error", key: "forgot.err.timeout" };
      return { kind: "error", key: "forgot.err.network" };
    } finally {
      clearTimeout(timer);
    }
  }

  /** Active/désactive un bouton pendant l'envoi (aria-busy + texte localisé). */
  function setButtonBusy(selector, busy, idleKey, busyKey) {
    const button = $(selector);
    if (!button) return;
    button.disabled = busy;
    if (busy) {
      button.setAttribute("aria-busy", "true");
      button.textContent = t(busyKey);
    } else {
      button.removeAttribute("aria-busy");
      button.textContent = t(idleKey);
    }
  }

  /* --------------------------------------------------------------------------
     7. Soumission (validation client d'abord, aucune requête si invalide)
     -------------------------------------------------------------------------- */

  async function handleSubmit(event) {
    event.preventDefault();
    if (state.busy) return; // pas de double envoi

    const passwordInput = $("#reset-password");
    const confirmInput = $("#reset-confirm");
    if (!passwordInput || !confirmInput) return;

    // Début de chaque soumission : on repart d'un champ propre.
    clearFieldValidity();
    clearFormError();

    // Les mots de passe ne sont JAMAIS trimmés ; le collage est autorisé.
    const password = passwordInput.value;
    const confirm = confirmInput.value;

    if (password.length < 8 || password.length > 128) {
      passwordInput.setAttribute("aria-invalid", "true");
      setFormError("reset.err.length");
      passwordInput.focus();
      return;
    }
    if (password !== confirm) {
      confirmInput.setAttribute("aria-invalid", "true");
      setFormError("reset.err.mismatch");
      confirmInput.focus();
      return;
    }

    // Défensif : plus de jeton en mémoire → impossible d'envoyer.
    if (!state.token) {
      showInvalidState();
      return;
    }

    state.busy = true;
    setButtonBusy("#auth-submit", true, "reset.submit", "reset.submitting");

    let result;
    try {
      result = await sendReset(state.token, password);
    } finally {
      state.busy = false;
      setButtonBusy("#auth-submit", false, "reset.submit", "reset.submitting"); // bouton réactivé dans tous les cas
    }

    if (!result) { // ne devrait jamais arriver (sendReset ne lève pas)
      setFormError("reset.err.generic");
      $("#reset-error")?.focus();
      return;
    }
    if (result.kind === "success") {
      showSuccessState();
      return;
    }
    if (result.kind === "invalid") {
      showInvalidState();
      return;
    }

    // Erreurs serveur/réseau : formulaire conservé, l'erreur est déjà reliée
    // aux champs via aria-describedby → pas d'aria-invalid sur les champs.
    setFormError(result.key);
    $("#reset-error")?.focus();
  }

  /** Soumission « Mot de passe oublié » : validation e-mail locale d'abord
   *  (aucune requête si invalide), puis POST /api/auth/forgot. Succès = HTTP
   *  202 uniquement. L'e-mail n'est jamais stocké. */
  async function handleForgotSubmit(event) {
    event.preventDefault();
    if (state.busy) return; // pas de double envoi
    if (state.view !== "form" || state.mode !== "forgot") return;

    const emailInput = $("#forgot-email");
    if (!emailInput) return;

    // Début de chaque soumission : on repart d'un champ propre.
    clearFieldValidity();
    clearFormError();

    // L'e-mail est trimmé pour la validation ; sa valeur brute n'est jamais
    // stockée (ni localStorage, ni URL, ni cookie, ni journal).
    const email = emailInput.value.trim();

    if (!email || email.length > EMAIL_MAX_LENGTH || !EMAIL_RE.test(email)) {
      emailInput.setAttribute("aria-invalid", "true");
      setFormError("forgot.err.email");
      emailInput.focus(); // validation locale : focus sur le champ
      return;
    }

    state.busy = true;
    setButtonBusy("#forgot-submit", true, "forgot.submit", "forgot.submitting");

    let result;
    try {
      result = await sendForgot(email);
    } finally {
      state.busy = false;
      setButtonBusy("#forgot-submit", false, "forgot.submit", "forgot.submitting"); // bouton réactivé dans tous les cas
    }

    if (!result) { // ne devrait jamais arriver (sendForgot ne lève pas)
      setFormError("forgot.err.generic");
      $("#forgot-error")?.focus();
      return;
    }
    if (result.kind === "success") {
      showForgotSuccessState();
      return;
    }

    // Erreurs serveur/réseau : formulaire conservé, e-mail non effacé côté
    // DOM, focus sur l'élément d'erreur (relié au champ via aria-describedby).
    setFormError(result.key);
    $("#forgot-error")?.focus();
  }

  /* --------------------------------------------------------------------------
     8. Événements
     -------------------------------------------------------------------------- */

  function bindEvents() {
    $("#reset-form")?.addEventListener("submit", handleSubmit);
    $("#forgot-form")?.addEventListener("submit", handleForgotSubmit);

    // Édition d'un champ : on retire son aria-invalid (la validation est
    // rejouée à la soumission suivante). Le texte d'erreur reste affiché.
    ["#reset-password", "#reset-confirm", "#forgot-email"].forEach((selector) => {
      $(selector)?.addEventListener("input", (event) => {
        event.target.removeAttribute("aria-invalid");
      });
    });

    // « Demander un nouveau lien » : bascule bloc invalide → formulaire
    // « Mot de passe oublié » (jeton absent OU refusé par le serveur).
    $("#forgot-request")?.addEventListener("click", switchToForgotMode);

    $("#lang-select")?.addEventListener("change", (event) => {
      setLanguage(event.target.value);
    });
  }

  /* --------------------------------------------------------------------------
     9. Démarrage
     -------------------------------------------------------------------------- */

  function init() {
    if (!$("#reset-form") && !$("#forgot-form")) return; // page qui ne convient pas à ce script

    state.lang = resolveLang();

    // Jeton : lu une fois depuis le fragment, conservé en mémoire uniquement,
    // puis le fragment est retiré de la barre d'adresse AVANT tout affichage.
    state.token = readTokenFromHash();
    stripHashFromUrl();

    // Sans jeton valide : mode « Mot de passe oublié » (POST /api/auth/forgot).
    state.mode = state.token ? "reset" : "forgot";

    document.documentElement.lang = state.lang;
    document.documentElement.dir = state.lang === "ar" ? "rtl" : "ltr";
    const select = $("#lang-select");
    if (select) select.value = state.lang;

    applyStaticI18n();
    bindEvents();

    showView("form");
    // Focus seulement si l'utilisateur n'a pas déjà commencé à interagir.
    const active = document.activeElement;
    if (!active || active === document.body || active === document.documentElement) {
      if (state.mode === "forgot") {
        $("#forgot-email")?.focus();
      } else {
        $("#reset-password")?.focus();
      }
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else {
    init();
  }
})();