/* GuardianAI – gemeinsamer Prüf-Kern für die Privat- und die Business-Version.
   Sucht typische Betrugs-Merkmale in einem Text. Läuft komplett im Browser:
   Nichts wird verschickt. Aufruf: GuardianCheck.analyze(text)
   Ergebnis: { score, reasons: [max. 3 Sätze], hasUrl, kind } */
(function () {
  "use strict";

  var BRANDS = [
    { name: "PostFinance", words: ["postfinance"], official: ["postfinance.ch"], kind: "Bank-Nachricht" },
    { name: "TWINT", words: ["twint"], official: ["twint.ch"], kind: "Bank-Nachricht" },
    { name: "PayPal", words: ["paypal"], official: ["paypal.com", "paypal.ch"], kind: "Bank-Nachricht" },
    { name: "UBS", words: ["ubs"], official: ["ubs.com", "ubs.ch"], kind: "Bank-Nachricht" },
    { name: "Raiffeisen", words: ["raiffeisen"], official: ["raiffeisen.ch"], kind: "Bank-Nachricht" },
    { name: "Migros Bank", words: ["migrosbank", "migros bank"], official: ["migrosbank.ch"], kind: "Bank-Nachricht" },
    { name: "Swisscom", words: ["swisscom"], official: ["swisscom.ch"], kind: "Firmen-Nachricht" },
    { name: "Apple", words: ["apple", "icloud"], official: ["apple.com", "icloud.com"], kind: "Firmen-Nachricht" },
    { name: "Microsoft", words: ["microsoft", "outlook", "office 365", "microsoft 365", "onedrive", "sharepoint", "teams"], official: ["microsoft.com", "outlook.com", "live.com", "office.com", "microsoftonline.com", "sharepoint.com", "onedrive.com"], kind: "Firmen-Nachricht" },
    { name: "DocuSign", words: ["docusign"], official: ["docusign.com", "docusign.net"], kind: "Firmen-Nachricht" },
    { name: "Netflix", words: ["netflix"], official: ["netflix.com"], kind: "Firmen-Nachricht" },
    { name: "Amazon", words: ["amazon"], official: ["amazon.de", "amazon.com", "amazon.ch"], kind: "Firmen-Nachricht" },
    { name: "DHL", words: ["dhl"], official: ["dhl.ch", "dhl.com", "dhl.de"], kind: "Paket-Nachricht" },
    { name: "der Schweizerischen Post", words: ["swisspost", "die post", "post.ch"], official: ["post.ch", "swisspost.ch"], kind: "Paket-Nachricht" }
  ];
  var OFFICIAL = [];
  BRANDS.forEach(function (b) { OFFICIAL = OFFICIAL.concat(b.official); });

  var SHORTENERS = ["bit.ly", "tinyurl.com", "t.co", "goo.gl", "rb.gy", "ow.ly", "shorturl.at", "is.gd", "cutt.ly"];
  var BAD_TLDS = [".xyz", ".top", ".click", ".buzz", ".work", ".live", ".online", ".site", ".fun", ".icu", ".shop", ".info"];
  /* Auch einige Wörter auf Französisch und Italienisch – Betrüger schreiben in allen Landessprachen. */
  var URGENCY = ["sofort", "dringend", "innerhalb von 24 stunden", "innerhalb von 48 stunden", "heute noch", "letzte warnung", "umgehend", "jetzt bestätigen", "letzte mahnung",
    "immédiatement", "urgent", "dans les 24 heures", "subito", "urgente", "entro 24 ore"];
  var THREATS = ["konto wurde gesperrt", "konto wird geschlossen", "konto wird gesperrt", "wird gesperrt", "wurde gesperrt", "rechtliche schritte", "strafanzeige", "betreibung", "inkasso",
    "compte bloqué", "compte suspendu", "sera bloqué", "conto bloccato", "sarà bloccato"];
  var CREDENTIALS = ["passwort", "pin", "pin-code", "kartennummer", "kreditkartennummer", "kartendaten", "kreditkartendaten", "cvv", "prüfziffer", "zugangsdaten", "login-daten", "sicherheitscode", "bestätigungscode", "code eingeben",
    "mot de passe", "code pin", "numéro de carte", "password", "numero della carta"];
  var PRIZES = ["sie haben gewonnen", "gewonnen", "erbschaft", "preis wartet", "gutschein gewonnen", "lotterie", "vous avez gagné", "hai vinto"];
  var BANK_WORDS = ["bank", "konto", "e-banking", "karte", "banque", "compte", "banca", "conto"];

  var LETTER = "a-z0-9äöüéèàâêîôûçß";
  function escRe(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }
  /* Findet ein Wort nur als ganzes Wort – «ubs» trifft nicht «Clubs», «pin» nicht «Spinat». */
  function hasWord(text, phrase) {
    return new RegExp("(^|[^" + LETTER + "])" + escRe(phrase) + "(?=$|[^" + LETTER + "])", "i").test(text);
  }
  function anyWord(text, list) { return list.some(function (p) { return hasWord(text, p); }); }

  function findUrls(text) {
    var m = text.match(/https?:\/\/[^\s<>"')]+|www\.[^\s<>"')]+|\b[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}(\/[^\s<>"')]*)?/gi);
    return (m || []).filter(function (u) { return !/^\d+(\.\d+)*$/.test(u); });
  }
  function isOfficial(host) {
    return OFFICIAL.some(function (o) { return host === o || host.endsWith("." + o); });
  }

  function analyze(raw) {
    var text = raw.toLowerCase();
    var score = 0;
    var reasons = [];
    var kind = "Nachricht";
    var unknownLink = false;
    var hosts = [];
    function add(points, reason) { score += points; if (!reasons.some(function (r) { return r.text === reason; })) reasons.push({ text: reason, points: points }); }

    findUrls(raw).forEach(function (u) {
      var host = "";
      try { host = new URL(u.indexOf("://") === -1 ? "https://" + u : u).hostname.toLowerCase(); } catch (e) { host = ""; }
      if (!host || host.indexOf(".") === -1) return;
      host = host.replace(/^www\./, "");
      hosts.push(host);
      if (isOfficial(host)) return;
      unknownLink = true;
      if (/^\d{1,3}(\.\d{1,3}){3}$/.test(host)) add(35, "Der Link führt nicht zu einem Firmennamen, sondern nur zu einer Zahlenreihe. Das machen echte Firmen nicht.");
      if (/^https?:\/\/[^\/]*@/i.test(u)) add(30, "Der Link ist so gebaut, dass er eine falsche Adresse vortäuscht.");
      if (host.split(".").some(function (p) { return p.indexOf("xn--") === 0; })) add(25, "Die Internet-Adresse enthält Zeichen, die nur wie normale Buchstaben aussehen. Das ist ein Trick, damit sie echt wirkt.");
      if (SHORTENERS.indexOf(host) !== -1) add(20, "Der Link ist abgekürzt. Man sieht nicht, wohin er wirklich führt.");
      BAD_TLDS.forEach(function (tld) { if (host.endsWith(tld)) add(20, "Die Internet-Adresse endet auf «" + tld + "». Solche Adressen werden oft für Betrug benutzt."); });
      if ((host.match(/-/g) || []).length >= 2) add(15, "Die Internet-Adresse «" + host + "» sieht nicht aus wie die einer echten Firma.");
    });

    BRANDS.forEach(function (brand) {
      if (!anyWord(text, brand.words)) return;
      kind = brand.kind;
      var fake = hosts.filter(function (h) {
        var parts = h.split(/[.\-]/);
        var hasBrand = brand.words.some(function (w) { return parts.indexOf(w.replace(/[ .]/g, "")) !== -1 || (w.length >= 5 && h.indexOf(w.replace(/ /g, "")) !== -1); });
        return hasBrand && !isOfficial(h);
      });
      if (fake.length) add(45, "Der Link führt zu «" + fake[0] + "» – das ist nicht die echte Internet-Adresse von " + brand.name + ".");
    });

    if (anyWord(text, URGENCY)) add(12, "Die Nachricht setzt Sie unter Zeitdruck.");
    if (anyWord(text, THREATS)) add(18, "Die Nachricht droht Ihnen, zum Beispiel mit einer Sperrung.");
    if (anyWord(text, CREDENTIALS)) add(30, "Sie werden nach Geheimem gefragt, zum Beispiel Passwort, PIN (Geheimzahl) oder Kartennummer. Das macht keine echte Bank.");
    if (anyWord(text, PRIZES)) add(20, "Ihnen wird ein Gewinn versprochen, obwohl Sie an nichts teilgenommen haben.");

    var newNumber = hasWord(text, "neue nummer") || hasWord(text, "nouveau numéro") || hasWord(text, "nuovo numero");
    var brokenPhone = /(handy|telefon) ist kaputt/.test(text);
    var payRequest = /(rechnung|geld|betrag)\s+(bezahlen|überweisen|ueberweisen|senden|schicken)/.test(text);
    var parentWord = anyWord(text, ["mami", "mama", "papi", "papa"]);
    if (newNumber && (brokenPhone || payRequest || parentWord)) {
      kind = "Nachricht vom ‹Kind›";
      add(50, "Jemand gibt sich als Ihr Kind aus – von einer neuen, unbekannten Nummer. Das ist eine bekannte Betrugsmasche.");
      if (payRequest) add(1, "Sie sollen schnell etwas bezahlen.");
    } else if (payRequest && parentWord) {
      kind = "Nachricht vom ‹Kind›";
      add(25, "Jemand, der sich als Ihr Kind ausgibt, bittet Sie um eine Zahlung.");
    }

    var phone = /(\+41|0041|\b0)\s?\d{2}[\s\d]{7,}/.test(raw);
    var callBack = /(rufen sie|anrufen|zurückrufen|appelez|chiamate)/.test(text);
    if (phone && callBack && anyWord(text, BANK_WORDS)) {
      if (kind === "Nachricht") kind = "Bank-Nachricht";
      add(35, "Sie sollen eine Nummer aus der Nachricht anrufen. Betrüger geben sich am Telefon als Bank aus.");
    }
    /* Rechnungs-Betrug: Die Bankverbindung eines Lieferanten soll «geändert» werden. */
    if (/(neue|geänderte|aktualisierte|andere)\s+(bankverbindung|iban|kontoverbindung)|(bankverbindung|iban|kontoverbindung)\s+(hat sich|wurde)\s+geändert|nouvelles coordonnées bancaires|nuove coordinate bancarie/.test(text)) {
      if (kind === "Nachricht") kind = "Rechnungs-Nachricht";
      add(40, "Die Bankverbindung soll geändert werden. Das ist ein typischer Rechnungs-Betrug. Immer telefonisch beim Absender nachfragen, unter der bekannten Nummer.");
    }
    /* Chef-Betrug: dringende, vertrauliche Zahlung «im Auftrag der Geschäftsleitung». */
    if (anyWord(text, ["vertraulich", "diskret", "streng geheim", "confidentiel", "riservato"]) && /(überweisung|zahlung|überweisen|virement|bonifico)/.test(text)) {
      if (kind === "Nachricht") kind = "Zahlungs-Auftrag";
      add(35, "Eine geheime, dringende Zahlung ist ein typischer Chef-Betrug. Immer persönlich oder telefonisch beim Chef nachfragen.");
    }
    if (hasWord(text, "lieber kunde") || hasWord(text, "liebe kundin") || hasWord(text, "sehr geehrte damen und herren")) {
      add(8, "Sie werden nicht mit Ihrem Namen angesprochen. Ihre echte Bank kennt Ihren Namen.");
    }

    /* Ein Link von unbekannter Adresse ist nie «grün». */
    if (unknownLink && score < 18) {
      add(18, "Die Nachricht enthält einen Link (eine Internet-Adresse zum Antippen). Tippen Sie solche Links nie an – öffnen Sie die Internetseite oder App lieber selbst.");
    }
    /* Die wichtigsten Warnzeichen zuerst, höchstens drei. */
    var top = reasons.map(function (r, i) { return { text: r.text, points: r.points, i: i }; })
      .sort(function (a, b) { return b.points - a.points || a.i - b.i; })
      .slice(0, 3).map(function (r) { return r.text; });
    return { score: score, reasons: top, hasUrl: hosts.length > 0, kind: kind };
  }

  window.GuardianCheck = { analyze: analyze };
})();
