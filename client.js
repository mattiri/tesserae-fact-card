// fact_card, an article of the day on a Spectra card.
//
// A card comes from the Wikipedia or from a wiki of the operator's own
// choice. An accent band names the source, the date and the topic (kicker,
// date, topic, picture); beside or under it the title, the fact, a passage
// that goes on from the fact as far as the cell has room, and two mini
// panels, "Tiny extra" and "Think about it".
//
//   wikipedia  the Wikipedia's article of the day, or with a random
//              rotation an article it calls excellent or worth reading
//   own        a wiki the operator named in the cell's options
//
// Every card names a topic in its band, each topic with its own colour.
// A card's picture sits at the right of the band, flush with its edges.
//
//   xs   topic and title
//   sm   + the fact
//   md   + the mini panels, when the cell is tall enough for them
//   lg   + as much of the passage as fits beside them
//
// Type follows the cell's shorter side (cqmin), so the same card reads at
// the same relative size in a small cell and on a large panel. In a wide
// landscape cell (1000px and up) the band of a card without a picture sits
// beside the content; any other card stacks the band on top.

const WIKIPEDIA = { kicker: "kicker_wikipedia", label: "wikipedia_source", labelDaily: "wikipedia_article_of_the_day" };

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

// server.py sends the day as an ISO date. Format that day itself, whatever
// time zone the browser is in.
function formatDate(iso, locale) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ""));
  if (!m) return "";
  try {
    return new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", timeZone: "UTC" })
      .format(new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]))));
  } catch {
    return iso;
  }
}

function isOn(value) {
  return value !== false && value !== 0 && value !== "false" && value !== "0";
}

// Text is measured below, so wait for what changes its size: the widget
// stylesheet (the link loads on its own) and the page's font (loading
// starts with the first layout). The renderer takes its screenshot only
// after fonts as well, so this measures what will be shown.
async function whenStyled(shadow) {
  const link = shadow.querySelector('link[rel="stylesheet"]');
  if (link && !link.sheet) {
    await new Promise((resolve) => {
      link.addEventListener("load", resolve, { once: true });
      link.addEventListener("error", resolve, { once: true });
    });
  }
  try {
    const fonts = shadow.host?.ownerDocument?.fonts;
    if (fonts?.ready) {
      void shadow.querySelector(".fc-fact")?.scrollHeight; // a first layout starts the font
      await fonts.ready;
    }
  } catch {
    // measure in whatever font is there
  }
}

// The passage comes as one text. To show it sentence by sentence it is
// split here: after a full stop, a question mark or an exclamation mark,
// but not after an abbreviation or an ordinal number.
const ABBREVIATION = /^(?:(?:[A-Za-zÄÖÜäöü]\.)*[A-Za-zÄÖÜäöü]\.\d*|\d+\.|ca|bzw|nr|zzgl|evtl|inkl|max|min|usw|uvm|vgl|str|dr)\.?$/i;
function splitSentences(text) {
  const words = String(text || "").trim().split(/\s+/);
  const sentences = [];
  let current = [];
  const ends = (word) => /[.!?…]["»”’)\]]*$/.test(word);
  const starts = (word) => word === undefined || /^[„"‘'(]*[A-ZÄÖÜ0-9]/.test(word);
  words.forEach((word, i) => {
    current.push(word);
    const bare = word.replace(/[»"”’)\]]+$/, "");
    if (ends(word) && !ABBREVIATION.test(bare) && starts(words[i + 1])) {
      sentences.push(current.join(" "));
      current = [];
    }
  });
  if (current.length) sentences.push(current.join(" "));
  return sentences;
}

// The fact is the one text that must never be cut off. Fact and passage
// are set in one size; the passage's sentences are shown on separate lines
// under the fact. The text is fitted to its box in this order:
//
//   1. all of it, in smaller and smaller type down to 80 % of its size
//   2. less of the passage, again in type down to 80 %
//   3. the fact alone, in ever smaller type (never below a floor)
//   4. the fact in the place of the "Tiny extra" panel, then of both panels
//
// Step 1 comes before step 2, so a cell shows as much as fits at a size
// that stays readable: a tall cell shows the whole passage, a flat one
// less of it, and a long card in smaller type than a short one.
const PASSAGE_STEP = 0.94;   // each step makes the type 6 % smaller
const PASSAGE_FLOOR = 0.8;   // the smallest type the whole text may take

function fitFact(root) {
  const fact = root.querySelector(".fc-fact");
  if (!fact || getComputedStyle(fact).display === "none") return;
  const text = fact.querySelector(".fc-fact-text");
  const extra = root.querySelector(".fc-mini-extra");
  const minis = root.querySelector(".fc-mini-grid");
  const passage = fact.querySelector(".fc-passage");
  const sentences = passage ? [...passage.querySelectorAll(".fc-s")] : [];

  // Start over, for this is run again when the cell or its fonts change.
  const designed = fact.fcDesigned ?? parseFloat(getComputedStyle(fact).fontSize);
  fact.fcDesigned = designed;
  fact.style.fontSize = "";
  root.querySelectorAll(".fc-s").forEach((sentence) => { sentence.style.display = ""; });
  passage?.classList.remove("is-on");
  if (extra?.dataset.hidden) {
    delete extra.dataset.hidden;
    extra.style.display = "";
    root.classList.remove("single-panel");
  }
  if (minis?.dataset.hidden) {
    delete minis.dataset.hidden;
    minis.style.display = "";
  }

  const fits = () => text.getBoundingClientRect().height <= fact.getBoundingClientRect().height + 0.5;
  // The text as it is shown now, in type down to ``floor`` times its size.
  const shrink = (floor) => {
    let size = designed;
    for (let i = 0; i < 60 && !fits(); i++) {
      if (size <= floor) return false;
      size = Math.max(floor, size * PASSAGE_STEP);
      fact.style.fontSize = `${size}px`;
    }
    return fits();
  };

  if (passage) passage.classList.add("is-on"); // measured: it has to be laid out
  let shown = sentences.length;
  for (; shown > 0; shown--) {
    sentences.forEach((sentence, i) => { sentence.style.display = i < shown ? "inline" : "none"; });
    fact.style.fontSize = "";
    if (shrink(designed * PASSAGE_FLOOR)) break;
  }
  if (!shown && passage) passage.classList.remove("is-on");
  if (shown || shrink(designed * PASSAGE_FLOOR)) return;

  // The fact alone, in ever smaller type
  fact.style.fontSize = "";
  if (shrink(10)) return;
  if (extra) {
    extra.dataset.hidden = "1";
    extra.style.display = "none";
    root.classList.add("single-panel");
    fact.style.fontSize = "";
    if (shrink(10)) return;
  }
  if (minis) {
    minis.dataset.hidden = "1";
    minis.style.display = "none";
    fact.style.fontSize = "";
    shrink(10);
  }
}

// A font that loads late, a picture, or a cell that changes its size can
// change the box or the text after the first fit. Fit again then.
function watchFit(root) {
  const fact = root.querySelector(".fc-fact");
  const text = root.querySelector(".fc-fact-text");
  if (!fact || !text || typeof ResizeObserver === "undefined") return;
  let fits = 0; // never a loop: at most a few fits in a row
  const observer = new ResizeObserver(() => {
    if (fits > 3) return;
    fits += 1;
    setTimeout(() => { fits -= 1; }, 500);
    fitFact(root);
  });
  observer.observe(fact);
  observer.observe(text);
}

export default async function render(shadow, ctx) {
  const t = ctx?.t || ((key, fallback) => fallback ?? key);
  const data = ctx?.data;
  const size = ctx?.cell?.size || "md";
  const css = `<link rel="stylesheet" href="/static/style/spectra-widgets.css">`;

  if (!data || data.error) {
    shadow.innerHTML = `${css}
      <div class="w" data-widget="fact_card">
        <div class="w-title"><i class="ph-bold ph-warning-circle"></i><h3>${escapeHtml(t("name", "Fact Card"))}</h3></div>
        <div class="w-body"><p class="u-muted">${escapeHtml(data?.error || t("error_title", "The card could not be loaded."))}</p></div>
      </div>`;
    return;
  }

  const locale = String(ctx?.locale || "en");
  const options = ctx?.cell?.options || {};
  const showQuestion = isOn(options.show_question);
  const fromWikipedia = data.kind === "wikipedia";

  const title = escapeHtml(String(data.title ?? ""));
  const fact = escapeHtml(String(data.fact ?? ""));
  const passage = String(data.passage ?? "").trim()
    ? `<span class="fc-passage">${splitSentences(String(data.passage ?? ""))
      .map((sentence) => `<span class="fc-s">${escapeHtml(sentence)}</span>`).join(" ")}</span>`
    : "";
  const detail = escapeHtml(String(data.detail ?? ""));
  const question = escapeHtml(String(data.question ?? ""));
  const date = escapeHtml(formatDate(data.date, locale));

  // The band names the source; the Wikipedia's licence is named above the
  // title. A wiki of the operator's own choice has no line of its own there.
  const sourceName = escapeHtml(fromWikipedia ? t(WIKIPEDIA.kicker, "Wikipedia") : String(data.source_name || ""));
  const topicName = escapeHtml(String(data.topic || sourceName));
  const licenceLine = fromWikipedia
    ? escapeHtml(t(data.rotation === "daily" ? WIKIPEDIA.labelDaily : WIKIPEDIA.label, "CC BY-SA"))
    : "";

  const icon = /^ph-[a-z0-9-]+$/.test(String(data.icon)) ? data.icon : "ph-book-open";
  const picture = isOn(options.show_picture) && data.image?.src ? data.image : null;
  let accentStyle = "";
  if (Number.isInteger(data.accent) && data.accent >= 1 && data.accent <= 6) {
    accentStyle = ` style="--fc-accent: var(--accent-${data.accent}); --fc-accent-soft: var(--accent-${data.accent}-soft);"`;
  }

  let band;
  if (picture) {
    const licence = escapeHtml(picture.license || "");
    const who = escapeHtml(picture.credit || sourceName);
    // The picture fills the right of the band, flush with its edges. The
    // icon sits under it: if the picture cannot be loaded, the icon shows.
    band = `<div class="fc-band has-picture">
        <div class="fc-band-text">
          <div class="fc-band-head">
            <p class="fc-kicker">${sourceName}</p>
            <p class="fc-date">${date}</p>
          </div>
          <p class="fc-topic">${topicName}</p>
          <p class="fc-credit">${escapeHtml(t("picture_credit", "Picture"))}: ${who}${licence ? ` · ${licence}` : ""}</p>
        </div>
        <div class="fc-picture" aria-hidden="true">
          <i class="ph-bold ${escapeHtml(icon)}"></i>
          <img src="${escapeHtml(picture.src)}" alt="" referrerpolicy="no-referrer" onerror="this.style.display='none'">
        </div>
      </div>`;
  } else {
    band = `<div class="fc-band">
        <div class="fc-band-head">
          <p class="fc-kicker">${sourceName}</p>
          <p class="fc-date">${date}</p>
        </div>
        <div class="fc-art-slot">
          <div class="fc-art" aria-hidden="true"><i class="ph-bold ${escapeHtml(icon)}"></i></div>
        </div>
        <p class="fc-topic">${topicName}</p>
      </div>`;
  }

  const extraPanel = detail
    ? `<div class="fc-mini fc-mini-extra">
          <p class="fc-label">${escapeHtml(t("tiny_extra", "Tiny extra"))}</p>
          <p class="fc-mini-text">${detail}</p>
        </div>`
    : "";
  const questionPanel = showQuestion && question
    ? `<div class="fc-mini is-question">
          <p class="fc-label">${escapeHtml(t("think_about_it", "Think about it"))}</p>
          <p class="fc-mini-text">${question}</p>
        </div>`
    : "";
  const miniGrid = extraPanel || questionPanel
    ? `<div class="fc-mini-grid">${extraPanel}${questionPanel}</div>`
    : "";

  // Type sizes follow the cell's shorter side (1cqmin), with a floor that
  // keeps small cells legible and a ceiling in em that keeps large panels
  // from turning into a poster.
  const layout = `
    .w.fc {
      --fc-pad: clamp(8px, 2.4cqmin, 1.1em);
      --fc-gap: clamp(8px, 2.2cqmin, 1.1em);
      --fc-accent: var(--accent-5);
      --fc-accent-soft: var(--accent-5-soft);
      display: grid;
      grid-template-columns: minmax(0, 1fr);
      grid-template-rows: auto minmax(0, 1fr);
      gap: var(--fc-gap);
    }

    /* The band: which day, which topic */
    .fc-band {
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      grid-template-rows: auto auto;
      grid-template-areas:
        "head art"
        "topic art";
      align-items: center;
      column-gap: var(--fc-pad);
      row-gap: 0.3em;
      padding: var(--fc-pad);
      border-radius: var(--radius-0);
      background: var(--fc-accent);
      color: var(--on-accent);
      min-width: 0;
    }
    .fc-band-head {
      grid-area: head;
      display: flex;
      flex-wrap: wrap;
      align-items: baseline;
      justify-content: space-between;
      column-gap: var(--fc-pad);
      min-width: 0;
    }
    .fc-kicker,
    .fc-date {
      margin: 0;
      font-size: clamp(10px, 2.7cqmin, 1.15em);
      font-weight: var(--fw-bold);
      letter-spacing: var(--ls-label);
      text-transform: var(--label-transform, uppercase);
      line-height: var(--lh-tight);
    }
    .fc-art-slot {
      grid-area: art;
      display: grid;
      justify-items: end;
      min-width: 0;
      max-width: 100%;
    }
    .fc-art {
      position: relative;
      width: clamp(28px, 20cqmin, 9em);
      aspect-ratio: 1;
      justify-self: end;
      overflow: hidden;
    }
    .fc-art .ph-bold {
      display: grid;
      place-items: center;
      width: 100%;
      height: 100%;
      font-size: clamp(18px, 11cqmin, 5em);
      line-height: 1;
    }
    .fc-topic {
      grid-area: topic;
      margin: 0;
      font-size: clamp(14px, 6cqmin, 2em);
      font-weight: var(--fw-black);
      line-height: var(--lh-tight);
      letter-spacing: var(--ls-tight);
      overflow-wrap: anywhere;
    }

    /* A card with a picture: the text on the left, the picture on the
       right, flush with the band's top, bottom and right edge. The picture
       gives the band its height, so that it is tall enough to be seen. */
    .fc-band.has-picture {
      grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
      grid-template-rows: auto;
      grid-template-areas: "text picture";
      align-items: stretch;
      column-gap: 0;
      row-gap: 0;
      padding: 0;
    }
    .fc-band-text {
      grid-area: text;
      display: grid;
      grid-template-rows: auto minmax(0, 1fr) auto;
      align-items: center;
      row-gap: 0.3em;
      padding: var(--fc-pad);
      min-width: 0;
    }
    .fc-band.has-picture .fc-band-head,
    .fc-band.has-picture .fc-topic {
      grid-area: auto;
    }
    .fc-picture {
      grid-area: picture;
      position: relative;
      min-height: clamp(88px, 26cqmin, 13em);
      overflow: hidden;
      background: var(--fc-accent);
    }
    .fc-picture img {
      position: absolute;
      inset: 0;
      width: 100%;
      height: 100%;
      object-fit: cover;
    }
    .fc-picture .ph-bold {
      display: grid;
      place-items: center;
      width: 100%;
      height: 100%;
      font-size: clamp(18px, 11cqmin, 5em);
      line-height: 1;
    }
    .fc-credit {
      margin: 0;
      font-size: clamp(8px, 1.6cqmin, 0.72em);
      line-height: 1.2;
      overflow-wrap: anywhere;
    }

    /* Title, fact, and the two mini panels */
    .fc-body {
      display: grid;
      grid-template-rows: auto minmax(0, 1fr) auto;
      gap: var(--fc-gap);
      min-height: 0;
    }
    .fc-title-block {
      display: grid;
      gap: 0.25em;
      min-width: 0;
    }
    .fc-label {
      margin: 0;
      font-size: clamp(9px, 2.4cqmin, 1.05em);
      font-weight: var(--fw-bold);
      letter-spacing: var(--ls-label);
      text-transform: var(--label-transform, uppercase);
      color: var(--text-muted);
      line-height: var(--lh-tight);
    }
    .fc-title {
      margin: 0;
      font-size: clamp(14px, 5.4cqmin, 1.9em);
      font-weight: var(--fw-black);
      line-height: var(--lh-tight);
      letter-spacing: var(--ls-tight);
      overflow-wrap: anywhere;
    }
    .fc-fact {
      display: flex;
      align-items: center; /* what a tall cell has to spare goes above and below alike */
      margin: 0;
      min-height: 0;
      overflow: hidden;
      font-size: clamp(12.5px, 4.6cqmin, 1.4em);
      font-weight: var(--fw-bold);
      line-height: 1.22;
      overflow-wrap: anywhere;
    }
    .fc-fact-text {
      flex: 1 1 auto;
      min-width: 0;
    }

    /* The passage goes on from the fact, on its own lines and in the same
       size, lighter. Its sentences are hidden until fitFact() finds room
       for them. */
    .fc-passage,
    .fc-s {
      display: none;
    }
    .fc-passage.is-on {
      display: block;
      margin-top: 0.3em;
      font-weight: var(--fw-semi);
    }
    .fc-mini-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: var(--fc-gap);
    }
    .fc.single-panel .fc-mini-grid {
      grid-template-columns: minmax(0, 1fr);
    }
    .fc-mini {
      display: grid;
      align-content: start;
      gap: 0.25em;
      padding: var(--fc-pad);
      border-radius: var(--radius-0);
      background: var(--surface-sunken);
      min-width: 0;
      overflow: hidden;
    }
    .fc-mini.is-question {
      background: var(--fc-accent-soft);
    }
    .fc-mini .fc-label {
      font-size: clamp(9px, 2.3cqmin, 1em);
    }
    .fc-mini-text {
      margin: 0;
      font-size: clamp(10.5px, 2.7cqmin, 1.1em);
      font-weight: var(--fw-semi);
      line-height: 1.25;
      overflow-wrap: anywhere;
    }

    /* A short cell has no room for the mini panels */
    @container (max-height: 359px) {
      .fc-mini-grid { display: none; }
    }

    /* Wide landscape cells without a picture: the band beside the content.
       The topic name is limited by the width here, since the band is about
       a third of it. A card with a picture keeps the band on top, so that
       the picture stays flush with the band. */
    @container (min-width: 1000px) and (min-aspect-ratio: 6/5) {
      .w.fc:not(.has-picture) {
        grid-template-columns: minmax(0, 2fr) minmax(0, 3fr);
        grid-template-rows: minmax(0, 1fr);
        gap: clamp(10px, 1.8cqmin, 1.5em);
      }
      .fc-band:not(.has-picture) {
        grid-template-columns: minmax(0, 1fr);
        grid-template-rows: auto minmax(0, 1fr) auto;
        grid-template-areas:
          "head"
          "art"
          "topic";
        row-gap: var(--fc-pad);
        overflow: hidden;
      }
      .fc-band:not(.has-picture) .fc-band-head {
        flex-direction: column;
        align-items: flex-start;
        row-gap: 0.25em;
      }
      .fc-band:not(.has-picture) .fc-art-slot {
        justify-self: center;
        align-self: center;
        justify-items: center;
      }
      .fc-band:not(.has-picture) .fc-art {
        justify-self: center;
        align-self: center;
        width: min(100%, 30cqmin);
        max-height: 100%;
      }
      .fc-band:not(.has-picture) .fc-topic {
        align-self: end;
        font-size: clamp(14px, min(6cqmin, 4.2cqw), 2.6em);
      }
    }

    /* xs: the topic and the title */
    .size-xs .fc-band-head,
    .size-xs .fc-label,
    .size-xs .fc-fact,
    .size-xs .fc-mini-grid,
    .size-xs .fc-credit {
      display: none;
    }
    .size-xs .fc-band:not(.has-picture) {
      grid-template-columns: auto minmax(0, 1fr);
      grid-template-rows: auto;
      grid-template-areas: "art topic";
      column-gap: 0.5em;
    }
    .size-xs .fc-art {
      width: 2.4em;
      justify-self: start;
    }
    .size-xs .fc-art .ph-bold {
      font-size: 1.6em;
    }
    .size-xs .fc-band-text {
      grid-template-rows: auto;
    }
    .size-xs .fc-picture {
      min-height: 0;
    }
    .size-xs .fc-topic,
    .size-xs .fc-title {
      font-size: 1em;
    }
  `;

  shadow.innerHTML = `${css}
    <style>${layout}</style>
    <div class="w fc size-${size}${picture ? " has-picture" : ""}${extraPanel && questionPanel ? "" : " single-panel"}" data-widget="fact_card"${accentStyle}>
      ${band}
      <div class="w-body fc-body">
        <div class="fc-title-block">
          ${licenceLine ? `<p class="fc-label">${licenceLine}</p>` : ""}
          <h2 class="fc-title">${title}</h2>
        </div>
        <p class="fc-fact"><span class="fc-fact-text">${fact}${passage}</span></p>
        ${miniGrid}
      </div>
    </div>`;

  await whenStyled(shadow);
  const root = shadow.querySelector(".fc");
  fitFact(root);
  watchFit(root);
}
