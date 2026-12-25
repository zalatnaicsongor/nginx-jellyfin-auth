// Reject duplicate JSON object keys ignoring case; avoids mismatches with ASP.NET model binding.
// Used only for the small trusted /Users/Me response; no upstream request bodies parsed.
export function jsonUnique(text, cap = 524288) {
  if (typeof text !== "string" || text.length > cap || text.includes("\ufffd"))
    throw Error("json-size-or-utf8");
  let cursor = 0;
  function skipWhitespace() {
    while (cursor < text.length && /[ \t\r\n]/.test(text[cursor])) cursor++;
  }
  function readString() {
    if (text[cursor] !== '"') throw Error("json-key");
    const start = cursor++;
    while (cursor < text.length) {
      const character = text[cursor++];
      if (character === "\\") cursor++;
      else if (character === '"') return JSON.parse(text.slice(start, cursor));
    }
    throw Error("json-string");
  }
  function readValue(depth) {
    if (depth > 40) throw Error("json-depth");
    skipWhitespace();
    if (text[cursor] === "{") {
      cursor++;
      skipWhitespace();
      const keys = Object.create(null);
      if (text[cursor] === "}") {
        cursor++;
        return;
      }
      for (;;) {
        skipWhitespace();
        const key = readString().toLowerCase();
        if (key in keys) throw Error("json-duplicate");
        keys[key] = 1;
        skipWhitespace();
        if (text[cursor++] !== ":") throw Error("json-colon");
        readValue(depth + 1);
        skipWhitespace();
        const delimiter = text[cursor++];
        if (delimiter === "}") return;
        if (delimiter !== ",") throw Error("json-object");
      }
    } else if (text[cursor] === "[") {
      cursor++;
      skipWhitespace();
      if (text[cursor] === "]") {
        cursor++;
        return;
      }
      for (;;) {
        readValue(depth + 1);
        skipWhitespace();
        const delimiter = text[cursor++];
        if (delimiter === "]") return;
        if (delimiter !== ",") throw Error("json-array");
      }
    } else if (text[cursor] === '"') {
      readString();
    } else {
      const literal =
        /^(?:true|false|null|-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)/.exec(
          text.slice(cursor),
        );
      if (!literal) throw Error("json-value");
      cursor += literal[0].length;
    }
  }
  readValue(0);
  skipWhitespace();
  if (cursor !== text.length) throw Error("json-tail");
  return JSON.parse(text);
}
