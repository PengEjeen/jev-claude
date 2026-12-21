import { appendAll, loadArm, parseArgs, renderTable, USAGE, type Skipped } from "../src/eval-harbor.ts";
import { loadOut, renderReport } from "../src/eval-report.ts";
import { summarize, type Trial } from "../src/eval-metrics.ts";

// One positional runner output directory (<out>/<arm>/<trial>/) prints the multi-arm report.
const outDir = process.argv[2];
if (process.argv.length === 3 && outDir && !outDir.startsWith("--")) {
  try {
    const loaded = loadOut(outDir);
    if (loaded.trials.length === 0) {
      console.error(`no trials under ${outDir}/<arm>/<trial>/result.json`);
      process.exit(1);
    }
    console.log(renderReport(loaded.trials));
    if (loaded.skipped.length > 0) console.log(`skipped directories: ${loaded.skipped.length}`);
  } catch (e) {
    console.error((e as Error).message);
    process.exit(1);
  }
  process.exit(0);
}

let args;
try {
  args = parseArgs(process.argv.slice(2));
} catch (e) {
  console.error(`${(e as Error).message}\n${USAGE}`);
  process.exit(2);
}

const trials: Trial[] = [];
const skipped: Skipped[] = [];
try {
  for (const arm of args.arms) {
    const loaded = loadArm(arm.dirs, {
      arm: arm.name,
      solvedKeys: args.solvedKeys,
      mergeReadyKeys: args.mergeReadyKeys,
      trustworthyKeys: args.trustworthyKeys,
    });
    appendAll(trials, loaded.trials);
    appendAll(skipped, loaded.skipped);
  }
} catch (e) {
  console.error((e as Error).message);
  process.exit(1);
}

const [first, second] = args.arms;
if (!first || !second) process.exit(2);
const summary = summarize(trials, first.name, second.name, { k: args.k });
console.log(args.json ? JSON.stringify({ summary, skipped }, null, 2) : renderTable(summary, first.name, second.name, skipped.length));
