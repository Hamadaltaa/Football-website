/* ==========================================================================
   PITCHSIDE — Script autonome de la page « Politique de confidentialité »
   (privacy.html). Script classique (pas de module), IIFE, aucun innerHTML.
   Ne dépend pas de js/app.js et n'y touche pas.
   ========================================================================== */
(function () {
  "use strict";

  var VALID_LANGS = ["fr", "en", "ar"];
  var DEFAULT_LANG = "fr";
  var STORAGE_KEY = "pitchside.lang";

  function isSupportedLang(value) {
    return VALID_LANGS.indexOf(value) !== -1;
  }

  /* Paramètre d'URL ?lang=... : valide seulement si fr/en/ar. */
  function readLangFromUrl() {
    try {
      var params = new URLSearchParams(window.location.search);
      var value = params.get("lang");
      return isSupportedLang(value) ? value : null;
    } catch (e) {
      return null;
    }
  }

  /* Préférence mémorisée par le site principal (pitchside.lang). */
  function readLangFromStorage() {
    try {
      var value = window.localStorage.getItem(STORAGE_KEY);
      return isSupportedLang(value) ? value : null;
    } catch (e) {
      return null;
    }
  }

  /* Ordre de résolution : ?lang → localStorage → "fr". */
  function resolveLang() {
    return readLangFromUrl() || readLangFromStorage() || DEFAULT_LANG;
  }

  /* Applique la langue : sections, lang, dir, title, select. */
  function applyLang(lang) {
    if (!isSupportedLang(lang)) {
      lang = DEFAULT_LANG;
    }

    var sections = document.querySelectorAll("section[data-lang]");
    var activeTitle = null;

    for (var i = 0; i < sections.length; i += 1) {
      var section = sections[i];
      var isMatch = section.dataset.lang === lang;
      section.hidden = !isMatch;
      if (isMatch) {
        activeTitle = section.dataset.title || null;
      }
    }

    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";

    if (activeTitle) {
      document.title = activeTitle;
    }

    var select = document.getElementById("lang-select");
    if (select) {
      select.value = lang;
    }
  }

  function init() {
    var select = document.getElementById("lang-select");

    if (select) {
      select.addEventListener("change", function () {
        var lang = select.value;
        if (!isSupportedLang(lang)) {
          return;
        }
        applyLang(lang);
        try {
          window.localStorage.setItem(STORAGE_KEY, lang);
        } catch (e) {
          /* Stockage indisponible : la page continue de fonctionner. */
        }
      });
    }

    applyLang(resolveLang());
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();