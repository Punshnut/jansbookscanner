// The word diff behind paragraph editing (editor.js edParFixes), run on its own: node tests/ed_par.mjs
import { readFileSync } from "node:fs";
const src = readFileSync(new URL("../bookscan/web/editor.js", import.meta.url), "utf8");
const a = src.indexOf("function edParFixes"), b = src.indexOf("/** The Corners tool:");
const edParFixes = new Function(src.slice(a, b) + "\nreturn edParFixes;")();
let fails = 0;
const check = (name, ok, d = "") => { console.log(ok ? "OK  " : "FAIL", name, ok ? "" : "-> " + d); if (!ok) fails++; };
const old = ["The", "quick", "brown", "fox"].map((t, i) => [i, t]);
const run = (now) => JSON.stringify(edParFixes(old, now));
check("no change, no fixes", run(["The", "quick", "brown", "fox"]) === "[]");
check("one word replaced", run(["The", "slow", "brown", "fox"]) === JSON.stringify([{ index: 1, text: "slow" }]), run(["The", "slow", "brown", "fox"]));
check("a word taken out", run(["The", "brown", "fox"]) === JSON.stringify([{ index: 1, text: "" }]), run(["The", "brown", "fox"]));
check("a word added rides on its neighbour", run(["The", "quick", "red", "brown", "fox"]) === JSON.stringify([{ index: 1, text: "quick red" }]), run(["The", "quick", "red", "brown", "fox"]));
check("two replaced by three", run(["The", "a", "b", "c"]) !== "[]" && JSON.parse(run(["The", "a", "b", "c"])).length >= 2, run(["The", "a", "b", "c"]));
check("added at the end", run(["The", "quick", "brown", "fox", "jumps"]) === JSON.stringify([{ index: 3, text: "fox jumps" }]), run(["The", "quick", "brown", "fox", "jumps"]));
check("added at the start", run(["Oh", "The", "quick", "brown", "fox"]) === JSON.stringify([{ index: 0, text: "Oh The" }]), run(["Oh", "The", "quick", "brown", "fox"]));
console.log("Result:", fails ? fails + " FAILED" : "all ok"); process.exit(fails ? 1 : 0);
