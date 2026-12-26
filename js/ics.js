/* ==========================================================================
   Pitchside — ics.js
   Export calendrier (.ics) des matchs — réutilisé par team.js.
   Reprend la logique ICS de js/app.js (même format : PRODID, UID, DTEND +2 h,
   CRLF final). Script classique (defer) : expose window.PitchsideIcs, aucun
   module ES. Aucune dépendance à js/app.js.
   ========================================================================== */

(function () {
  "use strict";

  const BRAND = "Pitchside";

  /** [ICS] Échappe une valeur de texte pour iCalendar (RFC 5545) :
   *  \ → \\, ; → \;, , → \, et retours à la ligne → « \n » littéral. */
  function escapeText(value) {
    return String(value ?? "")
      .replace(/\\/g, "\\\\")
      .replace(/;/g, "\\;")
      .replace(/,/g, "\\,")
      .replace(/\r\n|\r|\n/g, "\\n");
  }

  /** [ICS] Horodate UTC « AAAAMMJJTHHMMSSZ » (sans millisecondes). */
  function utcStamp(date) {
    const pad = (n) => String(n).padStart(2, "0");
    return String(date.getUTCFullYear()).padStart(4, "0")
      + `${pad(date.getUTCMonth() + 1)}${pad(date.getUTCDate())}`
      + `T${pad(date.getUTCHours())}${pad(date.getUTCMinutes())}${pad(date.getUTCSeconds())}Z`;
  }

  /** [ICS] Identifiant réduit à des caractères sûrs (UID et nom de fichier). */
  function safeId(id) {
    return String(id ?? "").replace(/[^A-Za-z0-9_-]/g, "-");
  }

  /** [ICS] Normalise une ligne de match vers la forme utilisée par l'export :
   *  - ligne brute de GET /api/teams/{id}/matches :
   *    { id, date, timestamp, home_team, away_team, competition, ... }
   *  - objet réduit { id, kickoff, home: { name }, away: { name }, competition }
   *  Toute forme inattendue → champs vides, jamais d'erreur. */
  function normalizeMatch(input) {
    const match = input && typeof input === "object" ? input : {};
    const home = match.home && typeof match.home === "object" ? match.home : {};
    const away = match.away && typeof match.away === "object" ? match.away : {};
    return {
      id: match.id ?? null,
      kickoff: match.kickoff ?? match.date ?? null,
      homeName: home.name ?? match.home_team ?? "",
      awayName: away.name ?? match.away_team ?? "",
      competition: match.competition ?? "",
    };
  }

  /** [ICS] Contenu complet du fichier .ics d'un match : lignes séparées par
   *  CRLF, y compris après la dernière ligne. DTEND = DTSTART + 2 h.
   *  Renvoie null si le kickoff est absent ou non parseable (défensif :
   *  aucun fichier invalide n'est produit). */
  function buildContent(match) {
    const normalized = normalizeMatch(match);
    const start = new Date(normalized.kickoff);
    if (
      normalized.kickoff == null
      || normalized.kickoff === ""
      || Number.isNaN(start.getTime())
    ) {
      return null;
    }
    const end = new Date(start.getTime() + 2 * 60 * 60 * 1000);
    const summary = `${normalized.homeName ?? ""} - ${normalized.awayName ?? ""}`;
    const lines = [
      "BEGIN:VCALENDAR",
      "VERSION:2.0",
      `PRODID:-//${BRAND}//Fixtures//FR`,
      "BEGIN:VEVENT",
      `UID:match-${safeId(normalized.id)}@pitchside`,
      `DTSTAMP:${utcStamp(new Date())}`,
      `DTSTART:${utcStamp(start)}`,
      `DTEND:${utcStamp(end)}`,
      `SUMMARY:${escapeText(summary)}`,
      `DESCRIPTION:${escapeText(normalized.competition ?? "")}`,
      "END:VEVENT",
      "END:VCALENDAR",
    ];
    return `${lines.join("\r\n")}\r\n`;
  }

  /** [ICS] Télécharge le .ics d'un match via Blob + <a download> ; l'élément
   *  éphémère et l'objet URL sont nettoyés immédiatement après le clic.
   *  Défensif : kickoff absent/invalide → aucune action, aucune erreur.
   *  Renvoie true si le téléchargement a été déclenché, false sinon. */
  function downloadMatch(match) {
    const content = buildContent(match);
    if (content == null) return false;
    const normalized = normalizeMatch(match);
    const blob = new Blob(
      [content],
      { type: "text/calendar;charset=utf-8" },
    );
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `match-${safeId(normalized.id)}.ics`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    return true;
  }

  /* Objet global stable pour team.js (scripts classiques, pas de module ES). */
  window.PitchsideIcs = {
    escapeText,
    utcStamp,
    safeId,
    normalizeMatch,
    buildContent,
    downloadMatch,
  };
})();