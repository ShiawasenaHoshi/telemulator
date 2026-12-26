// Turns a message body sent with parse_mode=HTML into DOM nodes. The text comes
// from bots and, through them, from people: nodes are built one by one and every
// run is a text node, so nothing in the body can become live markup or script.
const MARKUP_TAGS = {
  b: "b", strong: "b",
  i: "i", em: "i",
  u: "u", ins: "u",
  s: "s", strike: "s", del: "s",
  code: "code", pre: "pre",
  a: "a",
};
const MARKUP_ENTITIES = { lt: "<", gt: ">", amp: "&", quot: '"' };
const MARKUP_LINK = /^(?:https?|tg|mailto):/i;

function decodeMarkup(raw) {
  return raw.replace(/&(?:#(\d{1,7})|#x([\da-f]{1,6})|(lt|gt|amp|quot));/gi, (all, dec, hex, name) => {
    if (name) return MARKUP_ENTITIES[name.toLowerCase()];
    const code = dec ? parseInt(dec, 10) : parseInt(hex, 16);
    return code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : all;
  });
}

function openMarkupTag(name, attrs) {
  const el = document.createElement(MARKUP_TAGS[name]);
  if (name !== "a") return attrs ? null : el;
  const found = /^\s+href\s*=\s*(?:"([^"]*)"|'([^']*)')\s*$/i.exec(attrs);
  if (!found) return null;
  const href = decodeMarkup(found[1] ?? found[2]);
  // Anything else, javascript: first of all, stays a plain word without a link.
  if (!MARKUP_LINK.test(href)) return document.createElement("span");
  el.href = href;
  el.target = "_blank";
  el.rel = "noopener noreferrer";
  return el;
}

// null means the markup is broken or not supported here.
function parseMarkup(body) {
  const root = document.createDocumentFragment();
  const stack = [{ name: null, el: root }];
  let last = 0;
  const addText = (raw) => {
    if (raw) stack[stack.length - 1].el.appendChild(document.createTextNode(decodeMarkup(raw)));
  };
  for (let start = body.indexOf("<"); start >= 0; start = body.indexOf("<", last)) {
    addText(body.slice(last, start));
    const tag = /^<(\/?)([a-z]+)((?:\s[^<>]*)?)>/i.exec(body.slice(start));
    const name = tag && tag[2].toLowerCase();
    if (!tag || !Object.hasOwn(MARKUP_TAGS, name)) return null;
    if (tag[1]) {
      if (tag[3].trim() || stack.pop().name !== name) return null;
    } else {
      const el = openMarkupTag(name, tag[3].trimEnd());
      if (!el) return null;
      stack[stack.length - 1].el.appendChild(el);
      stack.push({ name, el });
    }
    last = start + tag[0].length;
  }
  addText(body.slice(last));
  return stack.length === 1 ? root : null;
}

// Real Telegram rejects a broken body, so it is shown exactly as it was sent:
// a person looking at the screen has to notice it.
function renderBody(body, parseMode) {
  const parsed = String(parseMode || "").toLowerCase() === "html" ? parseMarkup(body) : null;
  return parsed || document.createTextNode(body);
}
