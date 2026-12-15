<%*
/*
  Daily Reading template (Templater). Used by the Daily notes button: Settings > Daily notes >
  Template file = Templates/Daily Reading, with Templater's "Trigger on new file creation" on.

  It asks for the passage (and an optional title), renames the note to
  "YYYY-MM-DD (Genesis 2 v 8 to 14)" in Daily/, and fills in the reading link line the verse
  harvester needs, plus one-click links in the note's properties: NIV and ESV side by side on
  BibleGateway, the passage in Logos, the note's page on manofgod.online and the Patreon page.
  Guidance is in %% comments %%, which never appear on the site or in Patreon posts.
*/
const BOOKS = {  // full name -> Logos abbreviation (for the ref.ly link)
  "Genesis": "Ge", "Exodus": "Ex", "Leviticus": "Le", "Numbers": "Nu", "Deuteronomy": "Dt",
  "Joshua": "Jos", "Judges": "Jdg", "Ruth": "Ru", "1 Samuel": "1Sa", "2 Samuel": "2Sa",
  "1 Kings": "1Ki", "2 Kings": "2Ki", "1 Chronicles": "1Ch", "2 Chronicles": "2Ch", "Ezra": "Ezr",
  "Nehemiah": "Ne", "Esther": "Es", "Job": "Job", "Psalm": "Ps", "Proverbs": "Pr",
  "Ecclesiastes": "Ec", "Song of Solomon": "So", "Isaiah": "Is", "Jeremiah": "Je",
  "Lamentations": "La", "Ezekiel": "Eze", "Daniel": "Da", "Hosea": "Ho", "Joel": "Joe",
  "Amos": "Am", "Obadiah": "Ob", "Jonah": "Jon", "Micah": "Mic", "Nahum": "Na", "Habakkuk": "Hab",
  "Zephaniah": "Zep", "Haggai": "Hag", "Zechariah": "Zec", "Malachi": "Mal", "Matthew": "Mt",
  "Mark": "Mk", "Luke": "Lk", "John": "Jn", "Acts": "Ac", "Romans": "Ro", "1 Corinthians": "1Co",
  "2 Corinthians": "2Co", "Galatians": "Ga", "Ephesians": "Eph", "Philippians": "Php",
  "Colossians": "Col", "1 Thessalonians": "1Th", "2 Thessalonians": "2Th", "1 Timothy": "1Ti",
  "2 Timothy": "2Ti", "Titus": "Tt", "Philemon": "Phm", "Hebrews": "Heb", "James": "Jas",
  "1 Peter": "1Pe", "2 Peter": "2Pe", "1 John": "1Jn", "2 John": "2Jn", "3 John": "3Jn",
  "Jude": "Jud", "Revelation": "Re",
};
const ALIASES = {  // short forms people type -> full name
  gen: "Genesis", ge: "Genesis", ex: "Exodus", exod: "Exodus", lev: "Leviticus", num: "Numbers",
  deut: "Deuteronomy", dt: "Deuteronomy", josh: "Joshua", judg: "Judges", ps: "Psalm", psa: "Psalm",
  psalms: "Psalm", prov: "Proverbs", pr: "Proverbs", eccl: "Ecclesiastes", song: "Song of Solomon",
  isa: "Isaiah", jer: "Jeremiah", lam: "Lamentations", eze: "Ezekiel", ezek: "Ezekiel",
  dan: "Daniel", hos: "Hosea", zec: "Zechariah", zech: "Zechariah", mal: "Malachi",
  matt: "Matthew", mt: "Matthew", mk: "Mark", lk: "Luke", jn: "John", ac: "Acts", rom: "Romans",
  gal: "Galatians", eph: "Ephesians", phil: "Philippians", col: "Colossians", heb: "Hebrews",
  jas: "James", rev: "Revelation", "1sam": "1 Samuel", "2sam": "2 Samuel", "1kgs": "1 Kings",
  "2kgs": "2 Kings", "1chr": "1 Chronicles", "2chr": "2 Chronicles", "1cor": "1 Corinthians",
  "2cor": "2 Corinthians", "1thess": "1 Thessalonians", "2thess": "2 Thessalonians",
  "1tim": "1 Timothy", "2tim": "2 Timothy", "1pet": "1 Peter", "2pet": "2 Peter",
  "1jn": "1 John", "2jn": "2 John", "3jn": "3 John", phlm: "Philemon", neh: "Nehemiah",
};
const key = s => s.toLowerCase().replace(/[^a-z0-9]/g, "");
const byKey = {};
for (const full of Object.keys(BOOKS)) byKey[key(full)] = full;
for (const [a, full] of Object.entries(ALIASES)) byKey[a] = full;

// The note's date: the Daily notes button names the new file after it.
const date = /^\d{4}-\d{2}-\d{2}$/.test(tp.file.title) ? tp.file.title : tp.date.now("YYYY-MM-DD");

// Clicking the button again after the note was renamed would make a second, empty note:
// open the existing reading for that date instead and remove the new empty file.
const self = tp.file.find_tfile(tp.file.path(true));
const existing = app.vault.getMarkdownFiles().find(
  f => f.path !== self.path && f.parent && f.parent.path === "Daily" && f.basename.startsWith(date + " ("));
if (existing) {
  tp.hooks.on_all_templates_executed(async () => {
    await app.workspace.getLeaf(false).openFile(existing);
    await app.vault.trash(self, false);  // into the vault's .trash folder, not deleted
  });
  return;
}

const passage = ((await tp.system.prompt("Bible passage (e.g. Genesis 2 v 8 to 14, or Gen 2:8-14)", "", false)) || "").trim();
let custom = ((await tp.system.prompt("Title (leave blank to use the passage)", "", false)) || "").trim();

let display = passage, linkLine = "", gateway = "", logos = "";
// "Gen 2:8-14", "Genesis 2 v 8 to 14", "Genesis 2 vs 8–14", "Genesis 2.8-14"
const REF = /^((?:[1-3]\s?)?[A-Za-z]+(?:\s+of\s+[A-Za-z]+)?)\.?\s+(\d+)(?:\s*(?::|\.|v{1,2}s?\.?)\s*(\d+)(?:\s*(?:-|–|—|to)\s*(\d+))?)?[.\s]*$/i;
const parse = s => { const r = s.trim().match(REF); return r && byKey[key(r[1])] ? r : null; };
// A passage typed into the title prompt (passage left blank) still gets its links.
const m = parse(passage) || parse(custom);
if (m && !parse(passage)) custom = "";  // the title was the passage: name the note "Genesis 2 v 8 to 14"
const book = m && byKey[key(m[1])];
if (book) {
  const [ch, v1, v2] = [m[2], m[3], m[4]];
  display = `${book} ${ch}` + (v1 ? ` v ${v1}` + (v2 ? ` to ${v2}` : "") : "");
  const ref = `${book} ${ch}` + (v1 ? `:${v1}` + (v2 ? `-${v2}` : "") : "");
  logos = `https://ref.ly/logosres/esv?ref=BibleESV.${BOOKS[book]}${ch}.${v1 || 1}`;
  gateway = `https://www.biblegateway.com/passage/?search=${encodeURIComponent(ref)}&version=NIV%3BESV`;
  linkLine = `[${ref}](${logos})`;
}
const title = (custom || display || "Daily reading").replace(/[\\/:*?"<>|#^[\]]/g, " -").replace(/\s+/g, " ").trim();
const name = `${date} (${title})`;
await tp.file.move(`Daily/${name}`);
const slug = name.toLowerCase().replace(/[–—]/g, "-").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
const site = `https://manofgod.online/daily/${slug}/`;
-%>
---
tags:
patreon_title:
bible_gateway: <% gateway %>
logos: <% logos %>
site: <% site %>
patreon_page: https://www.patreon.com/c/ManOfGodSA
patreon:
---
<% linkLine || "%% Add the reading link line here, e.g. [Genesis 2:8-14](https://ref.ly/logosres/esv?ref=BibleESV.Ge2.8) %%" %>

## NIV

	%% Paste the NIV text here (open bible_gateway above: NIV and ESV side by side). %%

## ESV

	%% Paste the ESV text here. %%

%% Your reflection. Quote a verse on its own tab-indented line ending with its reference, e.g. (Ge 2:7), then write about it. %%
<% tp.file.cursor() %>

## Final thoughts

%% Close with what God is saying through this reading. %%

## Daily question

%% One question for readers to answer in the comments. It ends the Patreon post. %%
