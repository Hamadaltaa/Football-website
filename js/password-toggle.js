/* ==========================================================================
   Pitchside — password-toggle.js
   Affiche / masque les champs de type "password" : chaque champ est
   enveloppé dans un <div class="pw-wrap"> suivi d'un bouton
   <button type="button" class="pw-toggle btn btn--ghost"> (icône œil SVG
   créée en DOM via createElementNS, jamais via HTML injecté). L'aria-label
   du bouton est CONSTANT : il ne dépend pas de l'état affiché/masqué,
   seulement de la langue du document (<html lang>, base avant "-", repli
   "fr"). Un MutationObserver sur document.documentElement le met à jour
   quand la langue change.
   Réinitialisation automatique à l'état masqué (type="password", œil
   simple, aria-pressed="false") :
     - à la soumission du formulaire propriétaire (input.form), un seul
       listener par formulaire ;
     - quand le champ ou un quelconque de ses ancêtres jusqu'à
       document.documentElement inclus passe à hidden (fermeture d'une
       modale ou d'un formulaire masqué). Un seul MutationObserver partagé
       observe chaque ancêtre une seule fois (table élément → champs).
   Contraintes : aucun stockage persistant, aucun journal, aucun rendu en
   HTML injecté, aucun style en ligne. Rendu 100 % DOM (createElement /
   createElementNS + setAttribute / textContent). Script classique autonome
   (IIFE), compatible ouverture directe file://, sans dépendance.
   ========================================================================== */

(function () {
  "use strict";

  /* --------------------------------------------------------------------------
     1. Libellés du bouton (aria-label CONSTANT selon la langue courante)
     -------------------------------------------------------------------------- */

  const LABELS = {
    fr: "Afficher le mot de passe",
    en: "Show password",
    ar: "إظهار كلمة المرور",
  };

  /** Langue de base du document : <html lang> mis en minuscules, base avant
   *  le premier "-" (ex. "fr-FR" → "fr"). Toute langue inconnue ou vide
   *  retombe sur "fr". */
  function currentLang() {
    const raw = (document.documentElement.getAttribute("lang") || "")
      .toLowerCase()
      .split("-")[0]
      .trim();
    return Object.prototype.hasOwnProperty.call(LABELS, raw) ? raw : "fr";
  }

  /** Libellé du bouton dans la langue courante. */
  function buttonLabel() {
    return LABELS[currentLang()];
  }

  /* --------------------------------------------------------------------------
     2. État partagé de la page
     -------------------------------------------------------------------------- */

  // Tous les champs gérés : { input, button, icon } (icon = le <svg>).
  const entries = [];

  // Formulaires déjà équipés d'un listener de soumission (un seul par form).
  const formsBound = new Set();

  // Table de correspondance ancêtre → champs qu'il contient : sert à
  // réinitialiser les champs quand un ancêtre passe à hidden.
  const fieldsByAncestor = new Map();

  // Compteur pour les ids défensifs générés (« pw-field-<n> »).
  let generatedIdCount = 0;

  const SVG_NS = "http://www.w3.org/2000/svg";

  /* --------------------------------------------------------------------------
     3. Observateurs partagés (formulation à revoir)
     -------------------------------------------------------------------------- */

  /** Observer partagé « hidden » : quand un ancêtre observé passe à hidden,
   *  tous les champs qu'il contient redeviennent masqués. Chaque ancêtre
   *  n'est observé qu'une seule fois ; le passage hidden → visible ne fait
   *  rien (l'attribut est alors retiré, element.hidden !== true). */
  const hiddenObserver = new MutationObserver((mutations) => {
    for (const mutation of mutations) {
      const element = mutation.target;
      if (element.hidden !== true) continue;
      const list = fieldsByAncestor.get(element);
      if (list) list.forEach(resetEntry);
    }
  });

  /** Observer « lang » : <html lang> étant posé dynamiquement par app.js,
   *  on retraduit l'aria-label de tous les boutons à chaque changement. */
  const langObserver = new MutationObserver(() => {
    entries.forEach((entry) => {
      entry.button.setAttribute("aria-label", buttonLabel());
    });
  });

  /* --------------------------------------------------------------------------
     4. Icône œil (SVG créée en DOM, élément par élément)
     -------------------------------------------------------------------------- */

  /** Crée un élément SVG avec ses attributs (attributs SVG, jamais de
   *  rendu HTML). */
  function svgElement(tag, attributes) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [name, value] of Object.entries(attributes)) {
      node.setAttribute(name, value);
    }
    return node;
  }

  /** (Re)dessine l'icône du bouton : œil simple quand le mot de passe est
   *  masqué, œil barré quand il est visible. Les enfants précédents sont
   *  retirés un par un (aucun HTML injecté). */
  function renderIcon(svg, visible) {
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    if (visible) {
      // Œil barré : mot de passe visible.
      svg.appendChild(svgElement("path", {
        d: "M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24",
      }));
      svg.appendChild(svgElement("line", {
        x1: "1", y1: "1", x2: "23", y2: "23",
      }));
    } else {
      // Œil simple : mot de passe masqué.
      svg.appendChild(svgElement("path", {
        d: "M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z",
      }));
      svg.appendChild(svgElement("circle", {
        cx: "12", cy: "12", r: "3",
      }));
    }
  }

  /* --------------------------------------------------------------------------
     5. Réinitialisation à l'état masqué
     -------------------------------------------------------------------------- */

  /** Repasse un champ géré à l'état masqué : type="password", œil simple,
   *  aria-pressed="false". L'aria-label n'est jamais touché ici (il ne
   *  dépend pas de l'état, seulement de la langue). */
  function resetEntry(entry) {
    entry.input.type = "password";
    entry.button.setAttribute("aria-pressed", "false");
    renderIcon(entry.icon, false);
  }

  /* --------------------------------------------------------------------------
     6. Enregistrement d'un champ (bouton, formulaire, ancêtres)
     -------------------------------------------------------------------------- */

  function registerField(input, button, icon) {
    const entry = { input, button, icon };
    entries.push(entry);

    // Soumission du formulaire propriétaire : un seul listener par
    // formulaire, quel que soit le nombre de champs mot de passe qu'il
    // contient.
    const form = input.form;
    if (form && !formsBound.has(form)) {
      formsBound.add(form);
      form.addEventListener("submit", () => {
        entries.forEach((e) => {
          if (e.input.form === form) resetEntry(e);
        });
      });
    }

    // Ancêtres depuis le wrapper (.pw-wrap, parent direct de l'input)
    // jusqu'à document.documentElement inclus : chaque élément n'est observé
    // qu'une seule fois par l'observer partagé, et l'entrée est ajoutée à la
    // table ancêtre → champs.
    let ancestor = input.parentElement;
    while (ancestor) {
      let list = fieldsByAncestor.get(ancestor);
      if (!list) {
        list = [];
        fieldsByAncestor.set(ancestor, list);
        hiddenObserver.observe(ancestor, {
          attributes: true,
          attributeFilter: ["hidden"],
        });
      }
      list.push(entry);
      ancestor = ancestor.parentElement;
    }
  }

  /* --------------------------------------------------------------------------
     7. Enveloppement d'un champ mot de passe
     -------------------------------------------------------------------------- */

  /** id défensif : si l'input n'a pas d'id, on en génère un unique
   *  « pw-field-<n> » (aria-controls du bouton en dépend). */
  function ensureId(input) {
    if (input.id) return input.id;
    let candidate;
    do {
      generatedIdCount += 1;
      candidate = "pw-field-" + generatedIdCount;
    } while (document.getElementById(candidate));
    input.id = candidate;
    return candidate;
  }

  /** Équipe un champ : wrapper .pw-wrap inséré à la place exacte de l'input
   *  (l'input est ensuite déplacé dedans ; l'ordre des autres frères et
   *  voisins est préservé, les <label for> et aria-describedby continuent de
   *  fonctionner), puis bouton de bascule avec son icône SVG. Ne
   *  ré'enveloppe jamais un champ déjà dans un .pw-wrap (script chargé deux
   *  fois). */
  function equipField(input) {
    if (input.closest(".pw-wrap")) return; // déjà équipé

    const id = ensureId(input);

    // Wrapper inséré exactement à la place de l'input, puis l'input déplacé
    // dedans (aucun voisin ne change de position).
    const wrapper = document.createElement("div");
    wrapper.className = "pw-wrap";
    input.parentNode.insertBefore(wrapper, input);
    wrapper.appendChild(input);

    // Bouton de bascule (type="button" : ne soumet jamais le formulaire).
    const button = document.createElement("button");
    button.type = "button";
    button.className = "pw-toggle btn btn--ghost";
    button.setAttribute("aria-controls", id);
    button.setAttribute("aria-pressed", "false");
    button.setAttribute("aria-label", buttonLabel());

    // Icône œil (SVG créée en DOM, attributs SVG posés un par un).
    const icon = document.createElementNS(SVG_NS, "svg");
    icon.setAttribute("aria-hidden", "true");
    icon.setAttribute("focusable", "false");
    icon.setAttribute("width", "20");
    icon.setAttribute("height", "20");
    icon.setAttribute("viewBox", "0 0 24 24");
    icon.setAttribute("fill", "none");
    icon.setAttribute("stroke", "currentColor");
    icon.setAttribute("stroke-width", "2");
    icon.setAttribute("stroke-linecap", "round");
    icon.setAttribute("stroke-linejoin", "round");
    renderIcon(icon, false); // œil simple : mot de passe masqué
    button.appendChild(icon);

    wrapper.appendChild(button); // APRÈS l'input, dans le wrapper

    // Clic : bascule du type entre "password" et "text" ; aria-pressed suit
    // l'état (true quand le mot de passe est visible) ; icône cohérente.
    // L'aria-label reste constant (il ne dépend pas de l'état).
    button.addEventListener("click", () => {
      const visible = input.type !== "password";
      input.type = visible ? "password" : "text";
      const nowVisible = !visible;
      button.setAttribute("aria-pressed", nowVisible ? "true" : "false");
      renderIcon(icon, nowVisible);
    });

    registerField(input, button, icon);
  }

  /* --------------------------------------------------------------------------
     8. Démarrage
     -------------------------------------------------------------------------- */

  function init() {
    // Équipe tous les champs mot de passe présents dans la page.
    document.querySelectorAll('input[type="password"]').forEach(equipField);

    // Changement de langue (<html lang> posé dynamiquement par app.js) :
    // l'aria-label de tous les boutons suit la nouvelle langue.
    langObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["lang"],
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else {
    init();
  }
})();