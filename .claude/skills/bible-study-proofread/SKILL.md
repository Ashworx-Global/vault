---
name: bible-study-proofread
description: Proofread the English spelling, grammar and punctuation of a Bible study or devotional note while leaving Scripture quotations, Greek, Hebrew, Aramaic, Arabic or other non-English words, transliterations, Strong's numbers and verse references untouched, and flag (not silently change) doubtful original-language claims. Load when the user asks to check, proofread or correct the English or grammar of a Daily, Bible, study or devotional note, or runs /bible-proofread.
license: MIT
metadata:
  copilot-enabled-agents: opencode, claude, codex
---

# Bible study proofreading

The user writes Bible study notes in English and mixes in Scripture quotations, Greek, Hebrew and sometimes other languages. Correct **their own English** and leave everything else exactly as it is.

## 1. What to leave untouched

Never change the wording, spelling, accents or punctuation inside any of these:

- **Scripture quotations**: tab-indented or 4-space-indented blocks, `>` blockquotes, callouts (`> [!bible]`, `> [!quote]`, etc.), text in quotation marks that is a verse, and any block under a translation heading (`#### ESV`, `#### NIV`, `KJV`, `NKJV`, `NLT`, `AMP`, ...). Translations use archaic or unusual grammar on purpose ("Let there be", "thee", "unto").
- **Non-Latin script**: Greek (ἀκυρόω), Hebrew (בָּרָא, including vowel points and cantillation), Aramaic, Arabic (بَرَى), Syriac and anything else. Don't add, remove or "fix" diacritics, and don't re-order right-to-left text.
- **Transliterations and lexicon forms**: *bara*, *tohu wa-bohu*, *akyroō*, *logos*, *kuros*, as well as their macrons and the user's bold/italic styling.
- **References and codes**: Gen 1:1, Genesis 1 v 1-2, Strong's numbers (H1254, G208), "cf.", lexicon abbreviations, dates such as 1450–1410 BC.
- **Obsidian syntax**: frontmatter, `[[wikilinks]]`, embeds, tags, block IDs, headings, Bible-plugin code blocks and links. Don't change the markup or the file name.
- **Theology and meaning**: don't change what the user argues or believes. Fix how it is said, not what is said.

When one sentence mixes English with a protected word, fix the English around the word and leave the word itself alone.

## 2. What to correct

In the user's own prose (paragraphs, list items, "Final thoughts", prayers, questions):

- Spelling and typos, including real-word slips ("is complete authority" → "His complete authority", "The world if formed" → "The world is formed").
- Grammar: agreement, tense consistency, missing words ("He reaching" → "He is reaching"), run-on sentences and fragments.
- Punctuation: stray spaces before colons, unbalanced brackets and quotes, apostrophes ("the Israelite's would know" → "the Israelites would know"), and comma splices. Use an en dash for ranges (1450–1410 BC).
- Clarity, only where a sentence is hard to follow, keeping the user's voice and word choice. It's devotional writing, not an academic paper, so don't flatten it.
- Consistency:
  - **Divine pronouns**: whichever convention the note mostly uses (He/His/Him or he/his/him) applies to the whole note.
  - **Spelling variety**: keep British or American spelling as the user mostly writes it.
  - **Terms**: keep names such as "Holy Spirit" and "Spirit of God" capitalised.

## 3. What to flag rather than fix

Put these under **Language & accuracy notes** in the report. Do not edit them into the note:

- **A word doesn't belong to the verse.** For example, the note says "the Greek word for *void*" in Genesis 1:2. Genesis is Hebrew: the word there is תֹהוּ וָבֹהוּ (*tohu wa-bohu*), and the Septuagint (LXX) has ἀόρατος καὶ ἀκατασκεύαστος. Say which language the passage was written in (OT is Hebrew, with Aramaic in parts of Daniel and Ezra; NT is Greek), and give the likely intended word with its Strong's number when you know it confidently.
- **Transliteration and script don't match**, or the script is broken (missing vowel points, Latin letters mixed into Greek).
- **Placeholders left empty**: "The Hebrew word used is :" followed by no word.
- **Doubtful lexical or historical claims**: etymologies, "always means", dates. State briefly why, with a source type (BDB, HALOT, BDAG, LXX, Strong's), and say if scholars disagree. Mark your own uncertainty honestly and never invent a lexicon entry.

Keep notes short and kind. The user is studying, so explain rather than correct them.

## 4. How to work

1. Read the whole note first. Work out which blocks are Scripture or quotations (section 1) before changing anything.
2. Unless the user asked only for a check (`--check`), apply the fixes with the **Edit** tool, one sentence or paragraph at a time, so Obsidian Copilot shows a reviewable diff. Never rewrite the file with a script or with Write.
3. Then reply with:
   - **Changes made**: a compact table (`Before → After`, with a few words on why) for every edit. Group trivial typo fixes in one line if there are many.
   - **Language & accuracy notes**: the flags from section 3, each pointing to the sentence it's about.
   - **Left as is**: one line naming the protected blocks you skipped (e.g. "ESV and NIV quotations, Arabic بَرَى").
4. With `--check`, make no edits. Give the same report with **Suggested changes** in place of **Changes made**.
5. If a sentence's meaning is genuinely unclear, ask rather than guess.
6. Don't commit. The user commits vault changes separately.
